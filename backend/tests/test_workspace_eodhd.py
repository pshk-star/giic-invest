"""Simulated provider transport, explicitly separate from real EODHD connectivity."""
import io,json,hashlib,sqlite3,urllib.error
from datetime import datetime,timezone,date
from copy import deepcopy
import pytest
from app.research.eodhd_pipeline import WorkspaceEodhd,ProviderUnavailable,normalize_document,reconcile,enrich,fx_observation
from app.core.connectors.eodhd import extract_eodhd,eodhd_annual_series_full

KEY='unit-test-placeholder-not-a-credential'
NOW=datetime(2026,11,23,tzinfo=timezone.utc).timestamp()


def document():
    quarters=['2024-12-31','2025-03-31','2025-06-30','2025-09-30','2025-12-31']
    income=lambda revenue:{'totalRevenue':revenue,'operatingIncome':revenue*.2,'netIncome':revenue*.15,'incomeBeforeTax':revenue*.2,'incomeTaxExpense':revenue*.05}
    cf=lambda cfo,capex:{'totalCashFromOperatingActivities':cfo,'capitalExpenditures':-capex,'stockBasedCompensation':capex*.2,'depreciation':capex*.3}
    return {'General':{'Code':'SYNTH','CIK':'1','CurrencyCode':'USD','Name':'Synthetic unit data'},'Financials':{
        'Income_Statement':{'currency_symbol':'USD','yearly':{'2024-12-31':income(300),'2025-12-31':income(400)},'quarterly':{d:income(100) for d in quarters}},
        'Balance_Sheet':{'currency_symbol':'USD','yearly':{},'quarterly':{'2025-12-31':{'cashAndEquivalents':500,'shortTermDebt':10}}},
        'Cash_Flow':{'currency_symbol':'USD','yearly':{'2024-12-31':cf(80,30),'2025-12-31':cf(100,40)},'quarterly':{d:cf(25,10) for d in quarters}}}}


@pytest.fixture
def connection(tmp_path,monkeypatch):
    monkeypatch.delenv('EODHD_API_KEY',raising=False)
    monkeypatch.setattr('app.research.eodhd_pipeline.time.sleep',lambda _:None)
    calls=[]
    def transport(request,timeout):
        calls.append(request.full_url)
        data={'apiRequestsDate':'2026-11-23','apiRequests':1,'dailyRateLimit':10000,'extraLimit':999999,'email':'private@example.invalid'} if '/user?' in request.full_url else document()
        return io.BytesIO(json.dumps(data).encode())
    return WorkspaceEodhd(tmp_path,KEY,transport=transport,clock=lambda:NOW),calls,transport


def test_persistent_cache_and_no_secret_or_user_data_at_rest(connection,tmp_path):
    client,calls,transport=connection
    first,_=client.document('fundamentals/SYNTH.US',cost=10,ttl=3600)
    other=WorkspaceEodhd(tmp_path,KEY,transport=transport,clock=lambda:NOW+1)
    second,receipt=other.document('fundamentals/SYNTH.US',cost=10,ttl=3600)
    assert first==second and len(calls)==2 and other.cache_hits==1 and other.network_requests==0
    assert 'api_token' not in receipt['url']
    for path in tmp_path.iterdir():
        assert KEY.encode() not in path.read_bytes() and b'private@example.invalid' not in path.read_bytes()
    with sqlite3.connect(client.budget) as db:assert db.execute('SELECT spent FROM usage').fetchone()[0]==11


def test_expired_cache_does_not_hide_denied_endpoint_or_leak_auth(connection,tmp_path):
    client,_,_=connection;client.document('fundamentals/SYNTH.US',cost=10,ttl=1);client.clock=lambda:NOW+2
    def denied(request,timeout):raise urllib.error.HTTPError(request.full_url,403,'sensitive '+KEY,{},None)
    client.transport=denied
    with pytest.raises(ProviderUnavailable) as caught:client.document('fundamentals/SYNTH.US',cost=10,ttl=1)
    assert KEY not in str(caught.value) and '403' in str(caught.value)


def test_base_quota_excludes_purchased_extra_limit(connection):
    client,calls,_=connection
    def small(request,timeout):
        calls.append(request.full_url);return io.BytesIO(json.dumps({'apiRequestsDate':'2026-11-23','apiRequests':499,'dailyRateLimit':500,'extraLimit':999999}).encode())
    client.transport=small
    with pytest.raises(ProviderUnavailable,match='base plan'):client.document('fundamentals/SYNTH.US',cost=10,ttl=3600)
    assert len(calls)==1


def test_transient_retry_counts_weighted_calls_and_never_changes_endpoint(connection):
    client,calls,original=connection;attempt=[0]
    def flaky(request,timeout):
        if '/fundamentals/' in request.full_url and attempt[0]==0:
            attempt[0]+=1;calls.append(request.full_url);raise urllib.error.HTTPError(request.full_url,503,'no',{},None)
        return original(request,timeout)
    client.transport=flaky;client.document('fundamentals/SYNTH.US',cost=10,ttl=3600)
    assert len(calls)==3
    with sqlite3.connect(client.budget) as db:assert db.execute('SELECT spent FROM usage').fetchone()[0]==21


def test_denied_plan_endpoint_is_not_retried_for_every_issuer(connection):
    client,calls,original=connection
    def denied(request,timeout):
        if '/fundamentals/' in request.full_url:
            calls.append(request.full_url);raise urllib.error.HTTPError(request.full_url,403,'denied',{},None)
        return original(request,timeout)
    client.transport=denied
    for symbol in ['ONE.US','TWO.US']:
        with pytest.raises(ProviderUnavailable):client.document('fundamentals/'+symbol,cost=10,ttl=3600)
    assert len(calls)==2 # one quota probe, one denied fundamental request


