"""Financial invariants and owner-isolated real SQLite API behavior."""

from datetime import date, timedelta
import hashlib, json
from types import SimpleNamespace
import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.research.investment_workspace import (
    what_if,
    rank_catalog,
    portfolio_view,
    simulate_position,
    quote_valid,
    sensitivity_grid,
)
from app.research.financial_ledger import build_financial_ledger
from .test_financial_ledger import complete_case


def ledger():
    return build_financial_ledger(
        "NVDA",
        complete_case(),
        "USD",
        as_of="2026-01-05",
        quote={"price_usd": 20, "as_of": "2026-01-04"},
    )


def params(l):
    v = l["valuation"]
    return {
        "wacc": v["wacc"]["value"],
        "growth_initial": v["growth_initial"],
        "growth_terminal": v["growth_terminal"],
        "roiic_initial": v["assumptions"]["roiic_initial"],
    }


def test_what_if_reuses_fcff_and_keeps_missing_equity_claims_missing():
    l = ledger()
    r = what_if(l, params(l))
    assert r["enterprise_value"] == pytest.approx(l["valuation"]["enterprise_value"])
    assert len(r["projection"]) == 10
    l["valuation"]["bridge"]["complete"] = False
    l["valuation"]["fair_value_per_listed_unit_usd"] = None
    assert what_if(l, params(l))["fair_value_per_listed_unit_usd"] is None
    assert r["actionable"] is False
    assert all(p["funding_deficit"] == max(-p["fcff"], 0) for p in r["projection"])


def test_scenarios_cannot_override_an_inadmissible_base_or_terminal_denominator():
    l = ledger()
    p = params(l)
    with pytest.raises(ValueError):
        what_if(l, {**p, "wacc": p["growth_terminal"]})
    l["valuation"]["enterprise_value"] = None
    l["valuation"]["blocking_reasons"] = ["deuda incompleta"]
    with pytest.raises(ValueError, match="deuda incompleta"):
        what_if(l, p)


def test_sensitivity_is_mechanical_and_does_not_create_per_share_values():
    l = ledger()
    grid = sensitivity_grid(l, params(l))
    assert len(grid) == 9
    center = grid[4]
    assert center["enterprise_value"] == pytest.approx(
        l["valuation"]["enterprise_value"]
    )
    assert "fair_value_per_listed_unit_usd" not in center


def test_rank_does_not_impute_missing_values_and_ties_are_midrank():
    factors = {"revenue_cagr": 0.1, "net_margin": 0.2, "fcf_margin": 0.15}
    rows = [{"ticker": t, "factors": dict(factors)} for t in ("A", "B")] + [
        {"ticker": "C", "factors": {**factors, "net_margin": None}}
    ]
    ranked = rank_catalog(rows)
    assert ranked[0]["relative_score"] == 50
    assert ranked[1]["relative_score"] == 50
    assert ranked[2]["relative_score"] is None and ranked[2]["factor_coverage"] == 2


def quotes():
    return {
        "TSM": {"price_usd": 100, "as_of": "2026-11-19", "source": "test quote per ADR"}
    }


NOW = date(2026, 11, 20)


def test_unknown_cash_or_missing_price_never_becomes_full_nav():
    p = [{"ticker": "TSM", "quantity": 5, "average_cost_usd": None}]
    assert portfolio_view(p, None, quotes(), NOW)["nav_usd"] is None
    missing = portfolio_view(p, 0, {}, NOW)
    assert missing["equity_value_usd"] is None and missing["nav_usd"] is None
    assert missing["known_equity_subtotal_usd"] == 0 and missing[
        "unpriced_tickers"
    ] == ["TSM"]


def test_adr_cost_is_per_listed_unit_and_cash_simulation_conserves_nav():
    p = [{"ticker": "TSM", "quantity": 5, "average_cost_usd": None}]
    r = simulate_position(p, 1000, quotes(), "TSM", 2, "cash", NOW)
    assert r["simulated_cost_usd"] == 200  # no second x5 ADR multiplication
    assert r["before"]["nav_usd"] == r["after"]["nav_usd"] == 1500
    assert r["after"]["cash_usd"] == 800
    assert r["after"]["positions"][0]["quantity"] == 7 and p[0]["quantity"] == 5
    assert r["persisted"] is False and r["valuation_authorized"] is False
    contribution = simulate_position(p, 1000, quotes(), "TSM", 2, "contribution", NOW)
    assert contribution["after"]["nav_usd"] == 1700


@pytest.mark.parametrize(
    "q",
    [
        None,
        {"price_usd": 100, "as_of": "2026-11-21"},
        {"price_usd": 100, "as_of": "2026-11-01"},
        {"price_usd": 0, "as_of": "2026-11-19"},
    ],
)
def test_stale_future_or_missing_quotes_cannot_simulate(q):
    assert quote_valid(q, NOW) is False
    with pytest.raises(ValueError):
        simulate_position([], 1000, {"TSM": q}, "TSM", 1, "cash", NOW)


