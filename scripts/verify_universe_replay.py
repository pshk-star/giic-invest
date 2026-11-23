#!/usr/bin/env python3
"""Read-only public research replay. Never exports accounts, holdings, tokens or SQLite.

PYTHONPATH=backend python scripts/verify_universe_replay.py --export-database /path/local.sqlite --bundle /tmp/universe.json.gz
PYTHONPATH=backend python scripts/verify_universe_replay.py --bundle /tmp/universe.json.gz

Replays normalized, dated research and valuation inputs without network. Source
URLs/hashes remain in the payload; this is not an independent re-audit of filings.
Use research_universe for fresh official-provider ingestion.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3

from app.research.universe_valuation import assess

ROOT = Path(__file__).resolve().parents[1]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--export-database', type=Path)
    args = parser.parse_args()
    if args.export_database:
        # Fixed table/column whitelist. No user data is read or serialized.
        connection = sqlite3.connect(args.export_database.resolve().as_uri() + '?mode=ro', uri=True)
        capital = json.loads((ROOT / 'docs/evidence/economic-inputs/currency-capital-2026-11-23.json').read_text())
        records = []
        for ticker, sid, payload, expected in connection.execute('''
            SELECT e.ticker,e.snapshot_id,s.payload_json,e.assessment_json
            FROM research_universe_entries e JOIN financial_research_snapshots s ON s.id=e.snapshot_id
            WHERE e.status='completed' ORDER BY e.ticker'''):
            assert hashlib.sha256(payload.encode()).hexdigest() == sid, ticker
            records.append(dict(ticker=ticker,snapshot_id=sid,payload_json=payload,expected=json.loads(expected)))
        connection.close()
        args.bundle.parent.mkdir(parents=True, exist_ok=True)
        with gzip.GzipFile(filename=str(args.bundle),mode='wb',mtime=0) as output:
            output.write(canonical(dict(scope='Public normalized research only; no original document binaries or production proof',capital=capital,records=records)).encode())
    with gzip.open(args.bundle,'rt') as source:
        bundle=json.load(source)
    methods={};cases=0;estimated_cases=0;estimated_companies=0
    for record in bundle['records']:
        raw=record['payload_json']
        assert hashlib.sha256(raw.encode()).hexdigest()==record['snapshot_id'],record['ticker']
        expected=record['expected']
        actual=assess(json.loads(raw),bundle['capital'],expected['as_of'])
        assert canonical(actual)==canonical(expected),record['ticker']+': recomputation differs'
        assert actual['actionable'] is False and actual['fair_value_validated'] is None
        method=actual['methodology']['framework'];methods[method]=methods.get(method,0)+1
        for case in actual['cases'].values():
            cases+=1
            for row in case['projection']:
                if 'fcff' in row:
                    assert abs(row['fcff']-(row['nopat']-row['reinvestment']))<=max(1,abs(row['fcff']))*1e-12
            if 'unlevered_ev' in case:
                assert abs(case['unlevered_ev']-case['explicit_pv']-case['terminal_pv'])<=max(1,abs(case['unlevered_ev']))*1e-12
        estimation=actual.get('estimated_valuation') or {}
        if estimation.get('admissible'):
            estimated_companies+=1
            for case in estimation['cases'].values():
                estimated_cases+=1;bridge=case['bridge'];rows=case['projection'];ku=actual['capital_cost']['ku'];growth=case['growth_terminal']
                explicit=sum(r['fcff']/(1+ku)**r['time'] for r in rows)
                terminal=rows[-1]['nopat']*(1+growth)*(1-growth/ku)/(ku-growth)/(1+ku)**rows[-1]['time']
                assert abs(explicit+terminal-bridge['enterprise_value'])<=max(1,abs(bridge['enterprise_value']))*1e-12
                equity=bridge['enterprise_value']+bridge['excess_liquidity']+bridge['noncurrent_investments_estimated']-bridge['identified_debt_leases']-bridge['other_claims_estimated']
                assert abs(equity-bridge['equity_value'])<=max(1,abs(equity))*1e-12
                share=equity/bridge['ordinary_shares_estimated']*bridge['ordinary_per_listed_unit']*bridge['native_to_usd']
                assert abs(share-bridge['fair_value_estimated'])<=max(1,abs(share))*1e-12
    print(json.dumps(dict(recomputed_exactly=len(bundle['records']),scenarios=cases,estimated_scenarios=estimated_cases,estimated_companies=estimated_companies,validated_companies=0,methods=methods,
        bundle_sha256=hashlib.sha256(args.bundle.read_bytes()).hexdigest(),network_used=False,
        original_documents_reaudited=False,production_tested=False,actionable=False),indent=2))


if __name__=='__main__':
    main()
