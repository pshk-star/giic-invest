#!/usr/bin/env python3
"""Start the real local GIIC app and API together. No deployment or production connection.
Requires the existing Python environment and frontend npm dependencies.
"""

import argparse, os, socket, sqlite3, subprocess, sys, time, signal
from pathlib import Path

root = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--database", default=str(root.parent / "giic-ledger.sqlite"))
p.add_argument(
    "--credentials", default=str(root.parent / "giic-ledger-credentials.json")
)
p.add_argument("--source-dir", default=str(root.parent / "giic-ledger-sources"))
p.add_argument(
    "--refresh-data",
    action="store_true",
    help="Retrieve official documents again; archived quotes remain explicitly dated",
)
a = p.parse_args()
database = Path(a.database).resolve()
credentials = Path(a.credentials).resolve()
for port in (8011, 5177):
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            raise SystemExit(
                f"Port {port} is already in use. Existing workspace: http://127.0.0.1:5177. No process was stopped."
            )
if not (root / "frontend/node_modules/vite").exists():
    raise SystemExit(
        "Install existing frontend dependencies with npm --prefix frontend ci first."
    )
count = 0
if database.exists():
    with sqlite3.connect(database) as db:
        try:
            count = db.execute(
                "select count(*) from financial_research_snapshots"
            ).fetchone()[0]
        except sqlite3.OperationalError:
            pass
if not count or a.refresh_data:
    env = {
        **os.environ,
        "DATABASE_URL": "sqlite:///" + str(database),
        "ENVIRONMENT": "development",
        "PYTHONPATH": str(root / "backend"),
    }
    subprocess.run(
        [
            sys.executable,
            "-m",
            "app.jobs.financial_research_run",
            "--source-dir",
            str(Path(a.source_dir).resolve()),
            "--refresh",
            "--quotes",
            str(root / "docs/evidence/financial-ledger-prices-2026-11-18.json"),
        ],
        cwd=root,
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
    )
processes = []
def stop_requested(signum, frame):
    raise KeyboardInterrupt

signal.signal(signal.SIGTERM, stop_requested)
try:
    processes.append(
        subprocess.Popen(
            [
                sys.executable,
                str(root / "scripts/research_local.py"),
                "--database",
                str(database),
                "--credentials",
                str(credentials),
            ],
            cwd=root,
            start_new_session=True,
        )
    )
    for _ in range(100):
        if processes[0].poll() is not None:
            raise RuntimeError("API failed to start")
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", 8011)) == 0:
                break
        time.sleep(0.1)
    else:
        raise RuntimeError("API did not become ready on port 8011")
    processes.append(
        subprocess.Popen(
            ["npm", "run", "dev:workspace"],
            cwd=root / "frontend",
            env={**os.environ, "VITE_LOCAL_WORKSPACE": "1"},
            start_new_session=True,
        )
    )
    print("GIIC: http://127.0.0.1:5177", flush=True)
    print(
        "Private local login credentials: "
        + str(credentials)
        + " (do not publish this file)",
        flush=True,
    )
    print(
        "Official research and declared positions persist in: " + str(database),
        flush=True,
    )
    print(
        "No broker connection or actionable recommendations. Ctrl+C stops only these local processes.",
        flush=True,
    )
    while all(child.poll() is None for child in processes):
        time.sleep(0.5)
except KeyboardInterrupt:
    pass
finally:
    for child in reversed(processes):
        try:
            os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for child in reversed(processes):
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)
