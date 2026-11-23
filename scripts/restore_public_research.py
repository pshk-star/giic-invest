#!/usr/bin/env python3
"""Restore a verified public research replay into a NEW local SQLite, never user data.

PYTHONPATH=backend python scripts/restore_public_research.py --bundle replay.json.gz --database /tmp/review.sqlite --originals /tmp/evidence/originals
Publication/input dates remain historical: importing never renews freshness.
"""
import argparse,gzip,hashlib,json,os
from datetime import datetime,timezone
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--bundle',type=Path,required=True)
    parser.add_argument('--database',type=Path,required=True);parser.add_argument('--originals',type=Path)
    args=parser.parse_args();target=args.database.resolve()
    if target.exists():raise ValueError('Refusing to overwrite an existing database')
    with gzip.open(args.bundle,'rt') as f:bundle=json.load(f)
    os.environ['DATABASE_URL']='sqlite:///'+str(target);os.environ['ENVIRONMENT']='development'
    from app.db.session import init_db,SessionLocal
    from app.db.models import FinancialResearchSnapshotRow,FinancialResearchSourceRow,ResearchUniverseEntryRow,ResearchBatchRow,ResearchTaskRow
    from app.jobs.research_universe import encode,summary
    from app.jobs.financial_research_run import immutable_tables
    from app.research.universe_valuation import assess
    prepared=[];sources={}
    for record in bundle['records']:
        raw=record['payload_json'];assert hashlib.sha256(raw.encode()).hexdigest()==record['snapshot_id']
        payload=json.loads(raw);expected=record['expected'];actual=assess(payload,bundle['capital'],expected['as_of'])
        if encode(actual)!=encode(expected):raise ValueError('Replay differs: '+record['ticker'])
        stamp=datetime.fromisoformat(expected['as_of']).replace(tzinfo=timezone.utc)
        prepared.append((record,payload,actual,stamp))
        for receipt in payload.get('source_receipts',[]):sources[receipt['sha256']]=receipt
    target.parent.mkdir(parents=True,exist_ok=True);init_db();immutable_tables();loaded=0
    bid='public-replay-'+hashlib.sha256(args.bundle.read_bytes()).hexdigest()[:20]
    with SessionLocal.begin() as db:
        db.add(ResearchBatchRow(id=bid,requested_json=encode({'kind':'public_replay','tickers':[r['ticker'] for r,_,_,_ in prepared]}),
            as_of=min(a['as_of'] for _,_,a,_ in prepared),status='completed'));db.flush()
        for record,payload,actual,stamp in prepared:
            ticker=record['ticker'];sid=record['snapshot_id']
            db.add(FinancialResearchSnapshotRow(id=sid,ticker=ticker,payload_json=record['payload_json'],created_at=stamp));db.flush()
            db.add(ResearchUniverseEntryRow(ticker=ticker,active_batch_id=bid,status='completed',snapshot_id=sid,
                assessment_json=encode(actual),catalog_json=encode(summary(ticker,sid,payload,actual)),updated_at=stamp))
            db.add(ResearchTaskRow(batch_id=bid,ticker=ticker,status='completed',result_json=encode({'snapshot_id':sid,'scope':'historical public replay; no live provider'})))
        for path in args.originals.rglob('*') if args.originals else []:
            if not path.is_file():continue
            raw=path.read_bytes();sha=hashlib.sha256(raw).hexdigest();receipt=sources.get(sha)
            if receipt and db.get(FinancialResearchSourceRow,sha) is None:
                kind='application/pdf' if raw.startswith(b'%PDF-') else 'text/html' if path.suffix in ('.htm','.html') else 'application/json'
                db.add(FinancialResearchSourceRow(sha256=sha,url=receipt['url'],content=raw,media_type=kind,
                    captured_at=datetime.fromisoformat(receipt['captured_at'])));loaded+=1
    print(json.dumps({'imported_public_research':len(prepared),'originals_loaded':loaded,'credentials_or_positions_imported':False,
        'freshness_renewed':False,'production_modified':False}))


if __name__=='__main__':main()
