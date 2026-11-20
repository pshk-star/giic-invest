"""Operating-driver DCF and explicit funding simulation, never a governing FV.

FCFF is discounted at unlevered CAPM cost. Financing tax shields are valued
separately (APV); changing debt is not hidden inside a fixed WACC or counted twice.
Financing resources, reserve cash and issue prices are conditional policy assumptions.
"""
from copy import deepcopy
from datetime import date, timedelta
import hashlib
import json
import math

CALCULATOR_VERSION = 'nvda-economic-dcf-v2-forward-total-capital'

SCENARIOS = {
    "conservador": {
        "growth": [.10,.06,.03,0,.03,.03,.025,.025,.02,.02],
        "margin_first": .55,"margin_terminal": .35,"tax_first": .18,"tax_terminal": .23,
        "sales_to_capital": 2.5,"terminal_growth": .02,"guide_bound":"low",
        "thesis":"Restricciones de energía/HBM y digestión de capex reducen pedidos; ASIC internos y competencia presionan precios. Requiere caída de margen hacia 35%, sin perpetuar el crecimiento reciente.",
        "falsifier":"Ventas/márgenes sostenidamente superiores al caso y menor intensidad de capital invalidarían esta hipótesis bajista."},
    "base": {
        "growth": [.20,.18,.15,.12,.10,.08,.06,.045,.03,.025],
        "margin_first": .60,"margin_terminal": .40,"tax_first": .17,"tax_terminal": .21,
        "sales_to_capital": 3.,"terminal_growth": .025,"guide_bound":"center",
        "thesis":"La demanda de IA crece, pero energía, financiación de clientes y competencia desaceleran ventas; margen converge a 40%. La infraestructura IEA contextualiza demanda, no predice ventas de NVDA.",
        "falsifier":"Retraso de proyectos, concentración de clientes o pérdida de cuota impedirían 20% inicial; conservar márgenes actuales diez años no es requisito del caso."},
    "optimista": {
        "growth": [.30,.25,.22,.18,.15,.12,.09,.06,.04,.03],
        "margin_first": .64,"margin_terminal": .45,"tax_first": .16,"tax_terminal": .19,
        "sales_to_capital": 3.5,"terminal_growth": .03,"guide_bound":"high",
        "thesis":"NVIDIA mantiene cuota, software y pricing mientras se resuelven cuellos de botella. Incluso aquí crecimiento converge a 3% y margen a 45%; demanda eléctrica no se convierte mecánicamente en ventas.",
        "falsifier":"ASIC de clientes, caída de retornos del capex IA o escasez prolongada de HBM/red eléctrica invalidarían las ventajas requeridas."},
}
CONTEXT = [
    {"kind":"third_party_forecast","source_date":"2026","url":"https://www.iea.org/reports/key-questions-on-energy-and-ai/executive-summary",
     "meaning":"IEA prevé expansión de centros de datos, con límites de energía/HBM y dependencia de financiación. No es previsión de ingresos ni cuota de NVIDIA."},
    {"kind":"observed_issuer_disclosure","source_date":"2026-11-17","url":"https://www.sec.gov/Archives/edgar/data/1045810/000104581026000088/supplementalfinancialinfor.htm",
     "meaning":"Información suplementaria de octubre: concentración de clientes y exposición al ciclo; lectura junto con comunicado y riesgos del 10-K. No se infiere demanda final de cuentas por cobrar."},
    {"kind":"policy_reference","source_date":"2025-08-22","url":"https://www.federalreserve.gov/faqs/economy_14400.htm",
     "meaning":"Meta de inflación PCE 2%; g nominal terminal 2%–3% es hipótesis analítica de crecimiento real 0%–1%, no previsión oficial de NVIDIA."},
    {"kind":"observed_issuer_risks","source_date":"2026-02-25","url":"https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm",
     "meaning":"Competencia de aceleradores/ASIC, concentración y capacidad de proveedores; fundamenta riesgos, no porcentajes de escenarios."},
]


def number(x, label, low=None, high=None):
    if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x):
        raise ValueError(label+": número finito requerido")
    if low is not None and x<low or high is not None and x>high:
        raise ValueError(label+": fuera de rango")
    return x


