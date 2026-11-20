#!/usr/bin/env python3
"""Run the actual development API over an ingested SQLite ledger, without production access.
Credentials are generated once in a private file outside the repository (never printed).
Usage: python scripts/research_local.py --database /path/to/ledger.sqlite --credentials /private/path.json
"""

import argparse, json, os, secrets, subprocess, sys
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--database", required=True)
p.add_argument("--credentials", required=True)
a = p.parse_args()
path = Path(a.credentials).resolve()
if not path.exists():
    path.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as f:
        json.dump(
            {
                "username": "research",
                "password": secrets.token_urlsafe(24),
                "secret": secrets.token_urlsafe(48),
            },
            f,
        )
credentials = json.loads(path.read_text())
if path.stat().st_mode & 0o077:
    raise SystemExit("Credentials file must be private (chmod 600)")
repo = Path(__file__).resolve().parents[1]
env = {
    **os.environ,
    "DATABASE_URL": "sqlite:///" + str(Path(a.database).resolve()),
    "ENVIRONMENT": "development",
    "SECRET_KEY": credentials["secret"],
    "ADMIN_USERNAME": credentials["username"],
    "ADMIN_PASSWORD": credentials["password"],
    "CORS_ORIGINS": "http://127.0.0.1:5176,http://127.0.0.1:5177",
    "PYTHONPATH": str(repo / "backend"),
}
subprocess.run(
    [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8011",
    ],
    cwd=repo / "backend",
    env=env,
    check=True,
)
