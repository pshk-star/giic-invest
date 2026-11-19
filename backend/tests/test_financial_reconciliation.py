from app.research.financial_reconciliation import build_financial_quality


def facts(
    value=100,
    *,
    unit="USD",
    start="2025-01-01",
    end="2025-12-31",
    filed="2026-02-01",
    name="Revenues"
):
    row = {
        "val": value,
        "start": start,
        "end": end,
        "filed": filed,
        "form": "10-K",
        "accn": "0000000001-26-000001",
    }
    if start is None:
        row.pop("start")
    return {"cik": 1, "facts": {"us-gaap": {name: {"units": {unit: [row]}}}}}


def vendor(value=100, **kwargs):
    row = {
        "totalRevenue": value,
        "date": "2025-12-31",
        "period_start": "2025-01-01",
        **kwargs,
    }
    return {
        "Financials": {
            "Income_Statement": {
                "currency_symbol": "USD",
                "yearly": {"2025-12-31": row},
            }
        }
    }


def report(f=None, v=None, **kwargs):
    return build_financial_quality(
        "ANY", f or {}, v or {}, currency="USD", as_of="2026-03-01", **kwargs
    )


def test_exact_comparison_is_corroboration_not_two_independent_primaries():
    r = report(facts(), vendor())["metrics"]["revenue"]
    assert r["status"] == "corroborated"
    assert r["independent_primary_sources"] == 1
    assert r["official"]["document_url"].startswith("https://www.sec.gov/Archives/")
    assert r["official"]["published_at"] == "2026-02-01"


def test_period_end_alone_does_not_establish_comparability():
    assert (
        report(facts(), vendor(period_start=None))["metrics"]["revenue"]["status"]
        == "not_comparable"
    )
    v = vendor()
    v["Financials"]["Income_Statement"]["currency_symbol"] = "EUR"
    assert report(facts(), v)["metrics"]["revenue"]["status"] == "not_comparable"


def test_zero_missing_sign_and_future_filings_are_distinct():
    assert report(facts(0), vendor(0))["metrics"]["revenue"]["status"] == "corroborated"
    assert report()["metrics"]["revenue"]["official"] is None
    assert (
        report(facts(-100), vendor(100))["metrics"]["revenue"]["status"]
        == "discrepancy"
    )
    assert report(facts(filed="2026-04-01"))["metrics"]["revenue"]["official"] is None


def test_debt_and_shares_never_borrow_incompatible_definitions():
    f = facts(
        500, name="WeightedAverageNumberOfDilutedSharesOutstanding", unit="shares"
    )
    r = report(f)
    assert r["metrics"]["shares_diluted"]["official"]["value"] == 500
    assert r["metrics"]["shares_outstanding"]["official"] is None
    assert r["metrics"]["total_debt"]["official"] is None


def test_stale_actual_cash_input_blocks_only_dependencies_not_other_research():
    f = facts(
        10, start=None, end="2025-01-01", name="CashAndCashEquivalentsAtCarryingValue"
    )
    inputs = {
        "balance_dates": {"cash": "2025-01-01"},
        "annual_observed": {"cash": {"2025-01-01": 10}},
    }
    r = report(f, engine_inputs=inputs)
    assert r["valuation_blocked"]
    assert r["valuation_input_checks"][0]["affects"] == ["equity_bridge"]
    assert r["metrics"]["cash"]["official"]["value"] == 10


def test_unrelated_discrepancy_does_not_invalidate_a_different_input_period():
    r = report(facts(), vendor(150))
    assert r["metrics"]["revenue"]["status"] == "discrepancy"
    assert not r["valuation_blocked"]


def test_ifrs_native_currency_is_supported():
    f = facts(10, unit="TWD", name="RevenueFromContractsWithCustomers")
    f["facts"]["ifrs-full"] = f["facts"].pop("us-gaap")
    a = build_financial_quality("FOREIGN", f, currency="TWD", as_of="2026-03-01")
    assert a["metrics"]["revenue"]["official"]["taxonomy"] == "ifrs-full"
    assert a["metrics"]["revenue"]["official"]["currency"] == "TWD"


