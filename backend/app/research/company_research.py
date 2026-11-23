"""Automatic SEC identity→originals→normalized ledger. No per-ticker profiles.
Existing richer issuer-ledger snapshots are retained when SEC is less current.
"""
from datetime import date,datetime,timezone
from zoneinfo import ZoneInfo
import json,re,math
from urllib.parse import quote as urlquote
from .statement_sources import sec_observations,observation
from .filing_sources import filing_observations
from .financial_ledger import build_financial_ledger
from .listing_identity import listing_identity
from .method_registry import select_method
from .universe_valuation import assess
from .capital_structure import build_structure


def reporting_currency(facts,cutoff,return_evidence=False):
    # Prefer a specific consolidated revenue concept with exactly one monetary
    # unit at the latest core reporting date. Convenience USD translations of
    # generic Assets/Revenue cannot override that primary-currency evidence.
    names=['RevenueFromContractsWithCustomers','RevenueFromContractWithCustomerExcludingAssessedTax',
        'RevenueFromContractWithCustomerIncludingAssessedTax','Revenues','Revenue','NetIncomeLoss','ProfitLoss','Assets']
    candidates={}
    for tax,concepts in facts.get('facts',{}).items():
        if tax not in ('us-gaap','ifrs-full'):continue
        for name in names:
            for unit,rows in concepts.get(name,{}).get('units',{}).items():
                if not re.fullmatch('[A-Z]{3}',unit):continue
                for row in rows:
                    if row.get('filed','9999')<=cutoff and row.get('end','9999')<=cutoff:
                        candidates.setdefault(row['end'],{}).setdefault(tax+':'+name,set()).add(unit)
    if not candidates:raise ValueError('No dated reporting currency in original XBRL')
    latest=max(candidates)
    for name in names:
        for tax in ('us-gaap','ifrs-full'):
            units=candidates[latest].get(tax+':'+name,set())
            if len(units)==1:
                result={'currency':next(iter(units)),'concept':tax+':'+name,'period_end':latest,
                    'policy':'Unique monetary unit of a specific core concept at latest core closing; generic dual-currency translations are not selected arbitrarily'}
                return result if return_evidence else result['currency']
    raise ValueError('Multiple reporting currencies at the same closing date; no arbitrary selection')


def resolve(ticker,http):
    raw,_=http.get('https://www.sec.gov/files/company_tickers_exchange.json',ttl=7*86400,json_document=True)
    doc=json.loads(raw);rows=[dict(zip(doc['fields'],r)) for r in doc['data']]
    matches=[r for r in rows if r['ticker'].upper().replace('.','-')==ticker.replace('.','-')]
    if len(matches)!=1:raise ValueError('Ticker no identificado inequívocamente en el directorio oficial SEC')
    return matches[0]


def market_quote(symbol,http,as_of):
    url='https://query1.finance.yahoo.com/v8/finance/chart/'+urlquote(symbol.replace('.','-'),safe='')+'?range=1mo&interval=1d'
    raw,source=http.get(url,ttl=3600,json_document=True);data=json.loads(raw)['chart']['result']
    if not data:raise ValueError('Price provider returned no result')
    meta=data[0]['meta']
    if str(meta.get('symbol','')).upper().replace('.','-')!=symbol.upper().replace('.','-'):raise ValueError('Quote symbol mismatch')
    if meta.get('instrumentType')!='EQUITY' or meta.get('currency')!='USD':raise ValueError('Listed equity USD quote not established')
    ts=meta.get('regularMarketTime');price=meta.get('regularMarketPrice')
    if ts is None or isinstance(price,bool) or not isinstance(price,(float,int)) or not math.isfinite(price) or price<=0:raise ValueError('Price/date unavailable')
    day=datetime.fromtimestamp(ts,timezone.utc).astimezone(ZoneInfo(meta.get('exchangeTimezoneName','UTC'))).date()
    if not 0<=(date.fromisoformat(as_of)-day).days<=7:raise ValueError('Future/stale quote')
    return {'price_usd':price,'as_of':day.isoformat(),'timestamp':ts,'currency':'USD',
        'source':url,'sha256':source['sha256'],'live_verified':False,'kind':'dated_market_quote_not_official_financial_statement'}


