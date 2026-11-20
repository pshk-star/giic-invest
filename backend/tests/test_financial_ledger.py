"""Financial invariants, including original issuer table text (not valuation target fixtures)."""

from datetime import date
from pathlib import Path
import math
import pytest
from app.research.statement_sources import (
    observation,
    pick,
    sec_observations,
    pdf_observations,
)
from app.research.financial_ledger import (
    balance,
    ttm_flows,
    operating_period,
    build_financial_ledger,
)


def obs(k, v, start=None, end="2026-09-30", unit="USD"):
    return observation(
        k,
        v,
        start,
        end,
        unit,
        {"url": "https://issuer.example/report", "kind": "test original"},
        known_at="2026-01-02",
    )


def balanced(end="2026-09-30"):
    return [
        obs(k, v, end=end)
        for k, v in {
            "assets": 1000,
            "liabilities": 400,
            "equity_total": 600,
            "cash": 100,
            "investments_current": 20,
            "debt_current": 40,
            "debt_noncurrent": 200,
            "current_assets": 400,
            "current_liabilities": 150,
            "receivables": 80,
            "inventory": 70,
            "payables": 50,
        }.items()
    ]


def test_balance_locked_to_closing_and_missing_leases_not_zero():
    rows = balanced() + [obs("finance_leases", 10, end="2025-12-31")]
    b = balance(rows, "2026-09-30", "USD")
    m = b["metrics"]
    assert b["balance_check"]["passed"] is True
    assert m["financial_debt"]["value"] == 240
    assert m["leases_finance"]["value"] is None
    assert m["ic"]["value"] == 720
    assert m["nwc_core"]["value"] == 100
    assert m["nwc_proxy"]["value"] == 170


def test_debt_total_is_not_added_to_components_or_lease():
    b = balance(
        balanced() + [obs("debt_total", 250), obs("finance_leases", 10)],
        "2026-09-30",
        "USD",
    )
    assert b["metrics"]["financial_debt"]["value"] == 250
    assert b["metrics"]["leases_finance"]["value"] == 10


def test_ttm_uses_fiscal_intervals_and_day_weighted_shares():
    rows = []
    for start, end, revenue, shares in [
        ("2025-01-01", "2025-12-31", 1000, 100),
        ("2025-01-01", "2025-09-30", 700, 110),
        ("2026-01-01", "2026-09-30", 800, 90),
    ]:
        rows += [
            obs("revenue", revenue, start, end),
            obs("shares_diluted", shares, start, end, "shares"),
        ]
    t = ttm_flows(rows, "USD", "2026-09-30")
    assert t["start"] == "2025-10-01"
    assert t["metrics"]["revenue"]["value"] == 1100
    assert t["metrics"]["shares_diluted"]["value"] == pytest.approx(
        (100 * 365 + 90 * 273 - 110 * 273) / 365
    )
    # Missing prior YTD cannot be replaced by a convenient quarter.
    assert (
        ttm_flows(
            [r for r in rows if r["period_end"] != "2025-09-30"], "USD", "2026-09-30"
        )
        is None
    )


def test_cashflow_bridge_signs_negative_roic_and_unforced_residual():
    rows = balanced("2025-12-31") + balanced("2026-09-30")
    vals = {
        "revenue": 500,
        "ebit": -20,
        "tax": -4,
        "pretax": -20,
        "ocf": 30,
        "capex": 50,
        "dna": 10,
        "interest_expense": 5,
        "debt_issued": 20,
        "debt_repaid": 7,
        "net_income": -16,
    }
    metrics = {k: obs(k, v, "2026-01-01") for k, v in vals.items()}
    # Convert original observations to metric shape through the public interval builder.
    from app.research.financial_ledger import flows_at

    rows += list(metrics.values())
    p = operating_period(
        rows,
        {
            "start": "2026-01-01",
            "end": "2026-09-30",
            "metrics": flows_at(rows, "2026-01-01", "2026-09-30", "USD"),
        },
        "USD",
    )["metrics"]
    assert p["nopat"]["value"] == -16
    assert p["roic"]["value"] < 0
    assert p["fcf"]["value"] == -20
    assert p["fcfe"]["value"] == -7
    assert p["fcff"]["value"] == -56
    assert p["fcff_cashflow"]["value"] == -16
    assert p["cashflow_residual"]["value"] == -40


