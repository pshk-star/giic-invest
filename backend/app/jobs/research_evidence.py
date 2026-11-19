"""Build a local Research evidence bundle. Never writes to Supabase or publishes a full run.

Inputs are SEC companyfacts files plus an optional real write=false valuation log and
persisted fundamentals. This is a reproducible local replay, not a production deployment.
"""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from app.research.financial_reconciliation import build_financial_quality


def export(facts_dir, valuations=None, persisted=None):
    values = (valuations or {}).get("resultados", {})
    if (valuations or {}).get("escritura", {}).get("intentada"):
        raise ValueError("evidence input must be a write=false run")
    companies = {}
    sources = []
    for path in sorted(Path(facts_dir).glob("*.json")):
        facts = json.loads(path.read_text())
        if (
            not isinstance(facts, dict)
            or not facts.get("facts")
            or not facts.get("cik")
        ):
            continue
        ticker = path.stem.upper()
        result = values.get(ticker, {})
        original = (persisted or {}).get(ticker, {})
        ccy = result.get("ccy") or original.get("currency")
        quality = build_financial_quality(
            ticker, facts, currency=ccy, engine_inputs=result.get("audit_inputs")
        )
        fund = {k: v for k, v in original.items() if k != "financial_quality"}
        companies[ticker] = {
            "fundamentals": fund,
            "financial_quality": quality,
            "candidate_fair_value_usd": result.get("fair_value_usd"),
            "candidate_source": "approved P0 write=false live run; not a quality-admitted valuation",
            "valuation_status": (
                "no_valorable"
                if quality["valuation_blocked"]
                else result.get("status", "no_valorable")
            ),
            "valuation_blocking_reasons": quality["blocking_reasons"],
            "as_of": (valuations or {}).get("as_of"),
            "quote_date": result.get("precio_fecha"),
            "quote_price": result.get("precio"),
            "name": facts.get("entityName", ticker),
            "ttm_end": result.get("ttm", {}).get("fin_ttm"),
        }
        sources.append(
            {
                "ticker": ticker,
                "url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(facts['cik']):010d}.json",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    return {
        "kind": "local_research_evidence_not_a_publication",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "valuation_run_id": (valuations or {}).get("run_id"),
        "production_writes": 0,
        "disclaimer": "Real SEC observations and read-only persisted data; local replay, not a full governing publication or actionable recommendation.",
        "sources": sources,
        "companies": companies,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--facts-dir", required=True)
    p.add_argument("--valuation-run")
    p.add_argument("--persisted")
    p.add_argument("--output", required=True)
    args = p.parse_args(argv)
    read = lambda f: json.loads(Path(f).read_text()) if f else None
    result = export(args.facts_dir, read(args.valuation_run), read(args.persisted))
    Path(args.output).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                t: {
                    "candidate_fv": r["candidate_fair_value_usd"],
                    "admission": r["valuation_status"],
                    "blocked": r["valuation_blocking_reasons"],
                    "official_metrics": sum(
                        m["official"] is not None
                        for m in r["financial_quality"]["metrics"].values()
                    ),
                }
                for t, r in result["companies"].items()
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