def investigate(ticker,http,capital,as_of,previous=None):
    docs={}
    def get(url,**kwargs):
        raw,receipt=http.get(url,**kwargs);docs[receipt['sha256']]={'url':url,'content':raw,'captured_at':receipt['captured_at'],
            'media_type':'application/json' if kwargs.get('json_document') else 'text/html'};return raw,receipt
    # Directory is shared cached identity, not a finite curated universe.
    identity_row=resolve(ticker,http);cik=int(identity_row['cik'])
    subraw,_=get(f'https://data.sec.gov/submissions/CIK{cik:010d}.json',ttl=6*3600,json_document=True)
    sub=json.loads(subraw)
    if int(sub['cik'])!=cik:raise ValueError('SEC identifier mismatch')
    issuer={'name':sub.get('name',identity_row['name']),'cik':cik,'sic':sub.get('sic'),
        'industry':sub.get('sicDescription'),'source':f'https://data.sec.gov/submissions/CIK{cik:010d}.json'}
    facts_raw,fact_source=get(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json',ttl=86400,json_document=True)
    facts=json.loads(facts_raw)
    if int(facts['cik'])!=cik:raise ValueError('Companyfacts identity mismatch')
    currency_evidence=reporting_currency(facts,as_of,True);ccy=currency_evidence['currency'];observations=sec_observations(facts,ccy,date.fromisoformat(as_of))
    for o in observations:o['source']['sha256']=fact_source['sha256']
    recent=sub['filings']['recent'];eligible=[i for i,f in enumerate(recent['form']) if f in ('10-Q','10-K','20-F','40-F') and recent['filingDate'][i]<=as_of]
    if not eligible:raise ValueError('No dated official periodic filing')
    chosen=[eligible[0]];annual=next((i for i in eligible if recent['form'][i] in ('10-K','20-F','40-F')),None)
    if annual is not None and annual not in chosen:chosen.append(annual)
    listing=None
    for index in chosen:
        accession=recent['accessionNumber'][index];primary=recent['primaryDocument'][index]
        if not re.fullmatch(r'[\w.\-]+',primary):raise ValueError('Unsupported SEC document path')
        url=f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace("-","")}/{primary}'
        raw,_=get(url,ttl=365*86400)
        observations.extend(filing_observations(raw,cik=cik,ccy=ccy,url=url,accession=accession,
            filed=recent['filingDate'][index],form=recent['form'][index],cutoff=date.fromisoformat(as_of)))
        candidate=listing_identity(raw,url,sub.get('tickers',[]))
        if listing is None or (not listing['verified'] and candidate['verified']):listing=candidate
    listing=listing or {'ordinary_per_listed_unit':None,'verified':False,'reason':'Sin evidencia de unidad cotizada'}
    if listing['verified']:
        end=max(o['period_end'] for o in observations)
        observations.append(observation('adr_ratio',listing['ordinary_per_listed_unit'],None,end,'ratio',listing['source'],known_at=as_of))
    quote=None;quote_error=None
    try:
        quote=market_quote(identity_row['ticker'],http,as_of)
        # Store the actual quote bytes too, without making it an official statement.
        meta=http.receipts[-1];body=http.root/( __import__('hashlib').sha256(meta['url'].encode()).hexdigest()+'.bin')
        docs[meta['sha256']]={'url':meta['url'],'content':body.read_bytes(),'captured_at':meta['captured_at'],'media_type':'application/json'}
    except (ValueError,KeyError,TypeError,IndexError,OSError) as exc:quote_error=str(exc)
    ledger=build_financial_ledger(ticker,observations,ccy,as_of=as_of,quote=quote,
        adr_ratio=listing['ordinary_per_listed_unit'],history_years=10)
    origin='automatic SEC XBRL + original filings'
    old_receipts=[]
    if previous and previous['financial_ledger']['balance']['period_end']>=ledger['balance']['period_end']:
        # Never replace a more current coherent IR statement with an older SEC annual.
        prior=previous['financial_ledger']
        if prior['balance']['period_end']>ledger['balance']['period_end'] or len(prior['annual_history'])>len(ledger['annual_history']):
            old_receipts=previous.get('source_receipts',[])
            ledger=prior;origin='existing richer dated ledger retained; SEC discovery refreshed'
            if not listing['verified'] and prior['shares'].get('ratio_evidence',{}).get('value') is not None:
                listing={'ordinary_per_listed_unit':prior['shares']['ratio_evidence']['value'],'verified':True,
                    'source':prior['shares']['ratio_evidence']['sources'][0],'reason':'Documento original del ledger anterior, sin inferir desde moneda'}
    method=select_method(issuer,ledger)
    # The legacy diagnostic cannot become an alternate route to a per-share recommendation.
    if origin.startswith('automatic'):
        ledger['valuation'].update(status='blocked',method=method['method'],enterprise_value=None,equity_value=None,
            fair_value_per_listed_unit_usd=None,projection=[],blocking_reasons=['Usar valoración común por metodología; no fallback al motor legacy'])
    payload={'issuer':issuer,'listing_identity':listing,'quote':quote,'quote_error':quote_error,
        'financial_ledger':ledger,'source_receipts':list({(r['url'],r['sha256']):{k:r.get(k) for k in ('url','sha256','captured_at')} for r in old_receipts+http.receipts}.values()),'environment':'local research only; not governed publication',
        'ingestion_origin':origin,'provider_symbol':identity_row['ticker'],'reporting_currency_evidence':{**currency_evidence,'source_sha256':fact_source['sha256']}}
    payload['research_as_of']=as_of
    payload['capital_structure']=build_structure(payload,list(docs.values()))
    assessment=assess(payload,capital,as_of,listing)
    if quote_error:assessment['risks'].append('Proveedor de precios: '+quote_error)
    for meta in http.receipts:
        if meta['sha256'] not in docs:
            body=http.root/(__import__('hashlib').sha256(meta['url'].encode()).hexdigest()+'.bin')
            docs[meta['sha256']]={'url':meta['url'],'content':body.read_bytes(),'captured_at':meta['captured_at'],'media_type':'application/json'}
    return payload,assessment,docs
