"""Authenticated local investment workspace. No sample provider or governing publication."""

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import get_settings
from ..db.session import get_db
from ..db.models import (
    FinancialResearchSnapshotRow,
    ResearchWorkspacePositionRow,
    ResearchWorkspaceAccountRow,
    ResearchWorkspaceHypothesisRow,
    UserRow,
)
from .deps import get_current_user
from ..research.economic_dcf import simulate, default_policy, CALCULATOR_VERSION
from ..research.investment_workspace import (
    catalog_entry,
    rank_catalog,
    what_if,
    portfolio_view,
    simulate_position,
    sensitivity_grid,
)

router = APIRouter(prefix="/workspace", tags=["investment workspace"])


def load(db, ticker, snapshot_id=None):
    if snapshot_id:
        row = db.get(FinancialResearchSnapshotRow, snapshot_id)
        if row is not None and row.ticker != ticker.upper():
            raise HTTPException(409, "El snapshot no corresponde al emisor solicitado")
    else:
        row = db.scalar(
            select(FinancialResearchSnapshotRow)
            .where(FinancialResearchSnapshotRow.ticker == ticker.upper())
            .order_by(
                FinancialResearchSnapshotRow.created_at.desc(),
                FinancialResearchSnapshotRow.id.desc(),
            )
            .limit(1)
        )
    if not row:
        raise HTTPException(404, "No hay investigación almacenada para este emisor")
    if hashlib.sha256(row.payload_json.encode()).hexdigest() != row.id:
        raise HTTPException(409, "Integridad del snapshot inválida")
    return row, json.loads(row.payload_json)


def catalog(db):
    result = []
    for t in db.scalars(select(FinancialResearchSnapshotRow.ticker).distinct()):
        row, payload = load(db, t)
        result.append(catalog_entry(t, row.id, payload))
    return rank_catalog(result)


def local_write_only():
    s = get_settings()
    if s.is_production() or not s.database_url.startswith("sqlite:///"):
        raise HTTPException(
            403,
            "Escritura limitada a la cartera de investigación SQLite local; sin autorización productiva",
        )


def positions(db, user):
    return [
        {
            "ticker": p.ticker,
            "quantity": p.quantity,
            "average_cost_usd": p.average_cost_usd,
            "declared_at": p.declared_at.isoformat(),
        }
        for p in db.scalars(
            select(ResearchWorkspacePositionRow)
            .where(ResearchWorkspacePositionRow.user_id == user.id)
            .order_by(ResearchWorkspacePositionRow.ticker)
        )
    ]


def context(db, user):
    account = db.get(ResearchWorkspaceAccountRow, user.id)
    rows = catalog(db)
    return (
        positions(db, user),
        account.cash_usd if account else None,
        {
            r["ticker"]: (
                {**r["quote"], "industry": r["issuer"].get("industry")}
                if r["quote"]
                else None
            )
            for r in rows
        },
    )


@router.get("/catalog")
def get_catalog(db: Session = Depends(get_db)):
    return {
        "companies": catalog(db),
        "policy": {
            "actionable": False,
            "factor_weights": {
                "revenue_cagr": 1 / 3,
                "net_margin": 1 / 3,
                "fcf_margin": 1 / 3,
            },
            "definition": "Percentiles relativos del universo incorporado, ponderación igual. No demuestra infravaloración; no ajuste sectorial.",
            "missing_policy": "Sin todos los factores no hay score; no se imputa cero.",
        },
    }


class PositionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    quantity: float = Field(gt=0, le=1e9)
    average_cost_usd: float | None = Field(default=None, ge=0, le=1e9)


class CashInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    cash_usd: float | None = Field(ge=0, le=1e15)


class ImpactInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    ticker: str = Field(min_length=1, max_length=32)
    quantity: float = Field(gt=0, le=1e9)
    funding: Literal["cash", "contribution"] = "cash"


class ScenarioInput(BaseModel):
    snapshot_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    wacc: float = Field(ge=0.005, le=0.4)
    growth_initial: float = Field(ge=0, le=0.5)
    growth_terminal: float = Field(ge=0, le=0.06)
    roiic_initial: float = Field(ge=0.01, le=1)