def test_conflicting_same_context_blocks_value():
    assert pick([obs("cash", 10), obs("cash", 11)], "cash")["value"] is None


def test_future_filing_cannot_enter_balance():
    rows = balanced()
    rows.append({**obs("assets", 2000, end="2026-10-31"), "known_at": "2026-12-01"})
    ledger = build_financial_ledger("NVDA", rows, "USD", as_of="2026-11-20")
    assert ledger["balance"]["period_end"] == "2026-09-30"
    assert ledger["actionable"] is False
    assert ledger["valuation"]["fair_value_per_listed_unit_usd"] is None


@pytest.mark.parametrize(
    "profile,filename,closing,assets,revenue,shares",
    [
        ("nvidia", "nvda.txt", "2026-10-25", 372188e6, 293681e6, 24287e6),
        ("tsmc", "tsmc.txt", "2026-09-30", 10052888e6, 3898727e6, 25932e6),
        ("asml", "asml.txt", "2026-09-27", 58981.2e6, 29755.4e6, 384.7e6),
    ],
)
def test_actual_issuer_tables_dates_units_not_eps(
    monkeypatch, tmp_path, profile, filename, closing, assets, revenue, shares
):
    text = (Path(__file__).parent / "fixtures/ledger" / filename).read_text()
    monkeypatch.setattr(
        "app.research.statement_sources.pdf_pages", lambda _: text.split("\f")
    )
    path = tmp_path / "original.pdf"
    path.write_bytes(text.encode())
    history = [obs("revenue", 215938e6, "2025-01-27", "2026-01-25")]
    rows = pdf_observations(
        path,
        profile,
        "https://issuer.example/original.pdf",
        "2026-11-20",
        fiscal_history=history,
    )
    assert pick(rows, "assets", instant=True)["period_end"] == closing
    assert pick(rows, "assets", end=closing, instant=True)["value"] == pytest.approx(
        assets
    )
    r = [r for r in rows if r["metric"] == "revenue" and r["period_end"] == closing]
    ytd = min(r, key=lambda r: r["period_start"])
    assert ytd["value"] == pytest.approx(revenue)
    assert pick(rows, "shares_diluted", start=ytd["period_start"], end=closing)[
        "value"
    ] == pytest.approx(shares)
    assert all(r["source"]["sha256"] for r in rows)


def complete_case(ccy="USD", scale=1):
    rows = []
    for end in ["2024-12-31", "2025-12-31"]:
        rows += balanced(end) + [
            obs("nci", 0, end=end),
            obs("finance_leases", 0, end=end),
        ]
    for start, end in [("2024-01-01", "2024-12-31"), ("2025-01-01", "2025-12-31")]:
        rows += [
            obs(k, v, start, end)
            for k, v in {
                "revenue": 500,
                "ebit": 100,
                "net_income": 60,
                "tax": 20,
                "pretax": 100,
                "ocf": 90,
                "capex": 30,
                "dna": 10,
                "interest_expense": 5,
                "debt_issued": 20,
                "debt_repaid": 7,
            }.items()
        ]
    rows.append(obs("shares_outstanding", 100, end="2025-12-31", unit="shares"))
    for r in rows:
        if r["unit"] != "shares":
            r["value"] *= scale
            r["unit"] = ccy
            r["currency"] = ccy
    return rows