def test_cash_capacity_is_not_invented():
    for cash in (None, 50):
        with pytest.raises(ValueError, match="insuficiente o desconocida"):
            simulate_position([], cash, quotes(), "TSM", 1, "cash", NOW)


def test_api_positions_are_owner_isolated_and_readonly_in_production(
    tmp_path, monkeypatch
):
    from app.api import routes_workspace as api
    from app.api.deps import get_current_user
    from app.db.session import get_db
    from app.db.base import Base
    from app.db.models import UserRow, FinancialResearchSnapshotRow

    engine = create_engine(
        "sqlite:///" + str(tmp_path / "workspace.sqlite"),
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions.begin() as db:
        db.add_all(
            [
                UserRow(id=1, username="one", password_hash="fixture"),
                UserRow(id=2, username="two", password_hash="fixture"),
            ]
        )
        payload = {
            "financial_ledger": ledger(),
            "quote": {
                "price_usd": 20,
                "as_of": date.today().isoformat(),
                "source": "fixture",
            },
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        sid = hashlib.sha256(encoded.encode()).hexdigest()
        db.add(
            FinancialResearchSnapshotRow(id=sid, ticker="NVDA", payload_json=encoded)
        )
    user = {"id": 1}

    def current():
        return SimpleNamespace(id=user["id"])

    def database():
        with sessions() as db:
            yield db

    app = FastAPI()
    app.include_router(api.router, dependencies=[Depends(get_current_user)])
    app.dependency_overrides[get_current_user] = current
    app.dependency_overrides[get_db] = database
    monkeypatch.setattr(
        api,
        "get_settings",
        lambda: SimpleNamespace(
            is_production=lambda: False, database_url="sqlite:///test"
        ),
    )
    client = TestClient(app)
    assert (
        client.put(
            "/workspace/portfolio/positions/NVDA", json={"quantity": 5}
        ).status_code
        == 200
    )
    user["id"] = 2
    assert client.get("/workspace/portfolio").json()["positions"] == []
    assert client.delete("/workspace/portfolio/positions/NVDA").status_code == 200
    user["id"] = 1
    assert client.get("/workspace/portfolio").json()["positions"][0]["quantity"] == 5
    assert (
        client.put(
            "/workspace/portfolio/positions/NVDA", json={"quantity": True}
        ).status_code
        == 422
    )
    parameters = params(ledger())
    scenario = client.post(
        "/workspace/companies/NVDA/scenario", json={**parameters, "snapshot_id": sid}
    )
    assert scenario.status_code == 200 and scenario.json()["snapshot_id"] == sid
    assert (
        client.post(
            "/workspace/companies/NVDA/scenario",
            json={**parameters, "snapshot_id": "f" * 64},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/workspace/companies/TSM/scenario", json={**parameters, "snapshot_id": sid}
        ).status_code
        == 409
    )
    case = client.post(
        "/workspace/companies/NVDA/hypotheses",
        json={**parameters, "snapshot_id": sid, "label": "conservador"},
    )
    assert case.status_code == 200
    case_id = case.json()["id"]
    assert case.json()["result"]["actionable"] is False
    assert (
        client.post(
            "/workspace/companies/NVDA/hypotheses",
            json={**parameters, "snapshot_id": sid, "label": "conservador"},
        ).json()["id"]
        == case_id
    )
    assert (
        len(client.get("/workspace/companies/NVDA/hypotheses").json()["hypotheses"])
        == 1
    )
    user["id"] = 2
    assert client.get("/workspace/companies/NVDA/hypotheses").json()["hypotheses"] == []
    assert client.delete("/workspace/hypotheses/" + case_id).status_code == 404
    user["id"] = 1
    assert (
        client.get("/workspace/companies/NVDA/hypotheses").json()["hypotheses"][0][
            "snapshot_id"
        ]
        == sid
    )
    before = client.get("/workspace/portfolio").json()
    assert (
        client.post(
            "/workspace/portfolio/impact",
            json={"ticker": "NVDA", "quantity": 1, "funding": "contribution"},
        ).status_code
        == 200
    )
    assert client.get("/workspace/portfolio").json() == before
    unknown = client.put(
        "/workspace/portfolio/positions/AAPL", json={"quantity": 2}
    ).json()
    assert unknown["nav_usd"] is None and "AAPL" in unknown["unpriced_tickers"]
    assert unknown["max_equity_weight"] is None
    assert (
        client.post(
            "/workspace/portfolio/impact",
            json={"ticker": "AAPL", "quantity": 1, "funding": "contribution"},
        ).status_code
        == 422
    )
    monkeypatch.setattr(
        api,
        "get_settings",
        lambda: SimpleNamespace(
            is_production=lambda: True, database_url="sqlite:///test"
        ),
    )
    assert (
        client.put("/workspace/portfolio/cash", json={"cash_usd": 100}).status_code
        == 403
    )
    engine.dispose()
