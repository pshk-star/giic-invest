"""Create an isolated user for real local browser proof, without seeding positions.
Never touches a production database. Writes credentials only to an owner-private file.
"""

import argparse, json, os, secrets
from pathlib import Path
from sqlalchemy import select
from app.jobs.financial_research_run import local_only
from app.db.session import init_db, SessionLocal
from app.db.models import UserRow
from app.security import hash_password

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--credentials", required=True)
args = p.parse_args()
local_only()
init_db()
path = Path(args.credentials)
if not path.exists():
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as f:
        json.dump(
            {"username": "workspace-proof", "password": secrets.token_urlsafe(30)}, f
        )
if path.stat().st_mode & 0o077:
    raise RuntimeError("Credentials must have mode 600")
c = json.loads(path.read_text())
with SessionLocal.begin() as db:
    row = db.scalar(select(UserRow).where(UserRow.username == c["username"]))
    if row is None:
        db.add(
            UserRow(username=c["username"], password_hash=hash_password(c["password"]))
        )
print(
    "Isolated local proof user ready; no positions seeded. Credentials retained privately."
)
