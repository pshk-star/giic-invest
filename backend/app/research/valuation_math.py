"""Currency-neutral valuation kernels. No ticker rules, data fetching or market fitting."""
import math


def finite(value,name,low=None,high=None):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
        raise ValueError(name+': finite number required')
    if low is not None and value<low or high is not None and value>high:
        raise ValueError(name+': out of bounds')
    return value


def capital_cost(profile,debt,equity,tax,spread_extra=0):
    rf=finite(profile['risk_free']['value'],'Rf',0,.2)
    erp=finite(profile['erp']['value'],'ERP',0,.2)
    beta=finite(profile['asset_beta']['value'],'asset beta',.01,4)
    spread=finite(profile['credit_spread']['value'],'spread',0,.2)+spread_extra
    finite(debt,'debt',0);finite(equity,'equity',1);finite(tax,'tax',0,.5)
    beta_l=beta*(1+(1-tax)*debt/equity)
    ke=rf+beta_l*erp;kd=rf+spread;wd=debt/(debt+equity)
    return {'risk_free':rf,'erp':erp,'asset_beta':beta,'levered_beta':beta_l,
        'ku':rf+beta*erp,'kd_pre_tax':kd,'ke':ke,'debt_weight':wd,'equity_weight':1-wd,
        'wacc':ke*(1-wd)+kd*(1-tax)*wd,'tax_shield_rate':tax,
        'method':'CAPM sectorial; beta releverada con D/E. Deuda contable aproxima mercado. WACC se muestra como diagnóstico; APV descuenta FCFF a Ku y escudos a Kd.'}


def discount_fcff(rows,rate,growth,terminal_nopat,terminal_roiic):
    finite(rate,'discount',.001,.5);finite(growth,'terminal growth',0,.06)
    finite(terminal_nopat,'terminal NOPAT',0);finite(terminal_roiic,'terminal ROIIC',.001,5)
    if rate<=growth or terminal_roiic<=growth:raise ValueError('Terminal discount/ROIIC must exceed growth')
    investment=terminal_nopat*growth/terminal_roiic
    fcff=terminal_nopat-investment
    explicit=sum(r['fcff']/(1+rate)**r['time'] for r in rows)
    terminal=fcff/(rate-growth)/(1+rate)**rows[-1]['time']
    return {'explicit_pv':explicit,'terminal_pv':terminal,'unlevered_ev':explicit+terminal,
        'terminal_fcff':fcff,'terminal_reinvestment':investment,
        'terminal_weight':terminal/(explicit+terminal) if explicit+terminal else None}


def forward_reinvestment(rows,terminal_growth,anchor=None,stub_allocation=1.,roiic_override=None):
    """Investment at t funds t+1. Updates rows; cash timing also applies to terminal."""
    terminal_nopat=rows[-1]['nopat']*(1+terminal_growth)
    for i,row in enumerate(rows):
        if row['year']==0:
            if anchor is None:raise ValueError('Stub requires a separate annual anchor')
            delta_sales=rows[1]['revenue']-anchor['fy2027_revenue']
            delta_nopat=rows[1]['nopat']-anchor['fy2027_nopat']
            allocation=stub_allocation
        else:
            next_revenue=rows[i+1]['revenue'] if i+1<len(rows) else row['revenue']*(1+terminal_growth)
            next_nopat=rows[i+1]['nopat'] if i+1<len(rows) else terminal_nopat
            delta_sales=next_revenue-row['revenue'];delta_nopat=next_nopat-row['nopat'];allocation=1.
        investment=delta_sales/finite(row['sales_to_capital'],'sales/capital',.01,10)
        if roiic_override is not None:investment=max(0,delta_nopat)/finite(roiic_override,'ROIIC',.01,3)
        investment*=allocation
        row.update(reinvestment=investment,fcff=row['nopat']-investment,
            roiic=delta_nopat*allocation/investment if investment else None,
            next_period_sales_change_financed=delta_sales*allocation,
            next_period_nopat_change_financed=delta_nopat*allocation)


def residual_income(book,roe_path,ke,payout,terminal_roe):
    finite(book,'common book equity',.01);finite(ke,'Ke',.001,.5)
    finite(payout,'payout',0,1);finite(terminal_roe,'terminal ROE',-.5,.5)
    rows=[];value=book
    for year,roe in enumerate(roe_path,1):
        finite(roe,'ROE',-.5,.5)
        income=book*roe;residual=income-book*ke
        value+=residual/(1+ke)**year
        end=book+income*(1-payout)
        rows.append({'year':year,'opening_common_equity':book,'income_common':income,
            'residual_income':residual,'common_dividend':income*payout,'closing_common_equity':end})
        book=end
        if book<=0:raise ValueError('Common equity exhausted; recovery model required')
    # Competitive convergence to Ke => no perpetual excess equity returns.
    if abs(terminal_roe-ke)>1e-10:raise ValueError('Unsupported perpetual excess ROE')
    return {'equity_value_diagnostic':value,'projection':rows,'terminal_residual_income':0.}


def nav(property_value,debt,other_claims,nonproperty_assets):
    for label,x in [('property appraisal',property_value),('debt',debt),('other claims',other_claims),('other assets',nonproperty_assets)]:
        finite(x,label,0)
    return property_value+nonproperty_assets-debt-other_claims


def equity_bridge(ev,*,excess_cash,investments_net_tax,debt,incremental_leases,minorities,other_claims,ordinary_shares,ordinary_per_unit,fx_to_usd):
    inputs=locals().copy()
    missing=[k for k,v in inputs.items() if v is None]
    if missing:return {'equity_value':None,'per_listed_unit_usd':None,'missing':missing}
    for k,v in inputs.items():finite(v,k,0 if k!='ev' else None)
    for k in ('ordinary_shares','ordinary_per_unit','fx_to_usd'):
        if inputs[k]<=0:raise ValueError(k+' must be positive')
    equity=ev+excess_cash+investments_net_tax-debt-incremental_leases-minorities-other_claims
    return {'equity_value':equity,'per_listed_unit_usd':equity/ordinary_shares*ordinary_per_unit*fx_to_usd,'missing':[]}
