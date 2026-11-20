"""Adversarial regressions on original inline-XBRL excerpts, not target Fair Values."""

from datetime import date
from pathlib import Path
import json
import pytest
from app.research.filing_sources import filing_observations, numeric_fact
from app.research.statement_sources import pick

FIXTURES = Path(__file__).parent / "fixtures/ledger"
CLASSES = ["us-gaap:CommonClassAMember", "us-gaap:CommonClassBMember"]


def parse(ticker, content=None, **overrides):
    meta = json.loads((FIXTURES / "inline-metadata.json").read_text())[ticker]
    args = {
        "cik": 1326801 if ticker == "META" else 78003,
        "ccy": "USD",
        "url": meta["url"],
        "accession": meta["accessionNumber"],
        "filed": meta["filingDate"],
        "form": meta["form"],
        "cutoff": date(2026, 11, 20),
        "share_classes": CLASSES if ticker == "META" else None,
    }
    args.update(overrides)
    return filing_observations(
        content or (FIXTURES / (ticker.lower() + "-ix.html")).read_bytes(), **args
    )


def test_real_meta_cover_two_classes_are_not_weighted_averages():
    o = pick(parse("META"), "shares_outstanding", instant=True)
    assert o["value"] == 2214472367 + 341768886
    assert o["period_end"] == "2026-10-16"
    assert o["input_values"][CLASSES[0]]["value"] == 2214472367
    assert o["source"]["class_coverage"] == sorted(CLASSES)


@pytest.mark.parametrize("mutation", ["missing", "conflicting", "unknown", "no_policy"])
def test_incomplete_or_conflicting_classes_do_not_produce_a_total(mutation):
    content = (FIXTURES / "meta-ix.html").read_text()
    if mutation == "missing":
        content = content.replace(
            "dei:EntityCommonStockSharesOutstanding", "other:Unknown", 1
        )
    if mutation == "conflicting":
        start = content.index("<ix:nonFraction")
        end = content.index("</ix:nonFraction>", start) + len("</ix:nonFraction>")
        content = (
            content[:end]
            + content[start:end].replace("2,214,472,367", "2,214,472,368")
            + content[end:]
        )
    if mutation == "unknown":
        content = content.replace("CommonClassBMember", "CommonClassCMember")
    rows = parse(
        "META",
        content.encode(),
        share_classes=None if mutation == "no_policy" else CLASSES,
    )
    assert pick(rows, "shares_outstanding", instant=True) is None


def test_real_pfizer_face_total_is_not_added_to_afs_and_htm():
    r = pick(parse("PFE"), "investments_current", end="2026-09-27", instant=True)
    assert r["value"] == 12448e6
    assert r["source"]["row_label"] == "Short-term investments"


def test_real_pfizer_operating_cost_bridge_includes_restructuring_and_iprd():
    r = pick(parse("PFE"), "ebit", start="2026-01-01", end="2026-09-27")
    assert r["value"] == 10767e6
    assert r["quality"] == "estimated"
    assert (
        r["input_values"]["pfe:RestructuringChargesAndAcquisitionRelatedCosts"]["value"]
        == 1347e6
    )
    assert (
        r["source"]["pretax_residual"] == -1e6
    )  # Published rounded statements; never force to zero.
    assert abs(r["source"]["pretax_residual"]) <= r["source"]["rounding_tolerance"]


def test_missing_cost_or_bad_pretax_identity_cannot_create_ebit():
    content = (FIXTURES / "pfe-ix.html").read_text()
    for changed in [
        content.replace(
            "pfe:AmortizationOfIntangibleAssetsNotAssociatedWithSingleFunction",
            "pfe:Unknown",
        ),
        content.replace("5,902", "9,902"),
    ]:
        assert (
            pick(
                parse("PFE", changed.encode()),
                "ebit",
                start="2026-01-01",
                end="2026-09-27",
            )
            is None
        )


def test_future_filing_wrong_entity_and_wrong_currency_not_admitted():
    assert parse("META", cutoff=date(2026, 1, 1)) == []
    assert parse("META", cik=1) == []
    assert pick(parse("PFE", ccy="EUR"), "investments_current") is None


@pytest.mark.parametrize(
    "attrs,expected",
    [
        (
            {
                "text": ["1,234.5"],
                "scale": "6",
                "sign": "-",
                "format": "ixt:num-dot-decimal",
            },
            -1234500000,
        ),
        ({"text": ["—"], "format": "ixt:fixed-zero"}, 0),
        ({"text": ["—"]}, None),
        ({"text": ["1.234,5"], "format": "ixt:num-comma-decimal"}, None),
        ({"text": ["1"], "scale": "10000"}, None),
        ({"text": ["1"], "xsi:nil": "true"}, None),
    ],
)
def test_sign_scale_and_unsupported_transforms_fail_closed(attrs, expected):
    assert numeric_fact(attrs) == expected
