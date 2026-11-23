"""Isolated SQLite + actual JWT/router contract with simulated EODHD HTTP.

Not evidence of live subscription access. Original-normalized MSFT fixture is
periodized for provider contract testing only, never published to the real 43.
"""
import gzip,json,io,hashlib
from copy import deepcopy
from pathlib import Path
from datetime import datetime,timezone,date
from fastapi import FastAPI,Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.config import Settings
from app.db.base import Base
from app.db.models import UserRow,FinancialResearchSnapshotRow,ResearchUniverseEntryRow,ResearchBatchRow
from app.db.session import get_db
from app.security import hash_password
from app.api import routes_auth,routes_research,routes_workspace,deps
from app.jobs import research_universe as job
from app.research import eodhd_pipeline as pipeline
from app.research.universe_valuation import assess


def test_provider_data_reaches_storage_research_calculation_and_scanner(tmp_path,monkeypatch):
    with gzip.open(Path(__file__).with_name('fixtures')/'msft-official-2026-11-23.json.gz','rt') as f:original=json.load(f)
    expected_sbc=original['financial_ledger']['ttm']['metrics']['sbc']['value']
    payload=deepcopy(original);payload['financial_ledger']['ttm']['metrics']['sbc']['value']=None
    payload.pop('provider_eodhd',None);payload.pop('effective_financial_ledger',None)
    class FixedDate(date):
        @classmethod
        def today(cls):return cls(2026,11,23)
    monkeypatch.setattr(job,'date',FixedDate)
    from app.research import universe_valuation
    admission=universe_valuation.current_assessment;fixed_now=datetime(2026,11,23,tzinfo=timezone.utc)
    monkeypatch.setattr(universe_valuation,'current_assessment',lambda a,state,published_at,now=None:admission(a,state,fixed_now,fixed_now))
    profile=job.capital_profile();url='sqlite:///'+str(tmp_path/'contract.sqlite')
    engine=create_engine(url,connect_args={'check_same_thread':False});Base.metadata.create_all(engine);sessions=sessionmaker(bind=engine)
    settings=Settings(database_url=url,eodhd_api_key='synthetic-contract-token',environment='development')
    for module in (job,routes_workspace,routes_research,routes_auth,deps):
        if hasattr(module,'get_settings'):monkeypatch.setattr(module,'get_settings',lambda:settings)
    monkeypatch.setattr('app.config.get_settings',lambda:settings)
    monkeypatch.setattr(job,'SessionLocal',sessions);monkeypatch.setattr(job,'capital_profile',lambda:profile);monkeypatch.setattr(job,'kick_worker',lambda:None)
    monkeypatch.setattr(job,'reconcile_stored',lambda previous,capital,asof:(deepcopy(previous),assess(previous,capital,asof),{}))
    monkeypatch.setattr(pipeline.time,'sleep',lambda _:None)
    financials={section:{'currency_symbol':'USD','yearly':{},'quarterly':{}} for section in pipeline.SECTIONS.values()}
    for group,section in pipeline.SECTIONS.items():
        if group=='balance':continue
        for period in original['financial_ledger']['annual_history']:
            financials[section]['yearly'][period['end']]={names[0]:period['metrics'].get(metric,{}).get('value') for metric,names in pipeline.FIELDS[group].items()}
        for end,fy in [('2024-06-30','2024-06-30'),('2024-09-30','2025-06-30'),('2024-12-31','2025-06-30'),('2025-03-31','2025-06-30'),('2025-06-30','2025-06-30'),('2025-09-30','2026-06-30'),('2025-12-31','2026-06-30'),('2026-03-31','2026-06-30'),('2026-06-30','2026-06-30'),('2026-09-30','2026-06-30')]:
            row={}
            for metric,names in pipeline.FIELDS[group].items():
                annual=financials[section]['yearly'].get(fy,{}).get(names[0])
                values=original['financial_ledger']['ttm']['metrics'].get(metric,{}).get('input_values',{})
                first=values.get('previous',{}).get('value')
                value=annual/4 if annual is not None else None
                if fy=='2026-06-30' and annual is not None and first is not None:
                    value=first if end=='2025-09-30' else (annual-first)/3
                if end=='2026-09-30':value=values.get('current',{}).get('value')
                row[names[0]]=value
            financials[section]['quarterly'][end]=row
    financials['Balance_Sheet']['quarterly']['2026-09-30']={'cashAndEquivalents':original['financial_ledger']['balance']['metrics']['cash']['value']}
    provider={'General':{'Code':'MSFT','CIK':'789019','CurrencyCode':'USD','Exchange':'NASDAQ'},'Financials':financials}
    class ContractClient(pipeline.WorkspaceEodhd):
        def __init__(self,*args,**kwargs):
            def transport(request,timeout):
                if '/user?' in request.full_url:obj={'apiRequestsDate':'2026-11-23','apiRequests':1,'dailyRateLimit':10000}
                elif '/eod/' in request.full_url:obj=[{'date':'2026-11-23','close':original['quote']['price_usd']}]
                else:obj=provider
                return io.BytesIO(json.dumps(obj).encode())
            super().__init__(tmp_path/'provider-cache','synthetic-contract-token',transport=transport,clock=lambda:datetime(2026,11,23,tzinfo=timezone.utc).timestamp())
    monkeypatch.setattr(pipeline,'WorkspaceEodhd',ContractClient)
    raw=job.encode(payload);sid=hashlib.sha256(raw.encode()).hexdigest();a=assess(payload,profile,'2026-11-23')
    with sessions.begin() as db:
        db.add(UserRow(username='contract-user',password_hash=hash_password('test-only-password')))
        db.add(FinancialResearchSnapshotRow(id=sid,ticker='MSFT',payload_json=raw));db.flush()
        db.add(ResearchBatchRow(id='seed',requested_json=job.encode({'tickers':['MSFT'],'kind':'test_seed'}),as_of='2026-11-23',status='completed'));db.flush()
        db.add(ResearchUniverseEntryRow(ticker='MSFT',active_batch_id='seed',snapshot_id=sid,status='completed',assessment_json=job.encode(a),catalog_json=job.encode(job.summary('MSFT',sid,payload,a))))
    app=FastAPI()
    def database():
        with sessions() as db:yield db
    app.dependency_overrides[get_db]=database
    app.include_router(routes_auth.router)
    for router in (routes_workspace.router,routes_research.router):app.include_router(router,dependencies=[Depends(deps.get_current_user)])
    with TestClient(app) as client:
        assert client.get('/workspace/providers/eodhd').status_code==401
        login=client.post('/auth/login',data={'username':'contract-user','password':'test-only-password'});assert login.status_code==200
        headers={'Authorization':'Bearer '+login.json()['access_token']}
        request=client.post('/workspace/research-batches',headers=headers,json={'tickers':['MSFT'],'provider':'eodhd'});assert request.status_code==200
        result=job.process_batch(request.json()['id']);assert result['counts']['completed']==1
        research=client.get('/research/MSFT',headers=headers).json()
        assert research['research']['financial_ledger']['ttm']['metrics']['sbc']['value'] is None # original unchanged
        assert research['research']['effective_financial_ledger']['ttm']['metrics']['sbc']['value']==expected_sbc
        assert research['valuation_assessment']['estimated_valuation']['inputs']['sbc_retained_as_cost']==expected_sbc
        assert research['valuation_assessment']['valuation_level']=='estimated'
        assert 'ttm.sbc' in research['research']['provider_eodhd']['coverage']['effective_supplements']
        scanner=client.get('/workspace/catalog?valuation_level=estimated&methodology=fcff&market=NASDAQ',headers=headers).json()
        assert scanner['total']==1 and scanner['companies'][0]['assessment']['provider_eodhd']['status']=='received'
        assert scanner['companies'][0]['actionable'] is False
        with sessions() as db:assert db.get(FinancialResearchSnapshotRow,sid).payload_json==raw
    engine.dispose()
