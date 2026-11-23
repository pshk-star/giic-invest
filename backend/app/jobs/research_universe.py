"""Durable, incremental LOCAL research batches. No Supabase/governed feed writes.
python -m app.jobs.research_universe --tickers MSFT KO JPM O XOM
--universe reuses valuation_universe.json; --limit bounds work, --resume continues it.
"""
import argparse,hashlib,json,os,re,threading,time
from datetime import date,datetime,timezone
from pathlib import Path
from uuid import uuid4
from sqlalchemy import select,update,or_,and_
from app.config import get_settings
from app.db.session import SessionLocal,init_db
from app.db.models import ResearchBatchRow,ResearchTaskRow,ResearchUniverseEntryRow,FinancialResearchSnapshotRow,FinancialResearchSourceRow
from app.research.official_http import OfficialHTTP
from app.research.company_research import investigate
from app.research.universe_valuation import assess,VERSION,compact
from app.research.investment_workspace import catalog_entry

ROOT=Path(__file__).resolve().parents[3]
_worker_lock=threading.Lock();_worker=None
TERMINAL={'completed','failed','superseded'}

def local_only():
    s=get_settings()
    if s.is_production() or not s.database_url.startswith('sqlite:///'):
        raise ValueError('Research queue is development SQLite only; no production authorization')

def capital_profile():
    path=Path(os.getenv('GIIC_CAPITAL_PROFILE',str(ROOT/'docs/evidence/economic-inputs/currency-capital-2026-11-23.json')))
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return {'currency':None,'industries':{},'sources':{}}

def encode(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)

def failure(ticker,as_of,message):
    return {'schema_version':'valuation-assessment-v1','engine_version':VERSION,'as_of':as_of,'ticker':ticker,
        'valuation_level':'diagnostic','status':'failed','currency':None,'methodology':{'method':'diagnostic','framework':'not_valuable','reason':message,'factor_family':'specialized'},
        'price':None,'quote_usable':False,'quality':{},'cases':{},'conditional_range':None,'diagnostic_range':None,
        'per_share_range':None,'margin_of_safety_conditional':None,'blocking_reasons':[message],
        'risks':['Fallo de investigación: un snapshot anterior no conserva automáticamente valor actual.'],
        'actionable':False,'methodology_validated':False,'fair_value_validated':None}

def summary(ticker,sid,payload,assessment):
    if payload:
        result=catalog_entry(ticker,sid,payload)
    else:
        result={'ticker':ticker,'snapshot_id':None,'issuer':{'name':ticker},'currency':None,'balance_date':None,
            'ttm_start':None,'ttm_end':None,'revenue':None,'fcf':None,'cfo':None,'roic':None,'debt':None,
            'factors':{'revenue_cagr':None,'net_margin':None,'fcf_margin':None},'growth_period':None,'quote':None}
    return {**result,'assessment':compact(assessment),'valuation_status':assessment['status'],
        'blocking_reasons':assessment['blocking_reasons'],'actionable':False}

def enqueue(tickers,*,force=False,as_of=None,kind='research_partial'):
    local_only();tickers=list(dict.fromkeys(t.strip().upper() for t in tickers));as_of=as_of or date.today().isoformat()
    if not 1<=len(tickers)<=1000 or any(not re.fullmatch(r'[A-Z0-9][A-Z0-9.\-]{0,31}',t) for t in tickers):
        raise ValueError('Request 1–1000 valid ticker symbols')
    if as_of>date.today().isoformat():raise ValueError('Future research as_of forbidden')
    with SessionLocal.begin() as db:
        if not force:
            active=[db.get(ResearchUniverseEntryRow,t) for t in tickers]
            ids={e.active_batch_id for e in active if e and e.status in ('queued','running')}
            if len(ids)==1 and all(e and e.status in ('queued','running') for e in active):
                prior=db.get(ResearchBatchRow,next(iter(ids)))
                if json.loads(prior.requested_json)['tickers']==tickers:return prior.id
        bid=str(uuid4());db.add(ResearchBatchRow(id=bid,requested_json=encode({'tickers':tickers,'kind':kind}),as_of=as_of,force=int(force),status='queued'));db.flush()
        for t in tickers:
            db.add(ResearchTaskRow(batch_id=bid,ticker=t,status='queued',attempts=0))
            entry=db.get(ResearchUniverseEntryRow,t)
            if entry is None:db.add(ResearchUniverseEntryRow(ticker=t,active_batch_id=bid,status='queued'))
            else:entry.active_batch_id=bid;entry.status='queued'
    return bid