@router.get("/portfolio")
def get_portfolio(
    db: Session = Depends(get_db), user: UserRow = Depends(get_current_user)
):
    p, c, q = context(db, user)
    return portfolio_view(p, c, q)


@router.put("/portfolio/positions/{ticker}")
def put_position(
    ticker: str,
    data: PositionInput,
    db: Session = Depends(get_db),
    user: UserRow = Depends(get_current_user),
):
    local_write_only()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,31}", ticker):
        raise HTTPException(422, "Ticker no admisible para una posición declarada")
    key = (user.id, ticker.upper())
    row = db.get(ResearchWorkspacePositionRow, key)
    if row is None:
        row = ResearchWorkspacePositionRow(user_id=user.id, ticker=ticker.upper())
        db.add(row)
    row.quantity = data.quantity
    row.average_cost_usd = data.average_cost_usd
    row.declared_at = datetime.now(timezone.utc)
    db.commit()
    return get_portfolio(db, user)


@router.delete("/portfolio/positions/{ticker}")
def delete_position(
    ticker: str,
    db: Session = Depends(get_db),
    user: UserRow = Depends(get_current_user),
):
    local_write_only()
    row = db.get(ResearchWorkspacePositionRow, (user.id, ticker.upper()))
    if row:
        db.delete(row)
        db.commit()
    return get_portfolio(db, user)


@router.put("/portfolio/cash")
def put_cash(
    data: CashInput,
    db: Session = Depends(get_db),
    user: UserRow = Depends(get_current_user),
):
    local_write_only()
    row = db.get(ResearchWorkspaceAccountRow, user.id)
    if row is None:
        row = ResearchWorkspaceAccountRow(user_id=user.id)
        db.add(row)
    row.cash_usd = data.cash_usd
    db.commit()
    return get_portfolio(db, user)


