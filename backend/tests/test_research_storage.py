"""Real SQLite transactions, idempotent replay, append-only history and controlled failures."""

import json
from datetime import date
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError
from app.db.base import Base
from app.research.statement_sources import sec_observations
from app.jobs import financial_research_run as job


def facts(cik):
    return {
        "cik": cik,
        "facts": {
            "us-gaap": {
                k: {
                    "units": {
                        "USD": [
                            {
                                "val": v,
                                "end": "2026-09-30",
                                "filed": "2026-11-01",
                                "form": "10-Q",
                                "accn": "0000000000-26-000001",
                            }
                        ]
                    }
                }
                for k, v in {
                    "Assets": 100,
                    "Liabilities": 40,
                    "StockholdersEquity": 60,
                    "CashAndCashEquivalentsAtCarryingValue": 10,
                }.items()
            }
        },
    }


@pytest.fixture
def local_db(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///" + str(tmp_path / "test.sqlite"))
    monkeypatch.setattr(job, "engine", engine)
    monkeypatch.setattr(job, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(job, "init_db", lambda: Base.metadata.create_all(engine))
    monkeypatch.setattr(job, "local_only", lambda: None)
    monkeypatch.setattr(
        job, "ISSUERS", {"META": (1326801, "USD", 1, []), "PFE": (78003, "USD", 1, [])}
    )
    for t, cik in [("META", 1326801), ("PFE", 78003)]:
        (tmp_path / (t + ".json")).write_text(json.dumps(facts(cik)))
    yield engine, tmp_path
    engine.dispose()


def test_real_sqlite_replay_and_immutable_originals(local_db):
    engine, path = local_db
    first = job.ingest(path, with_filings=False)
    second = job.ingest(path, with_filings=False)
    assert first["snapshots"] == second["snapshots"]
    with engine.connect() as db:
        assert db.scalar(text("select count(*) from financial_research_snapshots")) == 2
        assert db.scalar(text("select count(*) from financial_research_sources")) == 2
    for table in ("financial_research_snapshots", "financial_research_sources"):
        with pytest.raises(IntegrityError), engine.begin() as db:
            db.execute(text("delete from " + table))
        col = "payload_json" if table.endswith("snapshots") else "url"
        with pytest.raises(IntegrityError), engine.begin() as db:
            db.execute(text(f"update {table} set {col}='tampered'"))


def test_provider_failure_leaves_previous_publication_unchanged(local_db):
    engine, path = local_db
    first = job.ingest(path, with_filings=False)
    (path / "PFE.json").unlink()
    with pytest.raises(FileNotFoundError):
        job.ingest(path, with_filings=False)
    with engine.connect() as db:
        assert set(
            db.scalars(text("select id from financial_research_snapshots"))
        ) == set(first["snapshots"].values())


def test_failure_during_transaction_rolls_back_all_documents_and_snapshots(local_db):
    engine, path = local_db
    job.init_db()
    job.immutable_tables()
    with engine.begin() as db:
        db.execute(
            text(
                "CREATE TRIGGER simulated_disk_failure BEFORE INSERT ON financial_research_snapshots WHEN NEW.ticker='PFE' BEGIN SELECT RAISE(ABORT,'simulated publication failure'); END"
            )
        )
    with pytest.raises(IntegrityError):
        job.ingest(path, with_filings=False)
    with engine.connect() as db:
        assert db.scalar(text("select count(*) from financial_research_snapshots")) == 0
        assert db.scalar(text("select count(*) from financial_research_sources")) == 0


def test_production_writer_refused(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        job,
        "get_settings",
        lambda: SimpleNamespace(
            is_production=lambda: True, database_url="sqlite:///local.db"
        ),
    )
    with pytest.raises(RuntimeError, match="production publication is forbidden"):
        job.local_only()


def test_real_http_provider_error_cannot_replace_stored_research(local_db, monkeypatch):
    from urllib.error import URLError

    engine, path = local_db
    first = job.ingest(path, with_filings=False)

    def fail(*args, **kwargs):
        raise URLError("official provider unavailable")

    monkeypatch.setattr(job.urllib.request, "urlopen", fail)
    with pytest.raises(URLError):
        job.ingest(path, refresh=True, with_filings=False)
    with engine.connect() as db:
        assert set(
            db.scalars(text("select id from financial_research_snapshots"))
        ) == set(first["snapshots"].values())


def test_requested_filing_without_admissible_facts_cannot_publish_reduced_coverage(
    local_db,
):
    engine, path = local_db
    first = job.ingest(path, with_filings=False)
    for ticker in ("META", "PFE"):
        (path / (ticker + "-submissions.json")).write_text(
            json.dumps(
                {
                    "filings": {
                        "recent": {
                            "form": ["10-Q"],
                            "filingDate": ["2026-11-01"],
                            "accessionNumber": ["0000000000-26-000001"],
                            "primaryDocument": ["report.htm"],
                        }
                    }
                }
            )
        )
        (path / (ticker + "-filing.html")).write_text(
            "<html>provider error page with HTTP 200</html>"
        )
    with pytest.raises(ValueError, match="Missing official balance"):
        job.ingest(path)
    with engine.connect() as db:
        assert set(
            db.scalars(text("select id from financial_research_snapshots"))
        ) == set(first["snapshots"].values())
