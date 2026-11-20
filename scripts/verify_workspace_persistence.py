"""Two real API restarts over SQLite and an isolated declared-positions account.
No network interception. Synthetic positions are restored at the end, never investor holdings.
"""

import argparse, json, os, subprocess, sys, time, urllib.request, urllib.parse
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--database", required=True)
p.add_argument("--server-credentials", required=True)
p.add_argument("--user-credentials", required=True)
p.add_argument("--output", required=True)
a = p.parse_args()
server_credentials = json.loads(Path(a.server_credentials).read_text())
user = json.loads(Path(a.user_credentials).read_text())
if user["username"] != "workspace-proof":
    raise RuntimeError("Use only the isolated proof account")
root = Path(__file__).resolve().parents[1]
env = {
    **os.environ,
    "DATABASE_URL": "sqlite:///" + str(Path(a.database).resolve()),
    "ENVIRONMENT": "development",
    "SECRET_KEY": server_credentials["secret"],
    "PYTHONPATH": str(root / "backend"),
}
base = "http://127.0.0.1:8013"
server = None
token = None
quiet = open(os.devnull, "w")


def stop():
    global server
    if server is not None:
        server.terminate()
        server.wait(timeout=15)
        server = None


def start():
    global server, token
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8013",
        ],
        env=env,
        cwd=root / "backend",
        stdout=quiet,
        stderr=quiet,
    )
    for _ in range(100):
        if server.poll() is not None:
            raise RuntimeError("API failed to start")
        try:
            urllib.request.urlopen(base + "/health", timeout=1)
            break
        except Exception:
            time.sleep(0.1)
    login = urllib.request.Request(
        base + "/auth/login",
        data=urllib.parse.urlencode(
            {"username": user["username"], "password": user["password"]}
        ).encode(),
    )
    token = json.load(urllib.request.urlopen(login))["access_token"]


def request(path, method="GET", body=None):
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    return json.load(
        urllib.request.urlopen(
            urllib.request.Request(
                base + path,
                method=method,
                headers=headers,
                data=json.dumps(body).encode() if body is not None else None,
            )
        )
    )


original = None
original_case_ids = set()
new_case_id = None
try:
    start()
    original = request("/workspace/portfolio")
    for position in original["positions"]:
        request("/workspace/portfolio/positions/" + position["ticker"], "DELETE")
    request("/workspace/portfolio/cash", "PUT", {"cash_usd": 7000})
    request(
        "/workspace/portfolio/positions/NVDA",
        "PUT",
        {"quantity": 3, "average_cost_usd": 120},
    )
    original_case_ids = {
        h["id"] for h in request("/workspace/companies/NVDA/hypotheses")["hypotheses"]
    }
    source = request("/research/NVDA")
    v = source["research"]["financial_ledger"]["valuation"]
    case = request(
        "/workspace/companies/NVDA/hypotheses",
        "POST",
        {
            "snapshot_id": source["snapshot_id"],
            "label": "base",
            "wacc": v["wacc"]["value"],
            "growth_initial": v["growth_initial"],
            "growth_terminal": v["assumptions"]["terminal_growth"],
            "roiic_initial": v["assumptions"]["roiic_initial"],
        },
    )
    new_case_id = case["id"]
    before = request("/workspace/portfolio")
    stop()
    start()
    after = request("/workspace/portfolio")
    assert before == after and after["positions"][0]["quantity"] == 3
    assert any(
        h["id"] == new_case_id and h["actionable"] is False
        for h in request("/workspace/companies/NVDA/hypotheses")["hypotheses"]
    )
    result = request(
        "/workspace/portfolio/impact",
        "POST",
        {"ticker": "NVDA", "quantity": 2, "funding": "cash"},
    )
    assert abs(result["before"]["nav_usd"] - result["after"]["nav_usd"]) < 0.00001
    assert request("/workspace/portfolio") == after
    Path(a.output).write_text(
        json.dumps(
            {
                "actual_api_starts": 2,
                "portfolio_unchanged_across_restart": True,
                "private_hypothesis_survived_restart": True,
                "simulation_did_not_mutate_positions": True,
                "synthetic_positions_isolated": True,
                "source_quote": after["positions"][0]["quote"],
                "quantity": 3,
                "cash_usd": 7000,
                "production_touched": False,
            },
            indent=2,
        )
    )
    print(
        "Declared positions and cash survived two real API starts; simulation did not mutate them."
    )
finally:
    if server is not None and token and original is not None:
        if new_case_id and new_case_id not in original_case_ids:
            request("/workspace/hypotheses/" + new_case_id, "DELETE")
        for position in request("/workspace/portfolio")["positions"]:
            request("/workspace/portfolio/positions/" + position["ticker"], "DELETE")
        for position in original["positions"]:
            request(
                "/workspace/portfolio/positions/" + position["ticker"],
                "PUT",
                {
                    "quantity": position["quantity"],
                    "average_cost_usd": position["average_cost_usd"],
                },
            )
        request("/workspace/portfolio/cash", "PUT", {"cash_usd": original["cash_usd"]})
    stop()
    quiet.close()
