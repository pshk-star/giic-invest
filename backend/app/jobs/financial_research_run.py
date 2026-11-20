"""Local, real-service financial research ingestion. Never publishes governing valuations.

python -m app.jobs.financial_research_run --source-dir /path/to/originals
--refresh retrieves original issuer documents. Cached documents are explicitly labelled.
Only a development SQLite database is admitted; all five snapshots publish atomically.
"""

from __future__ import annotations
import argparse
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
import urllib.request
from sqlalchemy import text
from app.config import get_settings
from app.db.session import init_db, SessionLocal, engine
from app.db.models import FinancialResearchSourceRow, FinancialResearchSnapshotRow
from app.research.statement_sources import sec_observations, pdf_observations
from app.research.financial_ledger import build_financial_ledger
from app.research.filing_sources import filing_observations
from app.research.economic_case import economic_case, disclosure_evidence, guidance_evidence
from app.research.statement_sources import pdf_pages
from app.research.statement_sources import pick
from app.research.economic_dcf import build_scenarios

ISSUERS = {
    "NVDA": (
        1045810,
        "USD",
        1,
        [
            (
                "NVDA-news.pdf",
                "nvidia",
                "https://nvidianews.nvidia.com/_gallery/download_pdf/6afcc55b3d633299c104d103/",
            )
        ],
    ),
    "META": (1326801, "USD", 1, []),
    "PFE": (78003, "USD", 1, []),
    "TSM": (
        1046179,
        "TWD",
        5,
        [
            (
                "TSM-IR.pdf",
                "tsmc",
                "https://investor.tsmc.com/english/encrypt/files/encrypt_file/reports/2026-10/3a94d1034b9e6b22446b674f7aaf3d088a12a193/FS.pdf",
            ),
            (
                "TSM-prior.pdf",
                "tsmc",
                "https://investor.tsmc.com/english/encrypt/files/encrypt_file/reports/2025-10/5db3e377172cf60a48e4a3a2d7fb46963789ec51/FS.pdf",
            ),
            (
                "TSM-FY.pdf",
                "tsmc",
                "https://investor.tsmc.com/english/encrypt/files/encrypt_file/reports/2026-02/cb73d5f4e019a8f6d7a494a0f8f6c6da2dfc4ee2/FS.pdf",
            ),
        ],
    ),
    "ASML": (
        937966,
        "EUR",
        1,
        [
            (
                "ASML-alt.pdf",
                "asml",
                "https://www.investor.asml.com/static-files/d310262b-d037-485d-83b5-92c93cc462f0",
            )
        ],
    ),
}


def local_only():
    settings = get_settings()
    if settings.is_production() or not settings.database_url.startswith("sqlite:///"):
        raise RuntimeError(
            "This verification writer only admits development SQLite; production publication is forbidden"
        )


def immutable_tables():
    # SQLite append-only enforcement applies even to raw SQL, not merely ORM conventions.
    with engine.begin() as db:
        for table in ("financial_research_sources", "financial_research_snapshots"):
            for op in ("UPDATE", "DELETE"):
                db.execute(
                    text(
                        f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT, 'immutable research history'); END"
                    )
                )


