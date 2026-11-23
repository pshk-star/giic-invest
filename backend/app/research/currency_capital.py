"""Currency selection and dated native risk-free curves. FX is not a discount rate."""
from copy import deepcopy
from datetime import date
import csv,io,math
from .valuation_math import finite


def native_fx(payload,as_of):
    ccy=payload['financial_ledger']['currency']
    if ccy=='USD':return 1.
    item=payload.get('fx_observation') or {}
    if item.get('base_currency')!=ccy or item.get('quote_currency')!='USD':return None
    hashes={r.get('sha256') for r in payload.get('source_receipts',[])}
    if not item.get('source_url') or item.get('source_sha256') not in hashes:return None
    try:
        if not 0<=(date.fromisoformat(as_of)-date.fromisoformat(item['date'])).days<=7:return None
        return finite(item['value'],'native-to-USD FX',.0000001)
    except (ValueError,KeyError,TypeError):return None


def market_equity_native(price_usd,ordinary_shares,ordinary_per_unit,fx_to_usd):
    for label,x in [('USD price',price_usd),('ordinary shares',ordinary_shares),('ADR ratio',ordinary_per_unit),('FX',fx_to_usd)]:
        finite(x,label,.0000001)
    return price_usd*ordinary_shares/ordinary_per_unit/fx_to_usd


def select_currency(profile,currency):
    if profile.get('currency')==currency:return profile
    selected=(profile.get('currency_profiles') or {}).get(currency)
    if not selected:return {'currency':currency,'industries':{},'sources':{},'unavailable':True,
        'reason':'No dated native risk-free/capital profile for '+currency}
    if selected.get('currency')!=currency:raise ValueError('Capital profile currency mismatch')
    return selected


def ecb_profile(usd,content,receipt,as_of):
    rows=[]
    for row in csv.DictReader(io.StringIO(content.decode('utf-8-sig'))):
        if row.get('CURRENCY')!='EUR' or row.get('UNIT')!='PCPA':raise ValueError('ECB rate currency/unit mismatch')
        if row.get('DATA_TYPE_FM')!='SR_10Y' or row.get('FREQ')!='B':raise ValueError('Expected 10-year business-day spot rate')
        day=row.get('TIME_PERIOD');number=float(row['OBS_VALUE'])
        if not math.isfinite(number):raise ValueError('Nonfinite ECB curve')
        if day and day<=as_of:rows.append((day,number))
    if not rows:raise ValueError('No nonfuture ECB observations')
    day,continuous=max(rows)
    if not 0<=(date.fromisoformat(as_of)-date.fromisoformat(day)).days<=7:raise ValueError('Stale ECB curve')
    p=deepcopy(usd);p['currency']='EUR';p.pop('currency_profiles',None)
    p['risk_free']={'value':math.expm1(continuous/100),'date':day,'kind':'ECB_AAA_10Y_spot_effective_annual',
        'continuous_percent_observed':continuous,'source':'eur_rates','method':'ECB continuous nominal spot converted with exp(rate/100)-1; AAA area proxy, not issuer credit'}
    p['sources']['eur_rates']=receipt;p['terminal_growth_policy']=[.015,.02,.025]
    p['limitations']=['Native nominal EUR curve; global ERP and US industry beta/intensity retained as explicitly identified cross-market proxies, not ASML estimates.',
        'Terminal growth 1.5/2/2.5% is analytical sensitivity, not an inflation forecast. No FX conversion of USD Rf.']
    return p