def capital_cost(profile, debt, equity, tax, spread_extra=0):
    rf=number(profile['risk_free']['value'],'Rf',0,.2)
    erp=number(profile['erp']['value'],'ERP',0,.2)
    beta=number(profile['asset_beta']['value'],'beta activo',.01,4)
    spread=number(profile['credit_spread']['value'],'spread',0,.2)+spread_extra
    number(debt,'deuda',0);number(equity,'equity',1);number(tax,'impuesto',0,.5)
    # Hamada assumes debt beta zero; this is a low-leverage approximation, not distress pricing.
    beta_l=beta*(1+(1-tax)*debt/equity)
    ke=rf+beta_l*erp;kd=rf+spread;wd=debt/(debt+equity)
    return {'risk_free':rf,'erp':erp,'asset_beta':beta,'levered_beta':beta_l,
        'ku':rf+beta*erp,'kd_pre_tax':kd,'ke':ke,'debt_weight':wd,'equity_weight':1-wd,
        'wacc':ke*(1-wd)+kd*(1-tax)*wd,'tax_shield_rate':tax,
        'method':'CAPM sectorial; beta releverada con D/E. Deuda contable aproxima mercado. WACC se muestra como diagnóstico; APV descuenta FCFF a Ku y escudos a Kd.'}


def validate_inputs(ledger,profile,s,policy):
    if ledger['ticker']!='NVDA' or ledger['currency']!='USD' or ledger['shares']['ordinary_per_listed_unit']!=1:
        raise ValueError('Este perfil requiere NVDA ordinaria USD; no se extrapola a ADR/otros emisores')
    if not ledger.get('economic_case',{}).get('management_guidance'):
        raise ValueError('Guía oficial verificable requerida; no se usa fallback')
    asof=date.fromisoformat(ledger['as_of'])
    if date.fromisoformat(profile['as_of'])>asof:raise ValueError('Perfil posterior al as_of financiero')
    for key in ['risk_free','erp','asset_beta','credit_spread']:
        if date.fromisoformat(profile[key]['date'])>asof:raise ValueError('Fuente de capital posterior al as_of')
    if profile['currency']!='USD':raise ValueError('Moneda de descuento inconsistente')
    q=(ledger['valuation'].get('wacc') or {}).get('quote') or {}
    number(q.get('price_usd'),'precio para pesos',.01)
    if not q.get('as_of') or not 0<=(asof-date.fromisoformat(q['as_of'])).days<=7:
        raise ValueError('Precio para estructura de capital ausente, futuro o antiguo')
    for k in ('revenue','ebit'):
        number(ledger['latest_reported']['metrics'][k]['value'],'YTD '+k,0)
    ttm=ledger['ttm']['metrics']
    number(ttm['revenue']['value'],'ventas TTM',0)
    number(ttm['ebit']['value'],'EBIT TTM',0)
    number(ttm['revenue']['value']-ttm['ebit']['value'],'costo operativo TTM',0)
    if not isinstance(policy['liquidate_debt_securities'],bool):raise ValueError('Política de liquidez booleana requerida')
    if len(s['growth'])!=10:raise ValueError('Se requieren diez crecimientos explícitos')
    for g in s['growth']:number(g,'crecimiento',-.5,.8)
    for k in ['margin_first','margin_terminal']:number(s[k],k,.01,.8)
    for k in ['tax_first','tax_terminal']:number(s[k],k,0,.5)
    number(s['sales_to_capital'],'ventas/capital incremental',.01,10)
    number(s['terminal_growth'],'g terminal',0,.04)
    if abs(s['growth'][-1]-s['terminal_growth'])>1e-10:raise ValueError('Crecimiento año 10 no converge a g terminal')
    for k in ['cash_days','debt_capacity','equity_capacity','debt_to_ebit_limit','payout_fraction']:
        number(policy[k],k,0,180 if k=='cash_days' else (1 if k=='payout_fraction' else None))
    number(policy['issue_price_usd'],'precio emisión',.01)
    if s.get('roiic_override') is not None:number(s['roiic_override'],'ROIIC estrés',.01,3)