def test_wacc_adr_currency_dimensions_and_equity_bridge():
    from app.research.financial_ledger import approved_assumptions

    rows = complete_case()
    a = approved_assumptions("NVDA", "USD")

    def run(rows, ccy, adr, price, fx):
        return build_financial_ledger(
            "NVDA",
            rows,
            ccy,
            as_of="2026-01-05",
            quote={"price_usd": price, "as_of": "2026-01-04"},
            adr_ratio=adr,
            assumptions={**a, "fx_to_usd": fx},
        )["valuation"]

    v = run(rows, "USD", 1, 20, 1)
    assert v["status"] == "indicative"
    w = v["wacc"]
    assert w["market_cap_reporting_currency"] == 2000
    assert w["value"] == pytest.approx(
        w["equity_weight"] * w["ke"] + w["debt_weight"] * w["kd_pre_tax"] * (1 - 0.2)
    )
    assert v["equity_value"] == pytest.approx(v["enterprise_value"] - 240 + 100 + 20)
    adr = run(rows, "USD", 5, 100, 1)
    assert adr["wacc"]["value"] == pytest.approx(w["value"])
    assert adr["fair_value_per_listed_unit_usd"] == pytest.approx(
        v["fair_value_per_listed_unit_usd"] * 5
    )
    # Same business presented in TWD; all money and FX change together, not only debt.
    twd = run(complete_case("TWD", 30), "TWD", 5, 100, 1 / 30)
    assert twd["wacc"]["value"] == pytest.approx(w["value"])
    assert twd["fair_value_per_listed_unit_usd"] == pytest.approx(
        adr["fair_value_per_listed_unit_usd"]
    )


def test_positive_finance_leases_do_not_silently_double_count_or_finalize():
    rows = complete_case()
    rows = [r for r in rows if r["metric"] != "finance_leases"] + [
        obs("finance_leases", 10, end="2025-12-31")
    ]
    v = build_financial_ledger(
        "NVDA",
        rows,
        "USD",
        as_of="2026-01-05",
        quote={"price_usd": 20, "as_of": "2026-01-04"},
    )["valuation"]
    assert v["status"] == "partial_equity_bridge"
    assert v["fair_value_per_listed_unit_usd"] is None
    assert v["bridge"]["debt_subtracted"] == 240


@pytest.mark.parametrize(
    "mutation", ["loss", "old_price", "old_balance", "missing_borrowing"]
)
def test_unsafe_cases_never_gain_actionability(mutation):
    rows = complete_case()
    as_of = "2026-01-05"
    quote = {"price_usd": 20, "as_of": "2026-01-04"}
    if mutation == "loss":
        for r in rows:
            if r["metric"] == "ebit":
                r["value"] = -100
    if mutation == "old_price":
        quote["as_of"] = "2025-12-01"
    if mutation == "old_balance":
        as_of = "2026-11-20"
        quote["as_of"] = "2026-11-19"
    if mutation == "missing_borrowing":
        rows = [r for r in rows if r["metric"] != "debt_repaid"]
    l = build_financial_ledger("NVDA", rows, "USD", as_of=as_of, quote=quote)
    assert l["actionable"] is False
    if mutation == "missing_borrowing":
        assert l["ttm"]["metrics"]["fcfe"]["value"] is None
    else:
        assert l["valuation"]["fair_value_per_listed_unit_usd"] is None


def test_projection_and_terminal_reproduce_ev_independently():
    v = build_financial_ledger(
        "NVDA",
        complete_case(),
        "USD",
        as_of="2026-01-05",
        quote={"price_usd": 20, "as_of": "2026-01-04"},
    )["valuation"]
    w = v["wacc"]["value"]
    t = v["terminal"]
    n = len(v["projection"])
    assert sum(
        p["fcff"] / (1 + w) ** p["year"] for p in v["projection"]
    ) == pytest.approx(v["explicit_pv"])
    tv = t["fcff_next_year"] / (w - t["growth"]) / (1 + w) ** n
    assert tv == pytest.approx(v["terminal_pv"])
    assert v["enterprise_value"] == pytest.approx(v["explicit_pv"] + tv)


def test_mixed_currency_rejected():
    with pytest.raises(ValueError, match="mixed monetary"):
        build_financial_ledger(
            "NVDA",
            balanced() + [obs("cash", 100, unit="TWD")],
            "USD",
            as_of="2026-11-20",
        )