def test_ambiguous_official_values_fail_closed():
    f = facts()
    rows = f["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
    rows.append({**rows[0], "val": 200})
    assert report(f)["metrics"]["revenue"]["status"] == "ambiguous"


def test_financial_residual_is_not_hidden_by_a_generic_percentage_band():
    assert (
        report(facts(100), vendor(100.1))["metrics"]["revenue"]["status"]
        == "discrepancy"
    )


def test_derived_fcf_keeps_dates_currency_and_missing_components():
    f = facts(200, name="NetCashProvidedByUsedInOperatingActivities")
    cap = facts(50, name="PaymentsToAcquirePropertyPlantAndEquipment")
    f["facts"]["us-gaap"].update(cap["facts"]["us-gaap"])
    r = report(f)
    assert r["derived_metrics"]["fcf_annual"]["value"] == 150
    f["facts"]["us-gaap"]["PaymentsToAcquirePropertyPlantAndEquipment"]["units"]["USD"][
        0
    ]["end"] = "2024-12-31"
    assert report(f)["derived_metrics"]["fcf_annual"]["value"] is None


def test_provider_update_parser_attaches_quality_automatically():
    from app.providers.edgar import parse_companyfacts

    result = parse_companyfacts(facts(), "ANY")
    assert result.financial_quality["schema_version"] == "financial-quality-v1"
    assert result.financial_quality["ticker"] == "ANY"


def test_real_sec_excerpts_reconstruct_native_metrics_without_adr_or_currency_conversion():
    import json
    from pathlib import Path

    fixture = json.loads(
        (Path(__file__).parent / "fixtures/research_official_excerpts.json").read_text()
    )
    expected = {
        "NVDA": (215938000000, 96676000000, "USD", "2026-01-25"),
        "TSM": (2894307700000, 870170600000, "TWD", "2024-12-31"),
        "META": (200966000000, 46109000000, "USD", "2025-12-31"),
        "PFE": (62579000000, 9075000000, "USD", "2025-12-31"),
        "ASML": (32667300000, 11084900000, "EUR", "2025-12-31"),
    }
    for ticker, (revenue, fcf, currency, end) in expected.items():
        case = fixture["companies"][ticker]
        r = build_financial_quality(
            ticker, case["facts"], currency=case["currency"], as_of="2026-11-19"
        )
        assert r["metrics"]["revenue"]["official"]["value"] == revenue
        assert r["metrics"]["revenue"]["official"]["unit"] == currency
        assert r["metrics"]["revenue"]["official"]["period_end"] == end
        assert r["derived_metrics"]["fcf_annual"]["value"] == fcf
    assert (
        build_financial_quality(
            "TSM",
            fixture["companies"]["TSM"]["facts"],
            currency="TWD",
            as_of="2026-11-19",
        )["metrics"]["revenue"]["status"]
        == "stale"
    )


def test_ttm_checks_actual_used_flows_and_normalizes_only_capex_outflow_sign():
    ends = ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"]

    def block(used, sec=100):
        return {
            "ttm": used,
            "trimestres": [
                {
                    "q_end": e,
                    "sec": sec,
                    "eodhd": -100,
                    "sec_context": {
                        "unit": "USD",
                        "filed": "2026-02-01",
                        "accn": "0000000001-26-000001",
                    },
                }
                for e in ends
            ],
        }

    inputs = {
        "ttm_window": ends,
        "observed_ttm": {"revenue": block(450, sec=112.5), "capex": block(-400)},
    }
    f = facts(400)
    starts = ["2025-01-01", "2025-04-01", "2025-07-01", "2025-10-01"]
    for name in ["Revenues", "PaymentsToAcquirePropertyPlantAndEquipment"]:
        f["facts"]["us-gaap"][name] = {
            "units": {
                "USD": [
                    {
                        "start": start,
                        "end": end,
                        "val": 100,
                        "filed": "2026-02-01",
                        "form": "10-Q",
                        "accn": "0000000001-26-000001",
                    }
                    for start, end in zip(starts, ends)
                ]
            }
        }
    r = report(f, engine_inputs=inputs)
    checks = {c["metric"]: c for c in r["valuation_input_checks"]}
    assert checks["revenue_ttm"]["blocking"] is True
    assert checks["capex_ttm"]["blocking"] is False
    assert checks["capex_ttm"]["used_value"] == 400
    # An EOD-only flow has no official reference; it must not reuse another flow's value.
    inputs["observed_ttm"]["capex"]["trimestres"] = [
        {**p, "sec": None, "sec_context": None}
        for p in inputs["observed_ttm"]["capex"]["trimestres"]
    ]
    del f["facts"]["us-gaap"]["PaymentsToAcquirePropertyPlantAndEquipment"]
    r = report(f, engine_inputs=inputs)
    assert all(c["metric"] != "capex_ttm" for c in r["valuation_input_checks"])


def test_quality_failure_keeps_primary_research_and_marks_failure(monkeypatch):
    from app.providers.edgar import parse_companyfacts
    from app.research import financial_reconciliation

    monkeypatch.setattr(
        financial_reconciliation,
        "build_financial_quality",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")),
    )
    result = parse_companyfacts(facts(), "ANY")
    assert result.as_of == "2025-12-31"
    assert result.financial_quality["valuation_blocked"] is True
    assert result.financial_quality["blocking_reasons"] == [
        "quality_pipeline_failed:RuntimeError"
    ]
