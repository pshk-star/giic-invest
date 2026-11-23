"""Common source-driven assessment. Historical diagnostics are not forecasts or certification.
Native currency throughout; source gaps never become zero or an NVDA assumption.
"""
from copy import deepcopy
from datetime import date
from datetime import datetime,timezone
from statistics import median
import hashlib,json,re
from .method_registry import select_method,industry_for_sic
from .currency_capital import select_currency,native_fx,market_equity_native
from .capital_structure import bridge_analysis, diluted_shares
from .valuation_math import capital_cost,discount_fcff,forward_reinvestment,residual_income,equity_bridge

VERSION='universe-financial-v3-provider-levels'

def compact(assessment):
    keys=['schema_version','engine_version','as_of','ticker','status','currency','methodology','identity','price','quote_usable','quality','capital_dates',
        'conditional_range','diagnostic_range','per_share_range','margin_of_safety_conditional','blocking_reasons','risks','actionable','methodology_validated','fair_value_validated','provider_eodhd','valuation_level','estimated_valuation','evidence_quality','market','sector','native_fx_date']
    out={k:assessment.get(k) for k in keys}
    if assessment.get('capital_reference'):
        cp=assessment['capital_reference'];out['capital_dates']={k:cp[k]['date'] for k in ['risk_free','erp','asset_beta']}
    if out.get('estimated_valuation'):
        e=out['estimated_valuation'];out['estimated_valuation']={k:e.get(k) for k in ('level','admissible','fair_value_estimated','range','margin_of_safety_conditional','upside_conditional','evidence_quality','blocking_reasons','valuation_as_of','financial_closing')}
    return out

def current_assessment(assessment,state,published_at,now=None):
    a=deepcopy(assessment);now=now or datetime.now(timezone.utc)
    if published_at.tzinfo is None:published_at=published_at.replace(tzinfo=timezone.utc)
    reason=None
    if state in ('queued','running'):reason='Actualización pendiente; cifras anteriores solo como historial';a['status']='updating'
    elif not 0<=(now-published_at).total_seconds()<=96*3600:reason='Publicación futura o de más de 96 horas';a['status']='stale'
    q=a.get('quality') or {};day=now.date().isoformat()
    if q.get('balance_date'):
        q['balance_age_days']=age(day,q['balance_date'])
        if not 0<=q['balance_age_days']<=185:reason='Balance no vigente';a['status']='stale'
    cp=a.get('capital_reference') or {};dates=a.get('capital_dates') or {k:v.get('date') for k,v in cp.items() if isinstance(v,dict)}
    if dates.get('risk_free') and not 0<=age(day,dates['risk_free'])<=7:reason='Referencia libre de riesgo no vigente';a['status']='stale'
    if dates.get('erp') and not 0<=age(day,dates['erp'])<=45:reason='Prima de riesgo no vigente';a['status']='stale'
    if a.get('currency')!='USD' and a.get('native_fx_date') and not 0<=age(day,a['native_fx_date'])<=7:reason='FX nativo/USD no vigente';a['status']='stale'
    if reason:
        for key in ['conditional_range','per_share_range','margin_of_safety_conditional']:a[key]=None
        if a.get('bridge'):
            a['bridge']['equity_range']=None;a['bridge']['per_listed_unit_usd']=None
        a['blocking_reasons']=[reason]+a.get('blocking_reasons',[])
        if a.get('estimated_valuation'):
            a['estimated_valuation'].update(admissible=False,level='diagnostic',fair_value_estimated=None,range=None,margin_of_safety_conditional=None,upside_conditional=None)
            a['estimated_valuation']['blocking_reasons']=[{'code':'publication_or_inputs_stale','reason':reason,'remedy':'Actualizar publicación, estados y referencias antes de comparar con mercado'}]+a['estimated_valuation'].get('blocking_reasons',[])
            a['valuation_level']='diagnostic'
    quote=a.get('price') or {};pa=age(day,quote.get('as_of'))
    a['quote_usable']=bool(quote.get('price_usd') is not None and quote['price_usd']>0 and pa is not None and 0<=pa<=7)
    if not a['quote_usable']:
        a['margin_of_safety_conditional']=None
        if a.get('estimated_valuation'):a['estimated_valuation'].update(margin_of_safety_conditional=None,upside_conditional=None)
    q['price_age_days']=pa;a['quality']=q
    return a