def batch_status(bid):
    with SessionLocal() as db:
        job=db.get(ResearchBatchRow,bid)
        if not job:raise KeyError(bid)
        tasks=list(db.scalars(select(ResearchTaskRow).where(ResearchTaskRow.batch_id==bid).order_by(ResearchTaskRow.ticker)))
        counts={s:sum(t.status==s for t in tasks) for s in ['queued','running','completed','failed','superseded']}
        return {'id':bid,'kind':json.loads(job.requested_json)['kind'],'as_of':job.as_of,'status':job.status,
            'requested_count':len(tasks),'counts':counts,'items':[{'ticker':t.ticker,'status':t.status,'attempts':t.attempts,
                'error':t.error,'result':json.loads(t.result_json) if t.result_json else None} for t in tasks],
            'publication':'incremental local research, not a full-universe governing valuation','actionable':False}

def previous_payload(db,ticker):
    row=db.scalar(select(FinancialResearchSnapshotRow).where(FinancialResearchSnapshotRow.ticker==ticker)
        .order_by(FinancialResearchSnapshotRow.created_at.desc(),FinancialResearchSnapshotRow.id.desc()).limit(1))
    if not row:return None
    if hashlib.sha256(row.payload_json.encode()).hexdigest()!=row.id:raise ValueError('Stored snapshot integrity failure')
    return json.loads(row.payload_json)

def reconcile_stored(previous,profile,as_of):
    from copy import deepcopy
    from app.research.capital_structure import build_structure
    if previous is None:raise ValueError('No existing research to reconcile')
    payload=deepcopy(previous);documents=[]
    with SessionLocal() as db:
        for receipt in payload.get('source_receipts',[]):
            if not receipt.get('url','').lower().endswith(('.htm','.html')):continue
            source=db.get(FinancialResearchSourceRow,receipt['sha256'])
            if source is None:raise ValueError('Original filing missing: '+receipt['sha256'])
            if hashlib.sha256(source.content).hexdigest()!=receipt['sha256']:raise ValueError('Original filing hash mismatch')
            documents.append({'url':receipt['url'],'content':source.content})
    payload['research_as_of']=as_of;payload['capital_structure']=build_structure(payload,documents)
    return payload,assess(payload,profile,as_of),{}