def test_incomplete_debt_and_mixed_cash_do_not_become_complete_values():
    obj=document();bal=obj['Financials']['Balance_Sheet']['yearly'];bal['2025-12-31']={'longTermDebt':100,'cashAndShortTermInvestments':500}
    e=extract_eodhd(obj);assert e['annual']['fields']['total_debt'] is None and e['annual']['fields']['cash'] is None
    assert eodhd_annual_series_full(obj)['by_field'].get('total_debt',{})=={}


def normalized(obj=None):
    return normalize_document(obj or document(),'SYNTH.US',{'url':'https://eodhd.com/api/fundamentals/SYNTH.US','sha256':'a'*64},'2026-11-23')


def test_provider_ttm_requires_contiguous_quarters_and_annual_cash_basis():
    n=normalized();assert n['ttm']['metrics']['revenue']['value']==400
    assert n['ttm']['metrics']['capex']['value']==40
    obj=document();obj['Financials']['Cash_Flow']['quarterly']['2025-09-30']['totalCashFromOperatingActivities']=75 # YTD instead of standalone quarter
    assert 'ocf' not in normalized(obj)['ttm']['metrics']
    obj=document();del obj['Financials']['Income_Statement']['quarterly']['2025-06-30']
    assert 'revenue' not in normalized(obj)['ttm']['metrics']


def test_reconciliation_preserves_official_values_and_period_currency():
    metric={'value':100,'period_start':None,'period_end':'2025-12-31','currency':'USD','quality':'reported'}
    payload={'financial_ledger':{'currency':'USD','balance':{'period_end':'2025-12-31','metrics':{'cash':metric}},'annual_history':[]}}
    original=deepcopy(payload);n,effective=reconcile(payload,normalized())
    assert payload==original and effective['balance']['metrics']['cash']['value']==100
    assert any(r['reconciliation']=='discrepancy_quarantined' for r in n['reconciliation'])
    obj=document();obj['Financials']['Balance_Sheet']['currency_symbol']='TWD'
    with pytest.raises(ProviderUnavailable):normalized(obj)


def test_missing_key_invalidates_previous_effective_supplements_without_network(tmp_path,monkeypatch):
    monkeypatch.delenv('EODHD_API_KEY',raising=False)
    client=WorkspaceEodhd(tmp_path,'');payload={'financial_ledger':{'ticker':'MSFT'},'effective_financial_ledger':{'stale':'must not govern'}}
    result,docs=enrich(payload,client,'2026-11-23')
    assert result['provider_eodhd']['status']=='configuration_missing' and 'effective_financial_ledger' not in result
    assert client.network_requests==0 and docs=={}


def test_fx_direction_and_date_are_not_guessed():
    source={'url':'https://eodhd.com/api/real-time/EURUSD.FOREX','sha256':'a'*64}
    obs={'code':'EURUSD.FOREX','close':1.1,'timestamp':NOW}
    assert fx_observation(obs,'EUR',source,'2026-11-23')['value']==1.1
    for bad in [{**obs,'code':'USDEUR.FOREX'},{**obs,'timestamp':NOW-20*86400},{**obs,'close':0}]:
        with pytest.raises(ProviderUnavailable):fx_observation(bad,'EUR',source,'2026-11-23')


def test_core_unit_mismatches_quarantine_supplements():
    n=normalized();annual_start='2025-01-01';end='2025-12-31'
    metrics={k:{'value':v*1000,'period_start':annual_start,'period_end':end} for k,v in [('revenue',400),('ebit',80),('net_income',60),('ocf',100)]}
    p={'financial_ledger':{'currency':'USD','balance':{'period_end':end,'metrics':{}},'annual_history':[{'metrics':metrics}]}}
    n,effective=reconcile(p,n)
    assert n['status']=='quarantined' and n['coverage']['effective_supplements']==[]
    assert effective==p['financial_ledger']


def test_old_user_counter_resets_at_gmt_without_using_extra_credit(connection):
    client,_,_=connection
    client.transport=lambda request,timeout:io.BytesIO(json.dumps({'apiRequestsDate':'2026-11-22','apiRequests':9999,'dailyRateLimit':10000,'extraLimit':12345}).encode())
    client.check_quota();assert client.remaining==10000


def test_legacy_quote_requires_actual_timestamp_currency_and_close(tmp_path,monkeypatch):
    from app.providers.eodhd import EODHDProvider
    monkeypatch.setenv('GIIC_EODHD_CACHE_DIR',str(tmp_path));provider=EODHDProvider(KEY)
    stamp=datetime.combine(date.today(),datetime.min.time(),tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(provider,'_get',lambda *a,**k:{'close':100,'timestamp':stamp})
    assert provider.get_quotes(['MSFT'])['MSFT'].as_of==date.today()
    assert provider.get_quotes(['FOREIGN.AS'])=={} # no invented USD currency
    monkeypatch.setattr(provider,'_get',lambda *a,**k:{'previousClose':100,'timestamp':NOW})
    assert provider.get_quotes(['MSFT'])=={} # yesterday's close cannot borrow today's timestamp
    monkeypatch.setattr(provider,'_get',lambda *a,**k:{'close':100})
    assert provider.get_quotes(['MSFT'])=={} # no invented current date


def test_explicit_provider_failure_never_falls_back_to_sample(monkeypatch):
    from app.api import deps
    from app.config import Settings
    from fastapi import HTTPException
    monkeypatch.setattr(deps,'_provider_cache',{})
    monkeypatch.setattr(deps,'get_settings',lambda:Settings(data_provider='eodhd',eodhd_api_key=''))
    with pytest.raises(HTTPException) as caught:deps.get_market_provider()
    assert caught.value.status_code==503
