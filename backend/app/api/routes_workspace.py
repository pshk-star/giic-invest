"""Authenticated local investment workspace. No sample provider or governing publication."""

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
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
    ResearchUniverseEntryRow,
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


class ResearchBatchInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    tickers:list[str]=Field(min_length=1,max_length=1000)
    force:bool=Field(default=False,strict=True)
    provider:Literal['official','eodhd']='official'


@router.post('/research-batches')
def start_research(data:ResearchBatchInput,db:Session=Depends(get_db)):
    local_write_only()
    from ..jobs.research_universe import enqueue,kick_worker,batch_status
    if data.provider=='eodhd':
        existing=set(db.scalars(select(ResearchUniverseEntryRow.ticker).where(ResearchUniverseEntryRow.status=='completed')))
        if any(t.strip().upper() not in existing for t in data.tickers):raise HTTPException(422,'EODHD initial integration is restricted to existing completed research')
    try:bid=enqueue(data.tickers,force=data.force,kind='research_eodhd' if data.provider=='eodhd' else 'research_partial')
    except ValueError as e:raise HTTPException(422,str(e)) from e
    kick_worker();return batch_status(bid)


@router.get('/providers/eodhd')
def eodhd_status(db:Session=Depends(get_db)):
    local_write_only()
    statuses={};companies=0;fields=0
    for entry in db.scalars(select(ResearchUniverseEntryRow)):
        if not entry.assessment_json:continue
        p=(json.loads(entry.assessment_json).get('provider_eodhd') or {})
        state=p.get('status','not_attempted');statuses[state]=statuses.get(state,0)+1
        if state in ('received','quarantined'):companies+=1;fields+=(p.get('coverage') or {}).get('received_fields',0)
    return {'configured':bool(get_settings().eodhd_api_key),'provider':'eodhd_fundamentals','companies_received':companies,
        'received_fields':fields,'statuses':statuses,'endpoint_policy':'base plan only; 500 weighted calls/day local ceiling; fundamentals 10, EOD 1; no extraLimit',
        'blocker':None if get_settings().eodhd_api_key else 'EODHD_API_KEY missing in secure backend configuration','actionable':False}


@router.get('/research-batches/{bid}')
def research_batch(bid:str):
    local_write_only()
    from ..jobs.research_universe import batch_status
    try:return batch_status(bid)
    except KeyError as e:raise HTTPException(404,'Lote desconocido') from e


@router.post('/research-batches/{bid}/resume')
def resume_research(bid:str):
    local_write_only()
    from ..jobs.research_universe import batch_status,kick_worker
    try:result=batch_status(bid)
    except KeyError as e:raise HTTPException(404,'Lote desconocido') from e
    kick_worker();return result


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
    covered=set()
    if not get_settings().is_production() and get_settings().database_url.startswith('sqlite:///'):
        from datetime import date
        for e in db.scalars(select(ResearchUniverseEntryRow)):
            covered.add(e.ticker)
            if e.catalog_json:
                from ..research.universe_valuation import current_assessment,compact
                card=json.loads(e.catalog_json)
                a=current_assessment(compact(card.get('assessment') or {}),e.status,e.updated_at)
                card['assessment']=a;card['valuation_status']=a.get('status',e.status);card['blocking_reasons']=a.get('blocking_reasons',[])
                if a.get('methodology',{}).get('factor_family')=='specialized' or a.get('status') in ('stale','failed','updating'):
                    card['factors']={k:None for k in card.get('factors',{})}
            else:
                from ..jobs.research_universe import failure,summary
                a=failure(e.ticker,date.today().isoformat(),'Investigación en cola o en curso');a['status']=e.status
                card=summary(e.ticker,None,None,a)
            card['research_job_id']=e.active_batch_id;card['research_state']=e.status;result.append(card)
    for t in db.scalars(select(FinancialResearchSnapshotRow.ticker).distinct()):
        if t in covered:continue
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
def get_catalog(db: Session = Depends(get_db),search:str='',limit:int=Query(100,ge=1,le=200),offset:int=Query(0,ge=0),
                min_fcf_margin:float|None=None,positive_cfo:bool=False,market:str='',sector:str='',methodology:str='',
                valuation_level:Literal['','diagnostic','estimated','validated']='',min_mos:float|None=None,min_evidence_coverage:float|None=Query(None,ge=0,le=1)):
    all_rows=catalog(db)
    rows=[r for r in all_rows if search.lower() in (r['ticker']+' '+r['issuer']['name']).lower()
        and (not positive_cfo or r.get('cfo') is not None and r['cfo']>0)
        and (min_fcf_margin is None or r['factors'].get('fcf_margin') is not None and r['factors']['fcf_margin']>=min_fcf_margin)]
    def admitted(r):
        a=r.get('assessment') or {};e=a.get('estimated_valuation') or {};quality=a.get('evidence_quality') or {}
        return ((not market or market.lower() in str(a.get('market','')).lower())
            and (not sector or sector.lower() in str(a.get('sector','')).lower())
            and (not methodology or methodology==(a.get('methodology') or {}).get('framework'))
            and (not valuation_level or valuation_level==a.get('valuation_level','diagnostic'))
            and (min_mos is None or e.get('admissible') and e.get('margin_of_safety_conditional') is not None and e['margin_of_safety_conditional']>=min_mos)
            and (min_evidence_coverage is None or quality.get('coverage_fraction',0)>=min_evidence_coverage))
    rows=[r for r in rows if admitted(r)]
    return {
        "valuation_levels":{level:sum(r.get('assessment',{}).get('valuation_level','diagnostic')==level for r in all_rows if r.get('snapshot_id')) for level in ('diagnostic','estimated','validated')},
        "companies": rows[offset:offset+limit],"total":len(rows),"universe_size":len(all_rows),"offset":offset,"limit":limit,
        "has_more":offset+limit<len(rows),"conditional_business_ranges":sum(bool(r.get('assessment',{}).get('conditional_range')) for r in all_rows),
        "documented_companies":sum(bool(r.get('snapshot_id')) for r in all_rows),
        "blocked_count":sum(r.get('assessment',{}).get('conditional_range') is None for r in all_rows),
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
