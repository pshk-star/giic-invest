"""Queue/cache tests simulate provider transport only; live demonstrations are separate."""
import io,json,time,hashlib
from types import SimpleNamespace
from datetime import datetime,timezone
import pytest
from sqlalchemy import create_engine,select
from sqlalchemy.orm import sessionmaker
from app.db.base import Base
from app.db.models import ResearchTaskRow,ResearchUniverseEntryRow,FinancialResearchSnapshotRow
from app.jobs import research_universe as job
from app.research.official_http import OfficialHTTP

@pytest.fixture
def local(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'queue.sqlite'));Base.metadata.create_all(engine)
    sessions=sessionmaker(bind=engine);monkeypatch.setattr(job,'SessionLocal',sessions)
    monkeypatch.setattr(job,'get_settings',lambda:SimpleNamespace(is_production=lambda:False,database_url='sqlite:///local'))
    monkeypatch.setattr(job,'capital_profile',lambda:{})
    monkeypatch.setattr(job,'summary',lambda t,s,p,a:{'ticker':t,'snapshot_id':s,'assessment':a})
    class Client:
        network_requests=0;cache_hits=0;receipts=[]
    def investigate(t,http,capital,asof,previous):
        if t=='BAD':raise RuntimeError('provider failure')
        payload={'financial_ledger':{'balance':{'period_end':'2026-09-30'}}}
        a=job.failure(t,asof,'unverified financial test fixture');a['status']='blocked'
        return payload,a,{}
    monkeypatch.setattr(job,'investigate',investigate)
    return sessions,Client,investigate

def test_every_requested_ticker_has_result_and_failure_does_not_stop_batch(local):
    sessions,client,_=local;bid=job.enqueue(['GOOD','BAD','NEXT'])
    a=job.process_batch(bid,limit=1,client_factory=client)
    assert a['counts']['completed']==1 and a['counts']['queued']==2
    b=job.process_batch(bid,client_factory=client)
    assert b['requested_count']==3 and len(b['items'])==3
    assert b['counts']['completed']==2 and b['counts']['failed']==1 and b['status']=='completed_with_errors'
    assert job.process_batch(bid,client_factory=client)['counts']==b['counts']

def test_repeat_inputs_reuse_immutable_snapshot_and_pending_request_is_idempotent(local):
    sessions,client,_=local;bid=job.enqueue(['GOOD'])
    assert job.enqueue(['GOOD'])==bid
    job.process_batch(bid,client_factory=client)
    again=job.process_batch(job.enqueue(['GOOD']),client_factory=client)
    assert again['items'][0]['result']['reused_snapshot'] is True
    with sessions() as db:assert len(list(db.scalars(select(FinancialResearchSnapshotRow))))==1

def test_new_failed_attempt_blocks_old_value_but_preserves_history(local,monkeypatch):
    sessions,client,_=local;job.process_batch(job.enqueue(['GOOD']),client_factory=client)
    with sessions() as db:old=db.get(ResearchUniverseEntryRow,'GOOD').snapshot_id
    def fail(*args):raise RuntimeError('official provider interrupted')
    monkeypatch.setattr(job,'investigate',fail)
    job.process_batch(job.enqueue(['GOOD'],force=True),client_factory=client)
    with sessions() as db:
        entry=db.get(ResearchUniverseEntryRow,'GOOD');a=json.loads(entry.assessment_json)
        assert entry.status=='failed' and a['conditional_range'] is None
        assert entry.snapshot_id==old and db.get(FinancialResearchSnapshotRow,old) is not None

def test_superseded_task_cannot_overwrite_a_newer_deliberate_request(local):
    sessions,client,_=local;old=job.enqueue(['GOOD']);new=job.enqueue(['GOOD'],force=True)
    assert job.process_batch(old,client_factory=client)['counts']['superseded']==1
    job.process_batch(new,client_factory=client)
    with sessions() as db:assert db.get(ResearchUniverseEntryRow,'GOOD').active_batch_id==new

def test_queue_accepts_1000_tickers_without_1000_network_calls(local):
    _,_,_=local;bid=job.enqueue(['T'+str(i).zfill(4) for i in range(1000)])
    assert job.batch_status(bid)['counts']['queued']==1000
    with pytest.raises(ValueError):job.enqueue(['T'+str(i) for i in range(1001)])

def test_unexpired_lease_is_not_stolen_but_expired_lease_is_recovered(local):
    sessions,client,_=local;bid=job.enqueue(['GOOD'])
    with sessions.begin() as db:
        t=db.get(ResearchTaskRow,(bid,'GOOD'));t.status='running';t.lease_until=time.time()+60
    assert job.process_batch(bid,client_factory=client)['counts']['running']==1
    with sessions.begin() as db:db.get(ResearchTaskRow,(bid,'GOOD')).lease_until=time.time()-1
    assert job.process_batch(bid,client_factory=client)['counts']['completed']==1

def test_production_queue_is_rejected(local,monkeypatch):
    monkeypatch.setattr(job,'get_settings',lambda:SimpleNamespace(is_production=lambda:True,database_url='postgresql://production'))
    with pytest.raises(ValueError):job.enqueue(['GOOD'])

def test_http_cache_is_incremental_and_checks_original_hash(tmp_path,monkeypatch):
    monkeypatch.setattr('app.research.official_http.time.sleep',lambda _:None)
    calls=[]
    class Response(io.BytesIO):headers={'ETag':'v1'}
    def transport(req,timeout):calls.append(req);return Response(b'{"real_transport":"unit_simulated"}')
    now=[0.];http=OfficialHTTP(tmp_path,transport=transport,clock=lambda:now[0])
    first,_=http.get('https://source.example/report',json_document=True)
    second,_=http.get('https://source.example/report',json_document=True)
    assert first==second and len(calls)==1 and http.cache_hits==1
    path=next(tmp_path.glob('*.bin'));path.write_bytes(b'corrupt')
    with pytest.raises(ValueError,match='integrity'):http.get('https://source.example/report')

def test_expired_cache_cannot_mask_provider_failure(tmp_path,monkeypatch):
    import urllib.error
    monkeypatch.setattr('app.research.official_http.time.sleep',lambda _:None)
    class Response(io.BytesIO):headers={}
    http=OfficialHTTP(tmp_path,transport=lambda *a,**k:Response(b'{}'),clock=lambda:0.)
    http.get('https://source.example/report',ttl=1)
    def fail(*a,**k):raise urllib.error.URLError('offline')
    http=OfficialHTTP(tmp_path,transport=fail,clock=lambda:2.)
    with pytest.raises(urllib.error.URLError):http.get('https://source.example/report',ttl=1)