def project(ledger,profile,s):
    """FY2027 anchor = observed 9M + issuer Q4 guide; first cash flow is remaining stub.

    Uniform within-quarter recognition is an explicit estimate, not realized data.
    Net reinvestment = change in sales / incremental sales-to-capital; ROIIC emerges
    from change in NOPAT. Terminal incremental return converges to Ku, not 2×WACC.
    """
    guide=ledger['economic_case']['management_guidance'];m=ledger['latest_reported']['metrics']
    if 'additional week' not in guide['excerpt']:raise ValueError('Calendario Q4 de 14 semanas no acreditado')
    end=date.fromisoformat(ledger['balance']['period_end'])+timedelta(weeks=14)
    asof=date.fromisoformat(ledger['as_of']);remaining=(end-asof).days
    if not 0<remaining<=98:raise ValueError('Perfil de stub fuera de su período; refrescar guía/modelo')
    fraction=remaining/98;dt=remaining/365.25
    qrev=guide['quarter_revenue_'+s['guide_bound']]
    gm={'low':guide.get('gross_margin_low'),'center':(guide['gross_margin_low']+guide['gross_margin_high'])/2,'high':guide['gross_margin_high']}[s['guide_bound']]
    qebit=qrev*gm-guide['gaap_quarter_opex']
    rev=m['revenue']['value']+qrev;ebit=m['ebit']['value']+qebit
    if rev is None or ebit is None:raise ValueError('YTD observado incompleto')
    prev_nopat=ebit*(1-s['tax_first'])
    ku=capital_cost(profile,1,100,s['tax_first'])['ku']
    if ku<=s['terminal_growth']:raise ValueError('Ku ≤ g terminal: perpetuidad no admisible')
    terminal_sc=ku/(s['margin_terminal']*(1-s['tax_terminal']))
    # Stub capital bridge: change in annualized quarterly run-rate, then remaining fraction.
    # Direct Q3 revenue from column 0 of the original issuer income statement.
    # The ingestion retains this separate quarter observation, not an annualized YTD.
    prior_q=ledger.get('economic_model_observed_q3_revenue')
    if prior_q is None:raise ValueError('Ingreso Q3 observado requerido para inversión del stub')
    stub_nopat=qebit*(1-s['tax_first'])*fraction
    rows=[{'year':0,'label':'Q4 FY2027 restante','duration':dt,'time':dt,'revenue':qrev*fraction,
        'annual_cost_runrate':(qrev-qebit)*365.25/98,'growth':None,'margin':qebit/qrev,'tax':s['tax_first'],
        'nopat':stub_nopat,'reinvestment':0.,'fcff':stub_nopat,
        'roiic':None,'sales_to_capital':s['sales_to_capital']}]
    base={'fy2027_revenue':rev,'fy2027_ebit':ebit,'fy2027_nopat':prev_nopat,
        'status':'observed_9M_plus_management_guide_not_realized','fiscal_end_derived':end.isoformat(),
        'remaining_fraction':fraction,'observed_q3_revenue':prior_q,'stub_policy':'Guía del trimestre × días restantes/98; reconocimiento/cobros uniformes, saldos de octubre llevados al as_of sin roll-forward verificado. Reinversión del stub para crecimiento FY2028 × fracción restante; la parte anterior al as_of no está conciliada. Supuestos analíticos, no datos realizados.'}
    for year,growth in enumerate(s['growth'],1):
        f=(year-1)/9
        margin=s['margin_first']+(s['margin_terminal']-s['margin_first'])*f
        tax=s['tax_first']+(s['tax_terminal']-s['tax_first'])*f
        # Hold observed-proxy intensity initially, converge incremental investment economics in years 6–10.
        fade=max(0,(year-5)/5)
        sc=s['sales_to_capital']+(terminal_sc-s['sales_to_capital'])*fade
        new_rev=rev*(1+growth);nopat=new_rev*margin*(1-tax)
        rows.append({'year':year,'label':'FY'+str(2027+year),'duration':1,'time':dt+year,
            'revenue':new_rev,'annual_cost_runrate':new_rev*(1-margin),'growth':growth,'margin':margin,'tax':tax,
            'nopat':nopat,'reinvestment':0.,'fcff':nopat,
            'roiic':None,'sales_to_capital':sc})
        rev,prev_nopat=new_rev,nopat
    gt=s['terminal_growth'];terminal_nopat=rows[-1]['nopat']*(1+gt)
    # Cash reinvested at t finances growth at t+1, matching terminal reinvestment.
    # In particular, year 10 already pays for year 11 growth; no free terminal growth.
    for i,row in enumerate(rows):
        if i==0:
            delta_sales=rows[1]['revenue']-base['fy2027_revenue']
            delta_nopat=rows[1]['nopat']-base['fy2027_nopat']
            allocation=fraction
        else:
            next_revenue=rows[i+1]['revenue'] if i+1<len(rows) else row['revenue']*(1+gt)
            next_nopat=rows[i+1]['nopat'] if i+1<len(rows) else terminal_nopat
            delta_sales=next_revenue-row['revenue'];delta_nopat=next_nopat-row['nopat']
            allocation=1.
        investment=delta_sales/row['sales_to_capital']
        if s.get('roiic_override') is not None:
            investment=max(0,delta_nopat)/s['roiic_override']
        investment*=allocation
        row.update(reinvestment=investment,fcff=row['nopat']-investment,
            roiic=delta_nopat*allocation/investment if investment else None,
            next_period_sales_change_financed=delta_sales*allocation,
            next_period_nopat_change_financed=delta_nopat*allocation)
    terminal_investment=terminal_nopat*gt/ku
    terminal_fcff=terminal_nopat-terminal_investment
    tv=terminal_fcff/(ku-gt);explicit=sum(r['fcff']/(1+ku)**r['time'] for r in rows)
    terminal_pv=tv/(1+ku)**rows[-1]['time']
    return rows,base,{'ku':ku,'explicit_pv':explicit,'terminal_pv':terminal_pv,
        'unlevered_ev':explicit+terminal_pv,'terminal_roiic':ku,'terminal_fcff':terminal_fcff,
        'terminal_reinvestment':terminal_investment,'terminal_weight':terminal_pv/(explicit+terminal_pv) if explicit+terminal_pv else None}


