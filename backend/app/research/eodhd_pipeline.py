"""Contracted EODHD → dated evidence → official reconciliation → effective inputs.

The existing eodhd_fundamentals connector supplies the schema/registry/annual
normalizer. Transport here adds persistent cache, weighted base-quota ceilings
and secret-free receipts. No demo key, purchased extra quota or sample fallback.
"""
from copy import deepcopy
from datetime import date,datetime,timedelta,timezone
import hashlib,json,math,os,re,sqlite3,threading,time,urllib.request,urllib.error
from pathlib import Path
from app.core.connectors.eodhd import EodhdFundamentalsConnector,eodhd_annual_series_full,_num

_lock=threading.Lock();_next=0.


class ProviderUnavailable(ValueError):pass


class WorkspaceEodhd(EodhdFundamentalsConnector):
    def __init__(self,root,api_key='',*,transport=None,clock=time.time,ceiling=500):
        super().__init__(api_key=api_key);self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.transport=transport or urllib.request.urlopen;self.clock=clock;self.ceiling=ceiling
        self.network_requests=0;self.cache_hits=0;self.receipts=[];self.documents={};self.remaining=None;self.quota_day=None;self.weighted_reserved=0;self.auth_error=None;self.denied_prefixes=set()
        self.budget=self.root/'usage.sqlite'
        with sqlite3.connect(self.budget) as db:db.execute('CREATE TABLE IF NOT EXISTS usage (day TEXT PRIMARY KEY, spent INTEGER NOT NULL)')
    def _reserve(self,cost):
        day=datetime.fromtimestamp(self.clock(),timezone.utc).date().isoformat()
        with sqlite3.connect(self.budget) as db:
            db.execute('BEGIN IMMEDIATE');db.execute('INSERT OR IGNORE INTO usage VALUES (?,0)',(day,))
            used=db.execute('SELECT spent FROM usage WHERE day=?',(day,)).fetchone()[0]
            if used+cost>self.ceiling:raise ProviderUnavailable('EODHD local weighted-call ceiling reached; no extra quota purchased')
            if self.remaining is not None and self.remaining<cost:raise ProviderUnavailable('EODHD base plan quota exhausted; extraLimit not used')
            db.execute('UPDATE usage SET spent=spent+? WHERE day=?',(cost,day))
        self.weighted_reserved+=cost
        if self.remaining is not None:self.remaining-=cost
    def _request(self,path,cost):
        if not self.available():raise ProviderUnavailable('EODHD_API_KEY not configured')
        prefix=path.split('/')[0]
        if self.auth_error:raise ProviderUnavailable(self.auth_error)
        if prefix in self.denied_prefixes:raise ProviderUnavailable('EODHD endpoint denied earlier in this batch; no redundant requests')
        global _next
        for attempt in range(2):
            self._reserve(cost)
            with _lock:
                delay=max(0,_next-time.monotonic())
                if delay:time.sleep(delay)
                _next=time.monotonic()+1.
            # Key exists only in the request in memory; errors never expose it.
            separator='&' if '?' in path else '?'
            request=urllib.request.Request('https://eodhd.com/api/'+path+separator+'fmt=json&api_token='+self._key,
                headers={'User-Agent':'GIIC contracted-data research','Accept':'application/json'})
            self.network_requests+=1
            try:
                with self.transport(request,timeout=30) as response:
                    data=response.read(32*1024*1024+1)
                    if len(data)>32*1024*1024:raise ProviderUnavailable('EODHD response exceeds size ceiling')
                if self._key and self._key.encode() in data:raise ProviderUnavailable('EODHD response echoed credentials; refused persistence')
                return data,json.loads(data)
            except urllib.error.HTTPError as error:
                if error.code==401:self.auth_error='EODHD HTTP 401; authentication failed, batch requests stopped'
                if error.code==403:self.denied_prefixes.add(prefix)
                if error.code in (429,500,502,503,504) and attempt==0:
                    time.sleep(1);continue
                raise ProviderUnavailable('EODHD HTTP '+str(error.code)+'; response/URL redacted') from None
            except ProviderUnavailable:raise
            except (urllib.error.URLError,TimeoutError):
                if attempt==0:time.sleep(1);continue
                raise ProviderUnavailable('EODHD transport failed; sensitive details withheld') from None
            except Exception:
                raise ProviderUnavailable('EODHD JSON/transport failure; sensitive details withheld') from None
    def check_quota(self):
        today=datetime.fromtimestamp(self.clock(),timezone.utc).date().isoformat()
        if self.remaining is not None and self.quota_day==today:return
        self.remaining=None
        # User API may contain personal fields. Raw bytes are NEVER persisted/logged.
        _,account=self._request('user',1)
        try:
            limit=int(account['dailyRateLimit']);used=int(account['apiRequests'])
            current=datetime.fromtimestamp(self.clock(),timezone.utc).date().isoformat()
            counter_day=date.fromisoformat(str(account['apiRequestsDate'])[:10]).isoformat()
            if counter_day>current:raise ValueError('Future quota counter')
            if counter_day<current:used=0 # documented GMT reset: old counter belongs to yesterday
            if limit<0 or used<0:raise ValueError('Invalid quota')
            self.remaining=max(0,limit-used);self.quota_day=current # deliberately excludes purchased extraLimit
        except (ValueError,KeyError,TypeError):raise ProviderUnavailable('EODHD dated base-quota counters unavailable') from None
    def document(self,path,*,cost,ttl):
        if not self.available():raise ProviderUnavailable('EODHD_API_KEY not configured')
        if not re.fullmatch(r'(fundamentals|eod|real-time)/[A-Za-z0-9.^\-]+(?:\?(?:from|to)=\d{4}-\d{2}-\d{2}(?:&(?:from|to)=\d{4}-\d{2}-\d{2})*)?',path):raise ValueError('Unsupported EODHD endpoint')
        if cost!=(10 if path.startswith('fundamentals/') else 1):raise ValueError('Incorrect EODHD weighted call cost')
        key=hashlib.sha256(path.encode()).hexdigest();meta=self.root/(key+'.json');body=self.root/(key+'.bin')
        old=json.loads(meta.read_text()) if meta.exists() and body.exists() else None
        if old and 0<=self.clock()-old['checked_at']<ttl:
            raw=body.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=old['sha256']:raise ProviderUnavailable('EODHD cache integrity failure')
            self.cache_hits+=1;receipt={**old,'transport':'fresh persistent EODHD cache'};obj=json.loads(raw)
        else:
            self.check_quota();raw,obj=self._request(path,cost)
            if isinstance(obj,dict) and ('Error' in obj or 'error' in obj):raise ProviderUnavailable('EODHD rejected endpoint or plan entitlement')
            receipt={'url':'https://eodhd.com/api/'+path,'sha256':hashlib.sha256(raw).hexdigest(),
                'captured_at':datetime.fromtimestamp(self.clock(),timezone.utc).isoformat(),'checked_at':self.clock(),'transport':'live EODHD HTTPS','weighted_cost':cost}
            tmp=self.root/(key+'.'+str(threading.get_ident())+'.tmp');tmp.write_bytes(raw);os.replace(tmp,body)
            tmp.write_text(json.dumps(receipt));os.replace(tmp,meta)
        self.receipts.append(receipt);self.documents[receipt['sha256']]={'url':receipt['url'],'content':raw,'captured_at':receipt['captured_at'],'media_type':'application/json'}
        return obj,receipt
    def _get(self,symbol):
        # Reusable existing connector API; no auth-bearing URL can escape it.
        obj,_=self.document('fundamentals/'+symbol,cost=10,ttl=12*3600);return obj