def ingest(source_dir, *, refresh=False, quote_path=None, with_filings=True):
    local_only()
    source_dir = Path(source_dir)
    source_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    as_of = now.date().isoformat()
    documents = {}
    payloads = {}
    receipts = []
    quote_document = json.loads(Path(quote_path).read_text()) if quote_path else {}
    quotes = quote_document.get("resultados", {})

    def capture(filename, url, media):
        path = source_dir / filename
        if refresh:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "GIIC financial research contact research@giic.local",
                    "Accept": "application/json,application/pdf,*/*",
                },
            )
            with urllib.request.urlopen(req, timeout=45) as r:
                data = r.read(32 * 1024 * 1024 + 1)
            if len(data) > 32 * 1024 * 1024:
                raise ValueError("source exceeds 32 MiB")
            path.write_bytes(data)
        else:
            data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        documents[sha] = (url, media, data)
        receipts.append(
            {
                "url": url,
                "sha256": sha,
                "bytes": len(data),
                "transport": (
                    "live HTTPS"
                    if refresh
                    else "local original bytes (network not asserted)"
                ),
                "captured_at": datetime.fromtimestamp(
                    path.stat().st_mtime, timezone.utc
                ).isoformat(),
            }
        )
        return path, sha

    for ticker, (cik, ccy, adr, pdfs) in ISSUERS.items():
        facts_path, sha = capture(
            ticker + ".json",
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json",
            "application/json",
        )
        facts = json.loads(facts_path.read_bytes())
        obs = sec_observations(facts, ccy, date.fromisoformat(as_of))
        guidance = None
        for o in obs:
            o["source"]["sha256"] = sha
        for name, profile, url in pdfs:
            path, _ = capture(name, url, "application/pdf")
            obs.extend(pdf_observations(path, profile, url, as_of, fiscal_history=obs))
            if profile == "nvidia":
                guidance = guidance_evidence("\n".join(pdf_pages(path)), url,
                    hashlib.sha256(path.read_bytes()).hexdigest(), as_of)
        discovery_sha = None
        disclosures = []
        submissions = {}
        if with_filings:
            submissions_path, discovery_sha = capture(
                ticker + "-submissions.json",
                f"https://data.sec.gov/submissions/CIK{cik:010d}.json",
                "application/json",
            )
            submissions = json.loads(submissions_path.read_bytes())
            recent = submissions["filings"]["recent"]
            eligible = [
                i
                for i, f in enumerate(recent["form"])
                if f in ("10-Q", "10-K", "20-F") and recent["filingDate"][i] <= as_of
            ]
            if not eligible:
                raise ValueError(f"No dated official filing available for {ticker}")
            selected = [eligible[0]]
            # A complete annual operating statement is required for the FY+YTD−YTD bridge.
            if ticker in ("PFE", "NVDA"):
                annual = next(
                    (i for i in eligible if recent["form"][i] == "10-K"), None
                )
                if annual is not None and annual not in selected:
                    selected.append(annual)
            for index in selected:
                accession = recent["accessionNumber"][index]
                filing_url = f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace("-", "")}/{recent["primaryDocument"][index]}'
                filename = ticker + (
                    "-filing.html" if index == selected[0] else "-annual-filing.html"
                )
                filing_path, _ = capture(filename, filing_url, "text/html")
                parsed_filing = filing_observations(
                    filing_path.read_bytes(),
                    cik=cik,
                    ccy=ccy,
                    url=filing_url,
                    accession=accession,
                    filed=recent["filingDate"][index],
                    form=recent["form"][index],
                    cutoff=date.fromisoformat(as_of),
                    share_classes=(
                        ["us-gaap:CommonClassAMember", "us-gaap:CommonClassBMember"]
                        if ticker == "META"
                        else None
                    ),
                )
                if not any(o["metric"] == "assets" for o in parsed_filing):
                    raise ValueError(
                        f"Missing official balance in requested filing: {ticker} {accession}"
                    )
                obs.extend(parsed_filing)
                disclosures.extend(disclosure_evidence(
                    filing_path.read_bytes(), filing_url,
                    max(o["period_end"] for o in parsed_filing if o["metric"] == "assets"),
                    recent["filingDate"][index],
                ))
        q = quotes.get(ticker, {})
        quote = (
            {
                "price_usd": q.get("precio"),
                "as_of": q.get("precio_fecha"),
                "source": quote_document.get("source")
                or "Read-only archived governing run; not a live quote",
                "live_verified": False,
            }
            if q
            else None
        )
        ledger = build_financial_ledger(
            ticker, obs, ccy, as_of=as_of, quote=quote, adr_ratio=adr
        )
        ledger["economic_case"] = economic_case(ledger, disclosures, guidance)
        if ticker == "NVDA":
            quarter=pick(obs,"reported_quarter_revenue",end=ledger["balance"]["period_end"])
            profile_path=Path(__file__).resolve().parents[3]/"docs/evidence/economic-inputs/nvda-capital-2026-11-20.json"
            profile=json.loads(profile_path.read_text())
            try:
                if quarter is None:
                    raise ValueError("NVDA economic model requires original quarter revenue; no fallback")
                ledger["economic_model_observed_q3_revenue"]=quarter["value"]
                ledger["economic_model"]=build_scenarios(ledger,profile)
            except ValueError as exc:
                ledger["economic_model"]={"schema_version":"economic-dcf-v1","status":"blocked",
                    "blocking_reason":str(exc),"validated_fair_value":None,"actionable":False}
        payloads[ticker] = {
            "issuer": {
                "name": facts.get("entityName", ticker),
                "cik": cik,
                "industry": submissions.get("sicDescription"),
                "sic": submissions.get("sic"),
                "source": f"https://data.sec.gov/submissions/CIK{cik:010d}.json",
            },
            "quote": quote,
            "financial_ledger": ledger,
            "source_receipts": [
                r
                for r in receipts
                if r["sha256"]
                in ({o["source"].get("sha256") for o in obs} | {discovery_sha})
            ],
            "environment": "local development; no production publication",
            "observations": obs,
        }
    # Fetch/parse everything before touching snapshots. One transaction for all originals and ledgers.
    init_db()
    immutable_tables()
    ids = {}
    with SessionLocal.begin() as db:
        for sha, (url, media, data) in documents.items():
            if db.get(FinancialResearchSourceRow, sha) is None:
                db.add(
                    FinancialResearchSourceRow(
                        sha256=sha,
                        url=url,
                        media_type=media,
                        content=data,
                        captured_at=now,
                    )
                )
        for ticker, payload in payloads.items():
            encoded = json.dumps(
                payload, sort_keys=True, separators=(",", ":"), allow_nan=False
            )
            sid = hashlib.sha256(encoded.encode()).hexdigest()
            ids[ticker] = sid
            if db.get(FinancialResearchSnapshotRow, sid) is None:
                db.add(
                    FinancialResearchSnapshotRow(
                        id=sid, ticker=ticker, payload_json=encoded, created_at=now
                    )
                )
    return {
        "as_of": as_of,
        "snapshots": ids,
        "sources": receipts,
        "production_modified": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--quotes")
    parser.add_argument("--receipt")
    parser.add_argument(
        "--skip-filings",
        action="store_true",
        help="Deliberate reduced-coverage replay; not the complete official-source verification",
    )
    args = parser.parse_args()
    result = ingest(
        args.source_dir,
        refresh=args.refresh,
        quote_path=args.quotes,
        with_filings=not args.skip_filings,
    )
    output = json.dumps(result, indent=2)
    if args.receipt:
        Path(args.receipt).write_text(output)
    print(output)