def simulate(ledger,profile,scenario,policy):
    validate_inputs(ledger,profile,scenario,policy)
    rows,base,value=project(ledger,profile,scenario)
    b=ledger['balance']['metrics'];cash=b['cash']['value'];debt=b['financial_debt']['value']
    shares=ledger['shares']['outstanding']['value']
    if any(x is None for x in (cash,debt,shares)):raise ValueError('Saldos/acciones de financiación incompletos')
    if policy['liquidate_debt_securities']:
        liquid=b['investments_debt_current']['value']
        if liquid is None:raise ValueError('No hay saldo separado de inversiones de deuda; no se liquida un total mixto')
        cash+=liquid
    quote=(ledger['valuation'].get('wacc') or {}).get('quote') or {}
    px=quote.get('price_usd')
    if px is None or px<=0:raise ValueError('Precio observado requerido para pesos de capital, no para calibrar EV')
    initial_cost=capital_cost(profile,debt,shares*px,scenario['tax_first'])
    # Sales/capital is total incremental operating capital, including required cash.
    # A transfer to operating cash stays on the cash balance; subtracting it both
    # in FCFF and again as cash leaving the company would double-count the reserve.
    ttm=ledger['ttm']['metrics']
    reserve_open=(ttm['revenue']['value']-ttm['ebit']['value'])*policy['cash_days']/365.25
    debt_used=equity_used=tax_pv=0.;tax_discount=1.;alive=True;first_gap=None
    for i,r in enumerate(rows):
        annual_ebit=max(r['nopat']/(1-r['tax'])/r['duration'],1)
        cost=capital_cost(profile,debt,max(shares*px,1),r['tax'],
            .0025*max(0,debt/annual_ebit-1))
        cash_open=cash;debt_open=debt
        interest=debt*cost['kd_pre_tax']*r['duration']
        shield=min(interest,max(0,r['nopat']/(1-r['tax'])))*r['tax']
        tax_discount*=(1+cost['kd_pre_tax'])**r['duration'];tax_pv+=shield/tax_discount
        next_cost=(rows[i+1]['annual_cost_runrate'] if i+1<len(rows)
            else r['annual_cost_runrate']*(1+scenario['terminal_growth']))
        reserve=next_cost*policy['cash_days']/365.25
        reserve_change=reserve-reserve_open
        cash+=r['fcff']+reserve_change-interest+shield
        need=max(0,reserve-cash)
        draw=min(need,max(0,policy['debt_capacity']-debt_used),
            max(0,policy['debt_to_ebit_limit']*max(r['nopat']/(1-r['tax']),0)/r['duration']-debt))
        debt+=draw;debt_used+=draw;cash+=draw;need=max(0,reserve-cash)
        issue=min(need,max(0,policy['equity_capacity']-equity_used))
        new_shares=issue/policy['issue_price_usd'];shares+=new_shares;equity_used+=issue;cash+=issue
        gap=max(0,reserve-cash)
        if gap>.01 and first_gap is None:first_gap=r['year']
        alive=alive and gap<=.01
        payout=max(0,cash-reserve)*policy['payout_fraction'] if alive else 0
        cash-=payout
        # Frozen observed quote is an explicit financing stress assumption, not a FV.
        post=capital_cost(profile,debt,max(shares*px,1),r['tax'],.0025*max(0,debt/annual_ebit-1))
        r.update(cash_open=cash_open,cash=cash,cash_reserve=reserve,debt_open=debt_open,debt=debt,
            interest=interest,tax_shield=shield,debt_issued=draw,equity_issued=issue,new_shares=new_shares,
            shares=shares,dilution=1-ledger['shares']['outstanding']['value']/shares,
            deficit=max(0,-r['fcff']),unfunded=gap,feasible_so_far=alive,payout=payout,
            operating_cash_change=reserve_change,
            other_operating_reinvestment=r['reinvestment']-reserve_change,
            kd_pre_tax=cost['kd_pre_tax'],wacc=post['wacc'],levered_beta=post['levered_beta'])
        reserve_open=reserve
    # Fixed nominal closing debt is assumed refinanced perpetually. No growing-debt tax windfall.
    kd=initial_cost['kd_pre_tax']
    terminal_shield=debt*kd*scenario['tax_terminal']
    tax_pv+=terminal_shield/kd/tax_discount
    diagnostic=value['unlevered_ev']+tax_pv
    fresh=(date.fromisoformat(ledger['as_of'])-date.fromisoformat(profile['as_of'])).days<=31
    return {'calculator_version':CALCULATOR_VERSION,'scenario':deepcopy(scenario),'funding_policy':deepcopy(policy),'anchor':base,'capital':initial_cost,
        'projection':rows,**value,'tax_shield_pv':tax_pv,'enterprise_value_diagnostic':diagnostic,
        'funding_feasible_under_policy':alive,'first_unfunded_year':first_gap,
        'conditional_range_eligible':alive and fresh and not scenario.get('roiic_override'),
        'debt_issued_total':debt_used,'equity_issued_total':equity_used,'sources_current_enough':fresh,
        'funding_capacity_verified':False,'validated_fair_value':None,'methodology_validated':False,'actionable':False,
        'value_method':'APV = PV(FCFF a Ku) + PV(escudos a Kd). No se suma equity emitido al EV ni se resta interés al FCFF; financiación y dilución se muestran aparte.',
        'limitations':['Deuda existente refinanciada, emisiones/draws al cierre de período, sin vencimientos ni liquidez intraperíodo verificados.',
            'Reserva de caja, realización de valores de deuda, spread AA y precio de emisión son condiciones analíticas, no recursos contratados.',
            'Caja puede conservar o distribuir excedente según política; no se recompran acciones ni se modelan dividendos obligatorios.',
            'Ventas/capital incluye caja operativa requerida. Aumentar la reserva es una transferencia dentro de caja, no otro pago externo. Reinversión restante negativa implica liberar otro capital operativo y requiere justificación; el proxy histórico excluye caja y solo contextualiza.',
            'SBC permanece en margen GAAP y no se suma al FCFF; dilución aquí corresponde solo a financiación nueva. SBC futura y derechos patrimoniales siguen pendientes.',
            'Beta sectorial de enero, ERP mensual y AA OAS no equivalen a riesgo idiosincrático ni rendimiento cotizado de bonos de NVIDIA.',
            'Inversiones estratégicas, M&A, vencimientos y obligaciones fuera del capital operativo no se presumen cubiertos. Distress no cuantificado: escenarios sin financiación quedan excluidos del rango.']}