FIELDS={
 'income':{'revenue':['totalRevenue'],'ebit':['operatingIncome'],'net_income':['netIncome'],'pretax':['incomeBeforeTax'],'tax':['incomeTaxExpense'],
           'shares_basic':['weightedAverageShsOut'],'shares_diluted':['weightedAverageShsOutDil']},
 'balance':{'assets':['totalAssets'],'liabilities':['totalLiab'],'equity_parent':['totalStockholderEquity'],'cash':['cashAndEquivalents','cash'],
            'investments_current':['shortTermInvestments'],'debt_total':['shortLongTermDebtTotal'],'debt_noncurrent':['longTermDebt'],
            'debt_current':['shortTermDebt'],'shares_outstanding':['commonStockSharesOutstanding'],'nci':['minorityInterest'],
            'current_assets':['totalCurrentAssets'],'current_liabilities':['totalCurrentLiabilities']},
 'cashflow':{'ocf':['totalCashFromOperatingActivities'],'capex':['capitalExpenditures'],'dna':['depreciation','depreciationAndAmortization'],
             'sbc':['stockBasedCompensation'],'cf_wc':['changeInWorkingCapital']}}
SECTIONS={'income':'Income_Statement','balance':'Balance_Sheet','cashflow':'Cash_Flow'}