@pytest.mark.parametrize("ticker", ["META", "PFE"])
def test_actual_sec_documents_keep_missing_definitions_visible(ticker):
    import json

    fixture = json.loads(
        (Path(__file__).parent / "fixtures/research_official_excerpts.json").read_text()
    )
    facts = fixture["companies"][ticker]["facts"]
    rows = sec_observations(facts, "USD", date(2026, 11, 20))
    assert rows
    assert all(r["unit"] in ("USD", "shares") for r in rows)
    assert all(r["source"]["accession"] for r in rows)
    # Official excerpt lacks point-in-time shares/operating EBIT respectively: no fabricated substitution.
    if ticker == "META":
        assert pick(rows, "shares_outstanding", instant=True) is None
    if ticker == "PFE":
        current = pick(rows, "revenue")
        assert (
            not current
            or pick(
                rows, "ebit", start=current["period_start"], end=current["period_end"]
            )
            is None
        )


def test_cash_roll_forward_is_not_forced_when_fx_or_scope_is_missing():
    from app.research.financial_ledger import flows_at

    rows = balanced("2025-12-31") + balanced("2026-09-30")
    for k, v in {
        "revenue": 500,
        "ocf": 90,
        "cfi": -60,
        "cff": -35,
        "fx_cash": 5,
    }.items():
        rows.append(obs(k, v, "2026-01-01"))

    def run(rows):
        return operating_period(
            rows,
            {
                "start": "2026-01-01",
                "end": "2026-09-30",
                "metrics": flows_at(rows, "2026-01-01", "2026-09-30", "USD"),
            },
            "USD",
        )["metrics"]

    m = run(rows)
    assert m["cash_bridge"]["value"] == 0
    assert m["cash_bridge_residual"]["value"] == 0
    assert (
        run([r for r in rows if r["metric"] != "fx_cash"])["cash_bridge_residual"][
            "value"
        ]
        is None
    )


def test_adr_metadata_contradicting_official_document_blocks_calculation():
    rows = complete_case() + [obs("adr_ratio", 5, end="2025-12-31", unit="ratio")]
    v = build_financial_ledger(
        "NVDA",
        rows,
        "USD",
        as_of="2026-01-05",
        quote={"price_usd": 20, "as_of": "2026-01-04"},
        adr_ratio=1,
    )["valuation"]
    assert v["fair_value_per_listed_unit_usd"] is None
    assert "Ratio ADR difiere" in v["blocking_reasons"][0]


def test_dedicated_sectors_cannot_enter_generic_dcf():
    l = build_financial_ledger(
        "JPM",
        complete_case(),
        "USD",
        as_of="2026-01-05",
        quote={"price_usd": 20, "as_of": "2026-01-04"},
    )
    assert l["valuation"]["method"] == "RIM"
    assert l["valuation"]["enterprise_value"] is None
    assert l["valuation"]["blocking_reasons"]


def test_disclosed_rounding_can_reconcile_but_cannot_hide_material_conflict():
    precise = {**obs("assets", 32667300000), "precision": 100000}
    coarse = {**obs("assets", 32700000000), "precision": 100000000}
    r = pick([precise, coarse], "assets", instant=True)
    assert r["value"] == 32667300000
    assert r["rounding_reconciliation"]
    assert pick([precise, {**coarse, "value": 33000000000}], "assets")["value"] is None
    # Unknown precision never supplies an invented economic tolerance.
    assert pick([obs("cash", 10), obs("cash", 11)], "cash")["value"] is None


def test_face_and_carrying_debt_bridge_does_not_change_total_scope():
    rows = balanced() + [
        obs("debt_face_disclosed", 250),
        obs("debt_discount_costs", 10),
    ]
    b = balance(rows, "2026-09-30", "USD")
    assert b["metrics"]["debt_carrying_reconstructed"]["value"] == 240
    assert b["metrics"]["debt_book_residual"]["value"] == 0
    assert b["metrics"]["financial_debt"]["value"] == 240
