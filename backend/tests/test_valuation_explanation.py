"""Financial disclosure must not change value or invent financing/zero balances."""

from app.research.valuation_explanation import (
    equity_bridge_controls,
    financing_diagnostic,
)
from app.research.financial_ledger import balance
from .test_financial_ledger import balanced, obs


def test_available_investments_not_reported_as_a_missing_adjustment():
    controls = equity_bridge_controls(balance(balanced(), "2026-09-30", "USD"))
    by_code = {c["code"]: c for c in controls}
    assert by_code["investments_disclosure"]["passed"] is True
    assert by_code["investments_disclosure"]["value"] == 20
    assert by_code["minority_claims"]["passed"] is False
    assert by_code["minority_claims"]["value"] is None
    assert by_code["finance_lease_classification"]["passed"] is False


def test_explicit_zero_is_distinct_from_absence_and_positive_lease_is_not_double_counted():
    b = balance(
        balanced() + [obs("nci", 0), obs("finance_leases", 0)], "2026-09-30", "USD"
    )
    assert all(c["passed"] for c in equity_bridge_controls(b))
    b = balance(
        balanced() + [obs("nci", 0), obs("finance_leases", 10)], "2026-09-30", "USD"
    )
    c = next(
        c
        for c in equity_bridge_controls(b)
        if c["code"] == "finance_lease_classification"
    )
    assert c["passed"] is False
    assert "dos veces" in c["reason"]
    assert b["metrics"]["financial_debt"]["value"] == 240


def test_financing_need_is_nominal_negative_fcff_without_positive_year_netting():
    rows = [
        {"year": 1, "nopat": 90, "reinvestment": 150, "fcff": -60},
        {"year": 2, "nopat": 100, "reinvestment": 130, "fcff": -30},
        {"year": 3, "nopat": 110, "reinvestment": 10, "fcff": 100},
    ]
    d = financing_diagnostic(rows)
    assert (
        d["gross_negative_fcff"] == 90
    )  # not -10: later inflow cannot finance earlier cash deficits automatically
    assert d["negative_fcff_years"] == [1, 2]
    assert d["first_year_reinvestment_over_nopat"] == 150 / 90
    assert d["funding_capacity_verified"] is False


def test_nonnegative_fcff_does_not_certify_solvency_or_hide_no_projection():
    assert financing_diagnostic([]) is None
    d = financing_diagnostic([{"year": 1, "nopat": 90, "reinvestment": 50, "fcff": 40}])
    assert d["requires_financing_plan"] is False
    assert d["gross_negative_fcff"] == 0
    assert d["funding_capacity_verified"] is False