def normalize_document(obj,symbol,source,as_of):
    fin=obj.get('Financials') or {};currencies={fin.get(section,{}).get('currency_symbol') for section in SECTIONS.values()}
    currencies.discard(None)
    if len(currencies)!=1:raise ProviderUnavailable('EODHD statement currencies absent or inconsistent; trading currency is not a fallback')
    ccy=next(iter(currencies));records=[]
    if not re.fullmatch('[A-Z]{3}',ccy):raise ProviderUnavailable('Invalid EODHD reporting currency')
    for cadence in ('yearly','quarterly'):
        for group,section in SECTIONS.items():
            rows=fin.get(section,{}).get(cadence) or {};ends=sorted(rows)
            for index,k in enumerate(ends):
                raw=rows[k]
                if not isinstance(raw,dict):continue
                end=raw.get('date') or k;filed=raw.get('filing_date')
                try:closing=date.fromisoformat(end)
                except (ValueError,TypeError):continue
                if end>as_of or filed and filed>as_of:continue
                row_ccy=raw.get('currency_symbol') or raw.get('currencySymbol') or fin.get(section,{}).get('currency_symbol')
                if row_ccy!=ccy:continue
                start=None
                if group!='balance' and index:
                    prior=(rows[ends[index-1]].get('date') or ends[index-1])
                    days=(closing-date.fromisoformat(prior)).days
                    if (330<=days<=400 if cadence=='yearly' else 60<=days<=120):start=(date.fromisoformat(prior)+timedelta(days=1)).isoformat()
                for metric,names in FIELDS[group].items():
                    number=_num(raw,names)
                    if number is None:continue
                    if metric=='capex':number=abs(number)
                    records.append({'metric':metric,'value':number,'period_start':start,'period_end':end,'filed':filed,
                        'currency':None if metric.startswith('shares') else ccy,'unit':'shares' if metric.startswith('shares') else ccy,
                        'cadence':cadence,'group':group,'source':{**source,'provider':'eodhd_fundamentals','symbol':symbol},
                        'quality':'aggregator_unreconciled','definition':names[0]})
    # Reuse previous full-history normalizer, retain its output as supplemental
    # evidence; consumers use strict records above, not this legacy merge.
    return {'schema_version':'eodhd-workspace-v1','symbol':symbol,'currency':ccy,'records':records,'ttm':quarter_ttm(records,ccy),
        'annual_series':eodhd_annual_series_full(obj),'general':{k:obj.get('General',{}).get(k) for k in ('Code','Name','Exchange','CurrencyCode','Sector','Industry','ISIN','CIK')},
        'source':source,'status':'received','as_of':as_of}


def quarter_ttm(records,ccy):
    result={};reasons={}
    for metric in FIELDS['income']|FIELDS['cashflow']:
        if metric.startswith('shares'):continue
        quarters=sorted([r for r in records if r['metric']==metric and r['cadence']=='quarterly' and r['period_start'] and r['currency']==ccy],key=lambda r:r['period_end'])
        if len(quarters)<4:reasons[metric]='four dated standalone quarters missing';continue
        q=quarters[-4:]
        contiguous=all((date.fromisoformat(z['period_start'])-date.fromisoformat(a['period_end'])).days==1 for a,z in zip(q,q[1:]))
        span=(date.fromisoformat(q[-1]['period_end'])-date.fromisoformat(q[0]['period_start'])).days+1
        # Provider's quarterly label alone is not enough to establish cash-flow
        # duration. Reconcile a complete fiscal year before summing quarters.
        certified=False
        for annual in [r for r in records if r['metric']==metric and r['cadence']=='yearly' and r['period_start']
                       and 0<=(date.fromisoformat(q[-1]['period_end'])-date.fromisoformat(r['period_end'])).days<=400]:
            matching=[r for r in quarters if annual['period_start']<=r['period_start'] and r['period_end']<=annual['period_end']]
            if len(matching)==4 and abs(sum(r['value'] for r in matching)-annual['value'])<=max(1,abs(annual['value'])*.005):certified=True
        if not contiguous or not 330<=span<=400 or not certified:reasons[metric]='quarter gaps or annual/quarter basis not reconciled';continue
        result[metric]={'value':sum(r['value'] for r in q),'currency':ccy,'unit':ccy,'period_start':q[0]['period_start'],'period_end':q[-1]['period_end'],
            'quality':'estimated','definition':'Four contiguous EODHD quarters; annual/quarter basis checked','sources':[r['source'] for r in q]}
    return {'metrics':result,'unavailable':reasons}