def process_batch(bid,limit=None,client_factory=None):
    local_only();processed=0
    with SessionLocal() as db:
        batch=db.get(ResearchBatchRow,bid)
        if not batch:raise KeyError(bid)
        kind=json.loads(batch.requested_json)['kind'];tickers=json.loads(batch.requested_json)['tickers'];as_of=batch.as_of;force=bool(batch.force)
    profile=capital_profile()
    eod_session=None
    if kind=='research_eodhd':
        from app.research.eodhd_pipeline import WorkspaceEodhd
        eod_session=WorkspaceEodhd(os.getenv('GIIC_EODHD_CACHE_DIR',str(ROOT.parent/'giic-eodhd-cache')),get_settings().eodhd_api_key)
    for ticker in tickers:
        if limit is not None and processed>=limit:break
        now=time.time();lease=now+900
        with SessionLocal.begin() as db:
            task=db.get(ResearchTaskRow,(bid,ticker));entry=db.get(ResearchUniverseEntryRow,ticker)
            if task.status in TERMINAL:continue
            if entry.active_batch_id!=bid:
                task.status='superseded';task.error='A newer deliberately requested research batch owns this ticker';continue
            claimed=db.execute(update(ResearchTaskRow).where(ResearchTaskRow.batch_id==bid,ResearchTaskRow.ticker==ticker,
                or_(ResearchTaskRow.status=='queued',and_(ResearchTaskRow.status=='running',ResearchTaskRow.lease_until<=now)))
                .values(status='running',lease_until=lease,attempts=ResearchTaskRow.attempts+1))
            if claimed.rowcount!=1:continue
            db.get(ResearchBatchRow,bid).status='running';entry.status='running'
            previous=None;previous_error=None
            try:previous=previous_payload(db,ticker)
            except Exception as exc:previous_error=exc
        processed+=1
        http=None
        eod_start=(eod_session.network_requests,eod_session.cache_hits,len(eod_session.receipts),eod_session.weighted_reserved) if eod_session else (0,0,0,0)
        try:
            if previous_error:raise previous_error
            http=(client_factory() if client_factory else OfficialHTTP(os.getenv('GIIC_RESEARCH_CACHE_DIR',str(ROOT.parent/'giic-universe-cache')),force=force))
            if kind in ('research_reconciliation','research_eodhd'):
                payload,assessment,docs=reconcile_stored(previous,profile,as_of)
                if eod_session is not None:
                    from app.research.eodhd_pipeline import enrich
                    payload,extra_docs=enrich(payload,eod_session,as_of);docs.update(extra_docs)
                    assessment=assess(payload,profile,as_of)
            else:payload,assessment,docs=investigate(ticker,http,profile,as_of,previous)
            encoded=encode(payload);sid=hashlib.sha256(encoded.encode()).hexdigest()
            card=summary(ticker,sid,payload,assessment)
            with SessionLocal.begin() as db:
                task=db.get(ResearchTaskRow,(bid,ticker));entry=db.get(ResearchUniverseEntryRow,ticker)
                if task.status!='running' or task.lease_until!=lease:continue
                if entry.active_batch_id!=bid:task.status='superseded';continue
                reused=db.get(FinancialResearchSnapshotRow,sid) is not None
                for sha,doc in docs.items():
                    if db.get(FinancialResearchSourceRow,sha) is None:
                        db.add(FinancialResearchSourceRow(sha256=sha,url=doc['url'],content=doc['content'],media_type=doc['media_type'],captured_at=datetime.fromisoformat(doc['captured_at'])))
                if not reused:db.add(FinancialResearchSnapshotRow(id=sid,ticker=ticker,payload_json=encoded,created_at=datetime.now(timezone.utc)))
                db.flush()
                entry.snapshot_id=sid;entry.assessment_json=encode(assessment);entry.catalog_json=encode(card);entry.status='completed';entry.updated_at=datetime.now(timezone.utc)
                task.status='completed';task.lease_until=None;task.result_json=encode({'snapshot_id':sid,'valuation_status':assessment['status'],
                    'method':assessment['methodology']['method'],'network_requests':http.network_requests+(eod_session.network_requests-eod_start[0] if eod_session else 0),'cache_hits':http.cache_hits+(eod_session.cache_hits-eod_start[1] if eod_session else 0),
                    'eodhd_network_requests':eod_session.network_requests-eod_start[0] if eod_session else 0,
                    'eodhd_weighted_reserved':eod_session.weighted_reserved-eod_start[3] if eod_session else 0,
                    'reused_snapshot':reused,'source_receipts':http.receipts+(eod_session.receipts[eod_start[2]:] if eod_session else [])})
        except Exception as exc:
            message=type(exc).__name__+': '+str(exc)[:800];assessment=failure(ticker,as_of,message)
            with SessionLocal.begin() as db:
                task=db.get(ResearchTaskRow,(bid,ticker));entry=db.get(ResearchUniverseEntryRow,ticker)
                if task.status!='running' or task.lease_until!=lease:continue
                if entry.active_batch_id!=bid:task.status='superseded';continue
                task.status='failed';task.error=message;task.lease_until=None;task.result_json=encode({'network_requests':http.network_requests if http else 0,'cache_hits':http.cache_hits if http else 0})
                entry.status='failed';entry.assessment_json=encode(assessment);entry.catalog_json=encode(summary(ticker,None,None,assessment));entry.updated_at=datetime.now(timezone.utc)
                # Previous snapshot remains immutable and accessible as history, not current FV.
    with SessionLocal.begin() as db:
        states=list(db.scalars(select(ResearchTaskRow.status).where(ResearchTaskRow.batch_id==bid)))
        batch=db.get(ResearchBatchRow,bid)
        if all(s in TERMINAL for s in states):batch.status='completed_with_errors' if 'failed' in states else 'completed'
        elif 'running' not in states:batch.status='queued'
    return batch_status(bid)