def default_policy(ledger):
    quote=ledger['valuation']['wacc'].get('quote') or {}
    return {'cash_days':60.,'liquidate_debt_securities':True,'debt_capacity':0.,'equity_capacity':0.,
        'debt_to_ebit_limit':2.,'issue_price_usd':quote.get('price_usd',0)*.8,'payout_fraction':0.}


def build_scenarios(ledger,profile):
    policy=default_policy(ledger)
    cases={k:simulate(ledger,profile,s,policy) for k,s in SCENARIOS.items()}
    eligible=[x['enterprise_value_diagnostic'] for x in cases.values() if x['conditional_range_eligible']]
    encoded=json.dumps(profile,sort_keys=True,separators=(',',':'),allow_nan=False)
    m=ledger['ttm']['metrics'];history=ledger['annual_history']
    delta_sales=m['revenue']['value']-history[-1]['metrics']['revenue']['value']
    observed_reinvestment=m['reinvestment']['value']
    sensitivity=[]
    for beta in (1.2,1.5,1.8):
        for intensity in (2.,3.,4.):
            p=deepcopy(profile);p['asset_beta']['value']=beta;s=deepcopy(SCENARIOS['base']);s['sales_to_capital']=intensity
            r=simulate(ledger,p,s,policy)
            sensitivity.append({'asset_beta':beta,'sales_to_capital':intensity,
                'enterprise_value':r['enterprise_value_diagnostic'],'funding_feasible':r['funding_feasible_under_policy']})
    drivers=[]
    for key,step in [('asset_beta',.3),('sales_to_capital',.5),('margin_terminal',.05),('growth_first',.05),('terminal_growth',.005),('tax_terminal',.02)]:
        extremes=[]
        for sign in (-1,1):
            p=deepcopy(profile);s=deepcopy(SCENARIOS['base'])
            if key=='asset_beta':p['asset_beta']['value']+=sign*step
            elif key=='growth_first':s['growth'][0]+=sign*step
            else:s[key]+=sign*step
            if key=='terminal_growth':s['growth'][-1]=s['terminal_growth']
            r=simulate(ledger,p,s,policy);extremes.append(r['enterprise_value_diagnostic'])
        drivers.append({'driver':key,'perturbation':step,'value_minus':extremes[0],'value_plus':extremes[1],
            'absolute_span':abs(extremes[1]-extremes[0]),'base':cases['base']['enterprise_value_diagnostic']})
    return {'schema_version':'economic-dcf-v1','calculator_version':CALCULATOR_VERSION,'as_of':ledger['as_of'],'currency':'USD',
        'profile_id':hashlib.sha256(encoded.encode()).hexdigest(),'capital_profile':profile,
        'context_sources':CONTEXT,'classification':'Todos los parámetros de escenarios son hipótesis analíticas, no consenso, probabilidades ni previsiones atribuidas a IEA/NYU. Datos observados y estimaciones de terceros se identifican en sus fuentes.',
        'observed_intensity':{'sales_change_ttm_vs_last_fy':delta_sales,'ttm_net_reinvestment_proxy':observed_reinvestment,
            'incremental_sales_to_capital_proxy':delta_sales/observed_reinvestment if observed_reinvestment and delta_sales>0 else None,
            'definition':'Comparación TTM vs último FY, no años consecutivos completos; NWC/M&A/FX no depurados. Ancla de plausibilidad para ventas/capital 2.5–3.5, no estimador validado.'},
        'cases':cases,'sensitivity':sensitivity,'value_drivers':sorted(drivers,key=lambda d:d['absolute_span'],reverse=True),
        'numeric_rationale':{
            'growth':'10/20/30% iniciales son hipótesis analíticas de desaceleración frente al salto FY2027 guiado; no tasas publicadas por IEA ni consenso de analistas. Cada trayectoria reduce crecimiento a g nominal terminal.',
            'margin':profile.get('sector_margin_reference'),
            'tax':'16/17/18% iniciales se anclan en guía FY2027. Terminal 19/21/23% son hipótesis de persistencia/pérdida de beneficios fiscales y mix; 21% corresponde al tipo federal citado en el 10-K, no a impuesto operativo observado.',
            'reinvestment':'2.5/3.0/3.5 ventas por capital incremental rodean un proxy contable, no percentiles estadísticos. El retorno incremental termina en Ku para no perpetuar ventajas competitivas.'},
        'conditional_enterprise_value_range':{'low':min(eligible),'high':max(eligible),'currency':'USD',
            'label':'Rango EV condicionado a hipótesis operativas, timing y financiación; no equity ni precio objetivo. Sin probabilidades.'} if len(eligible)==3 else None,
        'validated_fair_value':None,'actionable':False,'methodology_validated':False}