def fx_observation(obj,currency,source,as_of):
    pair=currency+'USD.FOREX';price=_num(obj,['close'])
    if obj.get('code','').upper()!=pair or price is None or price<=0:raise ProviderUnavailable('EODHD FX pair/direction/value not established')
    try:day=datetime.fromtimestamp(float(obj['timestamp']),timezone.utc).date()
    except (ValueError,KeyError,TypeError,OverflowError):raise ProviderUnavailable('EODHD FX timestamp unavailable') from None
    if not 0<=(date.fromisoformat(as_of)-day).days<=7:raise ProviderUnavailable('EODHD FX future/stale')
    return {'base_currency':currency,'quote_currency':'USD','value':price,'date':day.isoformat(),
        'source_url':source['url'],'source_sha256':source['sha256'],'method':'Direct native/USD EODHD close; no inferred inverse'}


def reconcile(payload,normalized):
    ledger=payload['financial_ledger'];ccy=ledger['currency'];results=[];supplements=[]
    anchors=[]
    for key,metric in ledger['balance']['metrics'].items():anchors.append(('balance',key,metric))
    for period in ledger['annual_history']:
        for key,metric in period['metrics'].items():anchors.append(('income_or_cashflow',key,metric))
    for record in normalized['records']:
        anchor=next((m for group,key,m in anchors if key==record['metric'] and m.get('period_end')==record['period_end']
            and m.get('period_start')==record['period_start'] and (group=='balance')==(record['group']=='balance') and m.get('value') is not None),None)
        state='unconfirmed';difference=None
        if record['currency'] not in (ccy,None):state='incompatible_currency'
        elif record['metric'].startswith('shares'):state='share_basis_requires_reconciliation'
        elif anchor is not None:
            difference=record['value']-anchor['value'];tolerance=max(1,abs(anchor['value'])*.005)
            state='matched_official' if abs(difference)<=tolerance else 'discrepancy_quarantined'
        elif record['group']=='balance' and record['period_end']==ledger['balance']['period_end']:
            state='supplemental_unconfirmed';supplements.append(record)
        results.append({**record,'reconciliation':state,'official_value':anchor.get('value') if anchor else None,'difference':difference})
    normalized['reconciliation']=results
    core={'revenue','ebit','net_income','ocf','cash','assets'}
    incompatible={r['metric'] for r in results if r['metric'] in core and r['reconciliation']=='discrepancy_quarantined'
        and r['official_value'] not in (None,0) and abs(r['difference'])/abs(r['official_value'])>.5}
    if len(incompatible)>=3:
        normalized['status']='quarantined';normalized['integrity_reason']='Multiple material core mismatches; units/basis require reconciliation'
        supplements=[]
    normalized['coverage']={'received_fields':len(results),'matched_official':sum(r['reconciliation']=='matched_official' for r in results),
        'discrepancies':sum(r['reconciliation']=='discrepancy_quarantined' for r in results),'supplemental':len(supplements)}
    matched_core={r['metric'] for r in results if r['metric'] in core and r['reconciliation']=='matched_official'}
    bad_metrics={r['metric'] for r in results if r['reconciliation'] in ('discrepancy_quarantined','incompatible_currency')}
    if len(matched_core)<3:supplements=[]
    normalized['coverage']['unit_anchor_metrics']=sorted(matched_core)
    effective=deepcopy(ledger);used=[]
    for r in supplements:
        key=r['metric']
        if key in bad_metrics:continue
        old=effective['balance']['metrics'].get(key)
        if old and old.get('value') is not None:continue
        if key in ('shares_outstanding','nci','debt_total','debt_current','debt_noncurrent'):continue # composition/ADR/claims are not certified by presence
        effective['balance']['metrics'][key]={'value':r['value'],'currency':r['currency'],'unit':r['unit'],
            'period_end':r['period_end'],'period_start':None,'quality':'estimated','definition':'EODHD supplemental; official anchor unchanged',
            'sources':[r['source']],'notes':['Aggregator, not official reconciliation']};used.append(key)
    normalized['coverage']['effective_supplements']=used
    # Flow inputs may supplement a missing official field only on the exact same
    # fiscal TTM interval. Existing observed or derived official values always win.
    target=effective.get('ttm') or {}
    for key,candidate in (normalized.get('ttm',{}).get('metrics',{}) if normalized['status']!='quarantined' else {}).items():
        if len(matched_core)<3 or key in bad_metrics:continue
        if candidate['period_start']!=target.get('start') or candidate['period_end']!=target.get('end') or ccy!=normalized['currency']:continue
        if (target['metrics'].get(key) or {}).get('value') is None:
            target['metrics'][key]=candidate;used.append('ttm.'+key)
    if target:
        from .financial_ledger import derive
        m=target['metrics'];missing=lambda key:(m.get(key) or {}).get('value') is None
        if missing('tax_rate'):
            m['tax_rate']=derive('tax_rate','Provider supplement: reported tax / pretax',{k:m.get(k,{'value':None}) for k in ('tax','pretax')},
                lambda tax,pretax:tax/pretax if pretax>0 else None,'ratio',start=target['start'],end=target['end'],estimated=True)
        if missing('nopat'):
            m['nopat']=derive('nopat','EBIT × (1 − reported tax proxy)',{'ebit':m.get('ebit',{'value':None}),'tax':m.get('tax_rate',{'value':None})},
                lambda ebit,tax:ebit*(1-tax) if 0<=tax<=.5 else None,ccy,start=target['start'],end=target['end'],estimated=True)
        if missing('fcff'):
            m['fcff']=derive('fcff','NOPAT + D&A − cash CAPEX − ΔNWC proxy',{k:m.get(k,{'value':None}) for k in ('nopat','dna','capex','delta_nwc')},
                lambda nopat,dna,capex,delta_nwc:nopat+dna-capex-delta_nwc,ccy,start=target['start'],end=target['end'],estimated=True)
    return normalized,effective