@router.post("/portfolio/impact")
def impact(
    data: ImpactInput,
    db: Session = Depends(get_db),
    user: UserRow = Depends(get_current_user),
):
    p, c, q = context(db, user)
    try:
        return simulate_position(
            p, c, q, data.ticker.upper(), data.quantity, data.funding
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/companies/{ticker}/scenario")
def scenario(ticker: str, data: ScenarioInput, db: Session = Depends(get_db)):
    row, payload = load(db, ticker, data.snapshot_id)
    parameters = data.model_dump(exclude={"snapshot_id"})
    try:
        result = what_if(payload["financial_ledger"], parameters)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    result["sensitivity"] = sensitivity_grid(
        payload["financial_ledger"], data.model_dump()
    )
    result["snapshot_id"] = row.id
    return result


class EconomicStressInput(BaseModel):
    model_config=ConfigDict(extra="forbid",allow_inf_nan=False)
    snapshot_id:str=Field(pattern=r"^[a-f0-9]{64}$")
    case:Literal["conservador","base","optimista"]="base"
    growth_first:float|None=Field(default=None,ge=-.5,le=.8,strict=True)
    sales_to_capital:float|None=Field(default=None,ge=.01,le=10,strict=True)
    roiic_override:float|None=Field(default=None,ge=.01,le=3,strict=True)
    debt_capacity:float=Field(default=0,ge=0,le=2e12,strict=True)
    equity_capacity:float=Field(default=0,ge=0,le=2e12,strict=True)
    issue_price_usd:float|None=Field(default=None,gt=0,le=1e5,strict=True)
    cash_days:float=Field(default=60,ge=0,le=180,strict=True)
    payout_fraction:float=Field(default=0,ge=0,le=1,strict=True)


@router.get("/companies/{ticker}/economic-scenarios")
def economic_scenarios(ticker:str,snapshot_id:str,db:Session=Depends(get_db)):
    row,payload=load(db,ticker,snapshot_id)
    model=payload["financial_ledger"].get("economic_model")
    if not model or model.get("status")=="blocked":
        raise HTTPException(422,"Modelo económico no disponible en este snapshot; no se usa DCF legacy como fallback")
    return {"snapshot_id":row.id,**model}


@router.post("/companies/{ticker}/economic-stress")
def economic_stress(ticker:str,data:EconomicStressInput,db:Session=Depends(get_db)):
    row,payload=load(db,ticker,data.snapshot_id)
    ledger=payload["financial_ledger"];model=ledger.get("economic_model")
    if not model or model.get("status")=="blocked":raise HTTPException(422,"Sin perfil económico congelado")
    if model.get("calculator_version")!=CALCULATOR_VERSION:
        raise HTTPException(409,"Snapshot de otra versión del cálculo. Conservar historial y reingerir para simular; no se recalcula silenciosamente")
    from copy import deepcopy
    scenario=deepcopy(model["cases"][data.case]["scenario"])
    for key in ("sales_to_capital","roiic_override"):
        if getattr(data,key) is not None:scenario[key]=getattr(data,key)
    if data.growth_first is not None:scenario["growth"][0]=data.growth_first
    policy=default_policy(ledger)
    for key in ("debt_capacity","equity_capacity","cash_days","payout_fraction"):
        policy[key]=getattr(data,key)
    if data.issue_price_usd is not None:policy["issue_price_usd"]=data.issue_price_usd
    try:result=simulate(ledger,model["capital_profile"],scenario,policy)
    except ValueError as e:raise HTTPException(422,str(e)) from e
    result.update(snapshot_id=row.id,profile_id=model["profile_id"],stress_only=True)
    result["conditional_range_eligible"]=False
    return result


class HypothesisInput(ScenarioInput):
    label: Literal["conservador", "base", "optimista"]


def hypothesis_payload(row):
    digest = hashlib.sha256(
        f"{row.user_id}:".encode() + row.payload_json.encode()
    ).hexdigest()
    if digest != row.id:
        raise HTTPException(409, "Integridad de la hipótesis privada inválida")
    return {
        "id": row.id,
        "snapshot_id": row.snapshot_id,
        "created_at": row.created_at,
        **json.loads(row.payload_json),
    }


@router.get("/companies/{ticker}/hypotheses")
def get_hypotheses(
    ticker: str,
    db: Session = Depends(get_db),
    user: UserRow = Depends(get_current_user),
):
    rows = db.scalars(
        select(ResearchWorkspaceHypothesisRow)
        .where(
            ResearchWorkspaceHypothesisRow.user_id == user.id,
            ResearchWorkspaceHypothesisRow.ticker == ticker.upper(),
        )
        .order_by(
            ResearchWorkspaceHypothesisRow.created_at.desc(),
            ResearchWorkspaceHypothesisRow.id.desc(),
        )
    )
    return {
        "hypotheses": [hypothesis_payload(row) for row in rows],
        "actionable": False,
    }


@router.post("/companies/{ticker}/hypotheses")
def save_hypothesis(
    ticker: str,
    data: HypothesisInput,
    db: Session = Depends(get_db),
    user: UserRow = Depends(get_current_user),
):
    local_write_only()
    result = scenario(ticker, ScenarioInput(**data.model_dump(exclude={"label"})), db)
    payload = {
        "label": data.label,
        "result": result,
        "actionable": False,
        "methodology_validated": False,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    digest = hashlib.sha256(f"{user.id}:".encode() + encoded.encode()).hexdigest()
    row = db.get(ResearchWorkspaceHypothesisRow, digest)
    if row is None:
        row = ResearchWorkspaceHypothesisRow(
            id=digest,
            user_id=user.id,
            ticker=ticker.upper(),
            snapshot_id=result["snapshot_id"],
            payload_json=encoded,
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.commit()
    return hypothesis_payload(row)


@router.delete("/hypotheses/{hypothesis_id}")
def delete_hypothesis(
    hypothesis_id: str,
    db: Session = Depends(get_db),
    user: UserRow = Depends(get_current_user),
):
    local_write_only()
    row = db.get(ResearchWorkspaceHypothesisRow, hypothesis_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Hipótesis privada no disponible")
    db.delete(row)
    db.commit()
    return {"deleted": True, "actionable": False}