def import_stored(refresh_existing=False):
    """Populate compact catalog assessments without replacing original five-ledger history."""
    local_only();profile=capital_profile();as_of=date.today().isoformat()
    with SessionLocal() as db:
        candidates=list(db.scalars(select(FinancialResearchSnapshotRow.ticker).distinct()))
        tickers=[]
        for ticker in candidates:
            entry=db.get(ResearchUniverseEntryRow,ticker)
            if entry is None or (refresh_existing and entry.status=='completed'):tickers.append(ticker)
    bid=str(uuid4())
    with SessionLocal.begin() as db:
        db.add(ResearchBatchRow(id=bid,requested_json=encode({'tickers':tickers,'kind':'stored_reassessment'}),as_of=as_of,status='completed'));db.flush()
        for ticker in tickers:
            entry=db.get(ResearchUniverseEntryRow,ticker)
            if entry and (not refresh_existing or entry.status!='completed'):continue
            payload=previous_payload(db,ticker);assessment=assess(payload,profile,as_of)
            row=db.scalar(select(FinancialResearchSnapshotRow).where(FinancialResearchSnapshotRow.ticker==ticker).order_by(FinancialResearchSnapshotRow.created_at.desc(),FinancialResearchSnapshotRow.id.desc()).limit(1))
            if entry:
                entry.active_batch_id=bid;entry.snapshot_id=row.id;entry.assessment_json=encode(assessment)
                entry.catalog_json=encode(summary(ticker,row.id,payload,assessment));entry.updated_at=datetime.now(timezone.utc)
            else:db.add(ResearchUniverseEntryRow(ticker=ticker,active_batch_id=bid,status='completed',snapshot_id=row.id,
                assessment_json=encode(assessment),catalog_json=encode(summary(ticker,row.id,payload,assessment))))
            db.add(ResearchTaskRow(batch_id=bid,ticker=ticker,status='completed',result_json=encode({'snapshot_id':row.id,'transport':'stored original sources; not refetched'})))
    return bid

def kick_worker():
    local_only()
    global _worker
    with _worker_lock:
        if _worker and _worker.is_alive():return
        def work():
            global _worker
            def pending():
                with SessionLocal() as db:
                    return db.scalar(select(ResearchTaskRow.batch_id).where(or_(ResearchTaskRow.status=='queued',
                        and_(ResearchTaskRow.status=='running',ResearchTaskRow.lease_until<=time.time()))).limit(1))
            try:
                while (bid:=pending()) is not None:process_batch(bid)
            finally:
                with _worker_lock:_worker=None
                if pending() is not None:kick_worker()
        _worker=threading.Thread(target=work,name='giic-research-worker',daemon=True);_worker.start()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--tickers',nargs='*');p.add_argument('--universe',action='store_true')
    p.add_argument('--resume');p.add_argument('--force',action='store_true');p.add_argument('--limit',type=int);p.add_argument('--queue-only',action='store_true');p.add_argument('--import-stored',action='store_true');p.add_argument('--reassess-stored',action='store_true');p.add_argument('--reconcile-stored',action='store_true');p.add_argument('--eodhd-stored',action='store_true')
    a=p.parse_args();local_only();init_db()
    from app.jobs.financial_research_run import immutable_tables
    immutable_tables()
    if a.reconcile_stored or a.eodhd_stored:
        with SessionLocal() as db:
            selected=list(db.scalars(select(ResearchUniverseEntryRow.ticker).where(ResearchUniverseEntryRow.status=='completed').order_by(ResearchUniverseEntryRow.ticker)))
        chosen=a.tickers or selected
        if any(t not in selected for t in chosen):raise ValueError('Reconciliation only accepts existing completed research; cannot expand universe')
        bid=enqueue(chosen,kind='research_eodhd' if a.eodhd_stored else 'research_reconciliation')
        print(json.dumps(process_batch(bid,a.limit),ensure_ascii=False,indent=2));return
    if a.import_stored or a.reassess_stored:print(json.dumps(batch_status(import_stored(a.reassess_stored)),default=str));return
    tickers=json.loads(Path(__file__).with_name('valuation_universe.json').read_text())['tickers'] if a.universe else a.tickers
    bid=a.resume or enqueue(tickers or [],force=a.force,kind='research_universe' if a.universe else 'research_partial')
    result=batch_status(bid) if a.queue_only else process_batch(bid,a.limit)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