def enrich(payload,client,as_of):
    result=deepcopy(payload);ticker=payload['financial_ledger']['ticker']
    result.pop('effective_financial_ledger',None)
    first_receipt=len(client.receipts)
    if not client.available():
        result['provider_eodhd']={'status':'configuration_missing','as_of':as_of,'coverage':{'received_fields':0,'matched_official':0,'effective_supplements':[]},
            'blocking_reason':'Configure EODHD_API_KEY securely on the backend; no live EODHD data acquired'}
        return result,{}
    symbol=ticker.replace('.','-')+'.US' # current SEC-listed universe, no ADR ratio inferred from symbol
    try:
        obj,source=client.document('fundamentals/'+symbol,cost=10,ttl=12*3600)
        general=obj.get('General') or {};cik=general.get('CIK');expected=payload.get('issuer',{}).get('cik')
        if general.get('Code','').upper().replace('.','-')!=ticker.upper().replace('.','-') or not cik or str(cik).lstrip('0')!=str(expected).lstrip('0'):raise ProviderUnavailable('EODHD issuer identity not reconciled to official CIK')
        normalized=normalize_document(obj,symbol,source,as_of);normalized,effective=reconcile(payload,normalized)
        result['provider_eodhd']=normalized;result['effective_financial_ledger']=effective
        # Actual, unadjusted EOD close: no adjusted-history/spot price conflation.
        try:
            prices,price_source=client.document('eod/'+symbol+'?from='+(date.fromisoformat(as_of)-timedelta(days=35)).isoformat()+'&to='+as_of,cost=1,ttl=3600)
            if general.get('CurrencyCode')!='USD':raise ProviderUnavailable('EODHD listing currency not USD; no invented FX')
            usable=[r for r in prices if r.get('date') and 0<=(date.fromisoformat(as_of)-date.fromisoformat(r['date'])).days<=7 and _num(r,['close']) is not None and _num(r,['close'])>0]
            if not usable:raise ProviderUnavailable('No recent unadjusted EODHD close')
            latest=max(usable,key=lambda r:r['date']);result['quote']={'price_usd':_num(latest,['close']),'as_of':latest['date'],'currency':'USD',
                'source':price_source['url'],'sha256':price_source['sha256'],'live_verified':False,'kind':'EODHD_unadjusted_end_of_day_close'}
            normalized['price_history']=prices;normalized['price_status']='received'
        except ProviderUnavailable as exc:normalized['price_status']='unavailable';normalized['price_error']=str(exc)
        currency=payload['financial_ledger']['currency']
        if currency!='USD':
            result.pop('fx_observation',None)
            try:
                fx,fx_source=client.document('real-time/'+currency+'USD.FOREX',cost=1,ttl=3600)
                result['fx_observation']=fx_observation(fx,currency,fx_source,as_of);normalized['fx_status']='received'
            except ProviderUnavailable as exc:normalized['fx_status']='unavailable';normalized['fx_error']=str(exc)
        result['source_receipts']=list({(r['url'],r['sha256']):r for r in payload.get('source_receipts',[])+client.receipts[first_receipt:]}.values())
        return result,{r['sha256']:client.documents[r['sha256']] for r in client.receipts[first_receipt:]}
    except ProviderUnavailable as exc:
        result.pop('effective_financial_ledger',None)
        result['provider_eodhd']={'status':'unavailable','as_of':as_of,'blocking_reason':str(exc),'coverage':{'received_fields':0,'matched_official':0,'effective_supplements':[]}}
        return result,{}
