"""Restart a real API twice on isolated port 8012, verify durable snapshots and byte hashes.
Usage: python scripts/verify_research_persistence.py --database ... --credentials ... --output ...
"""

import argparse, hashlib, json, os, sqlite3, subprocess, sys, time, urllib.request, urllib.parse
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--database", required=True)
p.add_argument("--credentials", required=True)
p.add_argument("--output", required=True)
a = p.parse_args()
c = json.loads(Path(a.credentials).read_text())
root = Path(__file__).resolve().parents[1]
env = {
    **os.environ,
    "DATABASE_URL": "sqlite:///" + str(Path(a.database).resolve()),
    "ENVIRONMENT": "development",
    "SECRET_KEY": c["secret"],
    "PYTHONPATH": str(root / "backend"),
}
base = "http://127.0.0.1:8012"
passes = []
for iteration in range(2):
    with open(os.devnull, "w") as quiet:
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8012",
            ],
            env=env,
            cwd=root / "backend",
            stdout=quiet,
            stderr=quiet,
        )
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("API process failed to start")
                try:
                    urllib.request.urlopen(base + "/health", timeout=1)
                    break
                except Exception:
                    time.sleep(0.1)
            req = urllib.request.Request(
                base + "/auth/login",
                data=urllib.parse.urlencode(
                    {"username": c["username"], "password": c["password"]}
                ).encode(),
            )
            token = json.load(urllib.request.urlopen(req))["access_token"]
            ids = {}
            db = sqlite3.connect(a.database)
            for t in ["NVDA", "TSM", "META", "PFE", "ASML"]:
                data = json.load(
                    urllib.request.urlopen(
                        urllib.request.Request(
                            base + "/research/" + t,
                            headers={"Authorization": "Bearer " + token},
                        )
                    )
                )
                encoded = db.execute(
                    "select payload_json from financial_research_snapshots where id=?",
                    (data["snapshot_id"],),
                ).fetchone()[0]
                assert (
                    hashlib.sha256(encoded.encode()).hexdigest() == data["snapshot_id"]
                )
                assert json.loads(encoded) == data["research"]
                ids[t] = data["snapshot_id"]
            db.close()
            passes.append(ids)
        finally:
            server.terminate()
            server.wait(timeout=15)
assert passes[0] == passes[1]
Path(a.output).write_text(
    json.dumps(
        {
            "actual_api_restarts": 2,
            "snapshot_ids_unchanged": True,
            "database_bytes_match_api": True,
            "snapshots": passes[0],
            "production_tested": False,
        },
        indent=2,
    )
)
print("Persistent database and API verified across two real process starts")