def value(metrics,key):return (metrics.get(key) or {}).get('value')
def age(as_of,day):return (date.fromisoformat(as_of)-date.fromisoformat(day)).days if day else None
def percentile(values,p):
    v=sorted(values);n=(len(v)-1)*p;lo=int(n);hi=min(lo+1,len(v)-1)
    return v[lo]+(v[hi]-v[lo])*(n-lo)


def assess(payload,capital,as_of,identity=None):
    provider=payload.get('provider_eodhd') or {}
    l=payload.get('effective_financial_ledger') if provider.get('status')=='received' else None
    l=l or payload['financial_ledger'];capital=select_currency(capital or {},l['currency']);issuer=payload.get('issuer',{});method=select_method(issuer,l)
    b=l['balance']['metrics'];m=(l.get('ttm') or {}).get('metrics',{});history=l['annual_history']
    identity=identity or payload.get('listing_identity') or {'ordinary_per_listed_unit':l['shares']['ordinary_per_listed_unit'],
        'verified':l['shares'].get('ratio_evidence',{}).get('value') is not None,'reason':'Metadatos anteriores; verificar evidencia de unidad cotizada'}
    quote=payload.get('quote');price_age=age(as_of,(quote or {}).get('as_of'))
    quote_ok=bool(quote and quote.get('price_usd') is not None and quote['price_usd']>0 and price_age is not None and 0<=price_age<=7)
    days=age(as_of,l['balance']['period_end']);source_refs=[]
    for metric in b.values():source_refs.extend(metric.get('sources',[]))
    sources=list({json.dumps(s,sort_keys=True):s for s in source_refs}.values())
    risks=['Hipótesis históricas/sectoriales, no consenso prospectivo ni metodología validada.',
        'NOPAT, NWC, reinversión y ROIC conservan las clasificaciones/proxies del ledger.']
    blocks=[]
    if days is None or not 0<=days<=185:blocks.append('Balance ausente, futuro o de más de 185 días')
    if l['balance']['balance_check']['passed'] is not True:blocks.append('Identidad del balance no verificada')
    if not l.get('ttm'):blocks.append('TTM fiscal común no reconstruible')
    if not identity.get('verified'):risks.append(identity.get('reason','Unidad cotizada no acreditada'))
    if not quote_ok:risks.append('Precio/fecha ausente, futuro o de más de 7 días; MOS y comparación con mercado bloqueados')
    industry=industry_for_sic(issuer.get('sic'));reference=(capital or {}).get('industries',{}).get(industry)
    cp=None
    if capital.get('unavailable') or l['currency']!=(capital or {}).get('currency'):
        blocks.append('Sin perfil de descuento fechado para moneda '+l['currency']+'; no se aplica Rf USD a flujos nativos')
    elif reference is None:blocks.append('Sin referencia sectorial de riesgo/intensidad para SIC oficial; no se usa beta semiconductor por defecto')
    else:
        if age(as_of,capital['risk_free']['date']) is None or not 0<=age(as_of,capital['risk_free']['date'])<=7:blocks.append('Rf no vigente')
        if not 0<=age(as_of,capital['erp']['date'])<=45:blocks.append('ERP no vigente')
        cp={'risk_free':capital['risk_free'],'erp':capital['erp'],
            'asset_beta':{'value':reference['asset_beta'],'date':reference['date'],'kind':reference['kind']},
            'credit_spread':capital['debt_spread_policy'],'sources':capital['sources'],'industry':industry,
            'currency':l['currency'],'terminal_growth_policy':capital.get('terminal_growth_policy',[.02,.025,.03]),'limitations':capital.get('limitations',[])}
        risks.append('Beta y ventas/capital: referencia sectorial '+industry+' de '+reference['date']+', no parámetros verificados del emisor')
    out={'schema_version':'valuation-assessment-v1','engine_version':VERSION,'as_of':as_of,'ticker':l['ticker'],
        'currency':l['currency'],'methodology':method,'identity':identity,'price':quote,'quote_usable':quote_ok,
        'quality':{'balance_date':l['balance']['period_end'],'balance_age_days':days,'price_age_days':price_age,
            'annual_periods':len(history),'ttm_start':(l.get('ttm') or {}).get('start'),'ttm_end':(l.get('ttm') or {}).get('end'),
            'source_count':len({s.get('sha256') or s.get('url') for s in sources}),'balance_identity_verified':l['balance']['balance_check']['passed']},
        'provider_eodhd':{k:provider.get(k) for k in ('status','as_of','coverage','blocking_reason')},'valuation_level':'diagnostic',
        'native_fx_date':(payload.get('fx_observation') or {}).get('date'),'native_fx_to_usd':native_fx(payload,as_of),'capital_reference':cp,'capital_structure':payload.get('capital_structure'),'diagnostic_range':None,'conditional_range':None,'per_share_range':None,
        'margin_of_safety_conditional':None,'cases':{},'sensitivity':[],
        'bridge':{'known_items':{k:b.get(k) for k in ['financial_debt','cash','investments_current','investments_nonmarketable','nci','leases_finance']},
            'equity_range':None,'per_listed_unit_usd':None,
            'pending':['Caja excedente/restricciones y reserva operativa no acreditadas','Valor/tributación y carácter no operativo de inversiones',
                'Deuda de mercado, inclusión de leases, minoritarios y otros derechos','Acciones puntuales/dilución futura y equivalencia de clases/ADR']},
        'blocking_reasons':blocks,'risks':risks,'actionable':False,'methodology_validated':False,'fair_value_validated':None}
    if method['framework']=='not_valuable':blocks.append(method['reason'])
    elif method['framework']=='ffo_nav':
        blocks.extend(['FFO/AFFO atribuible a common equity y reconciliación no incorporados',
            'NAV requiere valor de inmuebles/NOI/cap rates, deuda y derechos de terceros; equity contable no es NAV'])
    elif method['framework']=='residual_income':
        _residual(out,l,reference,capital)
    elif method['official_sic']==7841:blocks.append('Contenido audiovisual: inversión/amortización y licencias requieren reconciliación específica; CAPEX físico no basta para FCFF')
    elif method['recovery_required']:blocks.append('Recuperación/pérdidas: se requiere previsión de recuperación y financiación; no se fuerza NOPAT positivo')
    elif not blocks:_operating(out,l,cp,reference)
    if payload.get('capital_structure'):
        out['bridge_analysis']=bridge_analysis(payload,payload['capital_structure'],out['cases'])
    _admit_equity_bridge(out,payload)
    out['status']='conditional_per_share' if out['per_share_range'] else ('conditional_enterprise_value' if out['conditional_range'] else ('diagnostic_only' if out['diagnostic_range'] else 'blocked'))
    out['blocking_reasons']=list(dict.fromkeys(blocks+out['bridge']['pending']))
    from .estimated_valuation import estimate,POLICY
    out['estimated_valuation']=estimate(payload,out)
    if out['estimated_valuation']['admissible']:
        out['valuation_level']='estimated';out['status']='estimated_per_share'
    out['market']=(provider.get('general') or {}).get('Exchange') or 'SEC'
    out['sector']=(provider.get('general') or {}).get('Sector') or issuer.get('industry') or 'unclassified'
    structure=payload.get('capital_structure') or {};evidence=list((structure.get('metrics') or {}).values())
    present=sum(r.get('value') is not None for r in evidence)
    out['evidence_quality']={'observed_fields':present,'tracked_fields':len(evidence),'coverage_fraction':present/len(evidence) if evidence else 0,
        'definition':'Completeness of tracked financial fields, not probability that fair value is correct'}
    if out['per_share_range'] is None:out['risks'].append('Sin puente patrimonial admisible no hay FV por acción ni MOS, aunque exista un rango EV')
    fingerprint={'ledger':l,'capital':capital,'identity':identity,'as_of':as_of,'engine_version':VERSION,
        'equity_adjustments':payload.get('equity_adjustments'),'source_receipts':payload.get('source_receipts'),
        'capital_structure':payload.get('capital_structure'),'dilution_inventory':payload.get('dilution_inventory'),'fx_observation':payload.get('fx_observation'),'market_quote':payload.get('quote'),'estimated_policy':POLICY}
    out['input_fingerprint']=hashlib.sha256(json.dumps(fingerprint,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return out


def _admit_equity_bridge(out,payload):
    """Adapter contract for evidenced economic adjustments. Raw cash is not excess cash.
    Future adapters may supply these amounts; today's generic SEC ingestion leaves
    them absent instead of manufacturing policy decisions from accounting balances.
    """
    value_range=out.get('conditional_range');adjustments=payload.get('equity_adjustments')
    if not value_range or value_range['kind']!='enterprise_value' or not adjustments:return
    ledger=payload['financial_ledger'];end=ledger['balance']['period_end'];fields={}
    hashes={r.get('sha256') for r in payload.get('source_receipts',[])}
    for key in ('excess_cash','investments_net_tax','debt','incremental_leases','minorities','other_claims'):
        item=adjustments.get(key) or {}
        if not re.fullmatch('[a-f0-9]{64}',str(item.get('source_sha256',''))):return
        if item.get('currency')!=ledger['currency'] or item.get('period_end')!=end or not item.get('source_url') or item.get('source_sha256') not in hashes:return
        if item.get('classification')!='documented_economic_adjustment':return
        fields[key]=item.get('value')
    shares=ledger['shares']['outstanding'];ratio=out['identity'].get('ordinary_per_listed_unit')
    if not out['identity'].get('verified') or shares.get('period_end')!=end or not 0<=age(out['as_of'],shares['period_end'])<=185:return
    # A later cover count is useful context, but not a silent substitute for a
    # closing capitalization without the associated cash/equity roll-forward.
    fx=native_fx(payload,out['as_of'])
    if fx is None:return
    inventory=payload.get('dilution_inventory') or {}
    if inventory.get('scope')!='complete_outstanding_awards' or inventory.get('unit')!='ordinary_shares':return
    if inventory.get('period_end')!=shares['period_end'] or inventory.get('source_sha256') not in hashes or not inventory.get('source_url'):return
    if inventory.get('settlement_currency')!=ledger['currency']:return
    if not inventory.get('settlement_date') or not 0<=age(out['as_of'],inventory['settlement_date'])<=7:return
    try:
        denominator=diluted_shares(shares.get('value'),inventory.get('rsus'),inventory.get('options'),inventory.get('settlement_price'))
    except (ValueError,TypeError,KeyError):return
    lows=[];equities=[]
    try:
        for ev in (value_range['low'],value_range['high']):
            result=equity_bridge(ev,**fields,ordinary_shares=denominator['diluted_point_shares'],ordinary_per_unit=ratio,fx_to_usd=fx)
            if result['missing']:return
            lows.append(result['per_listed_unit_usd']);equities.append(result['equity_value'])
    except ValueError:return
    out['bridge'].update(equity_range={'low':min(equities),'high':max(equities),'currency':ledger['currency']},
        per_listed_unit_usd={'low':min(lows),'high':max(lows)},dilution=denominator,pending=[])
    out['per_share_range']={'low':min(lows),'high':max(lows),'currency':'USD','status':'conditional_not_validated'}
    if out.get('bridge_analysis'):
        analysis=out['bridge_analysis'];analysis.update(admissible=True,pending=[],per_share_range=out['per_share_range'],dilution=denominator)
        for name,step in analysis['steps'].items():
            result=equity_bridge(step['enterprise_value'],**fields,ordinary_shares=denominator['diluted_point_shares'],ordinary_per_unit=ratio,fx_to_usd=fx)
            step.update(equity_value=result['equity_value'],fair_value_per_share=result['per_listed_unit_usd'],status='conditional_not_validated')
    if out['quote_usable'] and min(lows)>0:out['margin_of_safety_conditional']=1-out['price']['price_usd']/min(lows)


def _operating(out,l,cp,ref):
    blocks=out['blocking_reasons'];hist=l['annual_history'];m=l['ttm']['metrics']
    minimum=7 if out['methodology']['normalization_required'] else 3
    margins=[];taxes=[];growth=[];intensities=[]
    for p in hist:
        v=p['metrics'];rev=value(v,'revenue');ebit=value(v,'ebit');pretax=value(v,'pretax');tax=value(v,'tax')
        if rev is not None and rev>0 and ebit is not None:margins.append(ebit/rev)
        if pretax is not None and pretax>0 and tax is not None and 0<=tax/pretax<=.5:taxes.append(tax/pretax)
    for a,z in zip(hist,hist[1:]):
        ra=value(a['metrics'],'revenue');rz=value(z['metrics'],'revenue');ri=value(a['metrics'],'reinvestment')
        if ra and rz and ra>0 and rz>0:
            years=(date.fromisoformat(z['end'])-date.fromisoformat(a['end'])).days/365.25
            if not .8<years<1.2:continue
            growth.append((rz/ra)**(1/years)-1)
            if ri is not None and ri>0 and rz>ra:intensities.append((rz-ra)/ri)
    if len(margins)<minimum or len(taxes)<3 or len(growth)<2:
        blocks.append(f'Historia económica insuficiente: se requieren {minimum} márgenes anuales y 3 tasas fiscales observables');return
    revenue=value(m,'revenue')
    if revenue is None or revenue<=0:blocks.append('Ingresos TTM no admisibles');return
    sc=median(intensities) if len(intensities)>=3 else ref.get('sales_to_capital')
    source='company_forward_sales_change_over_prior_reinvestment_proxy' if len(intensities)>=3 else 'third_party_sector_sales_over_book_capital_proxy'
    if sc is None or not .05<=sc<=10:blocks.append('Intensidad de capital ausente/no admisible; no se aplica ROIIC genérico');return
    tax=median(taxes);cost=capital_cost(cp,0,1,tax);ku=cost['ku']
    debt=value(l['balance']['metrics'],'financial_debt');shares=l['shares']['outstanding']['value'];quote=out.get('price')
    if not l['balance']['debt_scope'].startswith(('total_reported','current_plus_noncurrent')):
        debt=None
        out['risks'].append('Deuda identificada es un subtotal: no se trata como deuda total en WACC/financiación')
    if debt is not None and shares is not None and out['quote_usable'] and out['identity'].get('verified') and out.get('native_fx_to_usd',1. if l['currency']=='USD' else None) is not None:
        fx=out.get('native_fx_to_usd',1.)
        equity=market_equity_native(quote['price_usd'],shares,out['identity']['ordinary_per_listed_unit'],fx)
        cost=capital_cost(cp,debt,equity,tax)
    else:cost={**cost,'wacc':None,'method':cost['method']+'; sin estructura cotizada verificada, WACC no disponible'}
    out['capital_cost']=cost
    cost['method']='CAPM sectorial; FCFF a Ku para EV operativo sin escudos de financiación. WACC solo diagnóstico; no se duplican beneficios fiscales. Deuda contable y spread analítico no son precios de mercado verificados.'
    out['scenario_policy']={'kind':'historical_diagnostic_not_forecast','growth_samples':growth,'margin_samples':margins,'tax_samples':taxes,
        'sales_to_capital':sc,'intensity_source':source,'intensity_samples':intensities,
        'definition':'Cuartiles históricos son sensibilidades, no probabilidades. g explícito limitado a −25%/15% y converge a 2%/2.5%/3% nominal USD. Una contracción no se eleva a cero; liberar capital/recuperarse requiere evidencia y bloquea el rango admisible. Margen histórico normalizado, no guía del emisor. Capital incremental incluye reserva operativa; proxy histórico excluye caja.'}
    terminal_growths=cp.get('terminal_growth_policy',[.02,.025,.03])
    out['scenario_policy']['currency']=l['currency'];out['scenario_policy']['terminal_growth_values']=terminal_growths
    out['scenario_policy']['definition']=out['scenario_policy']['definition'].replace('2%/2.5%/3% nominal USD','crecimiento terminal nominal en '+l['currency']+' según perfil mostrado')
    for name,q,gt in zip(('conservador','base','optimista'),(.25,.5,.75),terminal_growths):
        raw_growth=percentile(growth,q);g1=max(-.25,min(.15,raw_growth));margin=percentile(margins,q)
        if margin<=0:blocks.append('Un escenario histórico tiene margen no positivo; se requiere recuperación, no se omite el caso');continue
        if ku<=gt:blocks.append('Costo de capital no supera crecimiento terminal');continue
        terminal_sc=ku/(margin*(1-tax));rev=revenue;rows=[]
        for year in range(1,11):
            g=g1+(gt-g1)*(year-1)/9;rev*=1+g
            scale=sc+(terminal_sc-sc)*max(0,(year-5)/5)
            rows.append({'year':year,'label':'Año '+str(year),'time':float(year),'growth':g,'revenue':rev,
                'margin':margin,'tax':tax,'nopat':rev*margin*(1-tax),'sales_to_capital':scale})
        forward_reinvestment(rows,gt)
        v=discount_fcff(rows,ku,gt,rows[-1]['nopat']*(1+gt),ku)
        cash=value(l['balance']['metrics'],'cash');reserve=None if cash is None else revenue*(1-margin)*60/365.25
        capital_release=any(r['reinvestment']<0 for r in rows)
        opening_reserve=reserve
        initial_gap=max(0,reserve-cash) if cash is not None and reserve is not None else None
        feasible=cash is not None and debt is not None and not capital_release and initial_gap<=.01;opening=cash;first=0 if initial_gap is not None and initial_gap>.01 else None
        for r in rows:
            if cash is None: r.update(cash=None,unfunded=None)
            else:
                nextcost=r['revenue']*(1+(rows[r['year']]['growth'] if r['year']<10 else gt))*(1-margin)
                required=nextcost*60/365.25;delta=required-reserve
                interest=None if debt is None else debt*cost['kd_pre_tax']
                if interest is None:feasible=False;r.update(cash=None,unfunded=None);cash=None;continue
                cash+=r['fcff']+delta-interest*(1-tax)
                gap=max(0,required-cash);feasible=feasible and gap<=.01
                if gap>.01 and first is None:first=r['year']
                r.update(cash=cash,operating_cash_reserve=required,operating_cash_change=delta,
                    other_operating_reinvestment=r['reinvestment']-delta,interest=interest,unfunded=gap)
                reserve=required
        out['cases'][name]={'growth_initial':g1,'growth_observed_quantile':raw_growth,'growth_terminal':gt,'margin':margin,'tax':tax,
            'capital_release_requires_evidence':capital_release,'opening_operating_cash_reserve':opening_reserve,'opening_funding_gap':initial_gap,
            'projection':rows,**v,'enterprise_value_diagnostic':v['unlevered_ev'],
            'funding_feasible_under_policy':feasible,'first_unfunded_year':first,
            'policy':'Sin nueva financiación; deuda contable refinanciada a spread analítico, escudo/caja operativa aproximados. Saldos al último balance; sin movimientos posteriores acreditados.',
            'actionable':False}
    if len(out['cases'])==3:
        values=[x['unlevered_ev'] for x in out['cases'].values()]
        out['diagnostic_range']={'kind':'enterprise_value','currency':l['currency'],'low':min(values),'high':max(values)}
        if all(r['funding_feasible_under_policy'] for r in out['cases'].values()):out['conditional_range']=out['diagnostic_range']
        else:
            missing=[]
            if value(l['balance']['metrics'],'cash') is None:missing.append('caja')
            if debt is None:missing.append('deuda financiera total')
            release=any(r['capital_release_requires_evidence'] for r in out['cases'].values())
            blocks.append(('Financiación no evaluable: falta '+', '.join(missing) if missing else ('Contracción/recuperación y liberación de capital no acreditadas' if release else 'Déficit de financiación bajo política sin nuevas emisiones'))+'; rango solo diagnóstico')
        base=out['cases']['base']
        for shift in (-.01,0,.01):
            rate=ku+shift
            if rate<=base['growth_terminal']:continue
            value_=discount_fcff(base['projection'],rate,base['growth_terminal'],base['projection'][-1]['nopat']*(1+base['growth_terminal']),ku)
            out['sensitivity'].append({'discount':rate,'enterprise_value':value_['unlevered_ev'],'policy':'Solo descuento cambia; ROIIC terminal permanece fijo'})


def _residual(out,l,ref,capital):
    blocks=out['blocking_reasons'];b=l['balance']['metrics'];common=value(b,'equity_common')
    if common is None:
        parent=value(b,'equity_parent');pref=value(b,'preferred_equity')
        if parent is not None and pref is not None:common=parent-pref
    if common is None or common<=0:blocks.append('Common equity no acreditado: no se presume preferred equity cero');return
    income=value((l.get('ttm') or {}).get('metrics',{}),'net_income_common')
    if income is None:blocks.append('Beneficio atribuible a common equity no acreditado; no se sustituye por beneficio consolidado');return
    if ref is None or l['currency']!=(capital or {}).get('currency'):return
    if blocks:return
    ke=capital['risk_free']['value']+ref['equity_beta']*capital['erp']['value']
    observed=income/common
    if not 0<observed<.5:blocks.append('ROE de recuperación/no normalizado requiere modelo dedicado');return
    out['residual_inputs']={'common_equity':common,'common_income_ttm':income,'roe_closing_book_proxy':observed,
        'ke':ke,'industry_equity_beta':ref['equity_beta'],'policy':'ROE sobre cierre, no capital medio. Payout 50% y convergencia a Ke son hipótesis analíticas; solvencia/capital regulatorio no verificados.'}
    for name,delta in [('conservador',-.02),('base',0),('optimista',.02)]:
        start=observed+delta
        path=[start+(ke-start)*i/9 for i in range(10)]
        out['cases'][name]=residual_income(common,path,ke,.5,ke)
    values=[r['equity_value_diagnostic'] for r in out['cases'].values()]
    out['diagnostic_range']={'kind':'common_equity','currency':l['currency'],'low':min(values),'high':max(values)}
    blocks.append('Capital regulatorio, solvencia, payout distribuible y common equity medio no acreditados: equity solo diagnóstico, sin rango admisible')
