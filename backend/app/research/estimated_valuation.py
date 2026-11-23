"""Level 2: bounded, explicit economic estimates, never certified Fair Values.

No ticker exceptions or market-price target fitting. Observations establish the
envelope; the published analytical policy supplies uncertain classification,
normalization and financing. Failure to bound a material claim stays Level 1.
"""
from copy import deepcopy
from datetime import date
from .valuation_math import discount_fcff,capital_cost
from .currency_capital import market_equity_native

POLICY={'version':'bounded-operating-estimate-v1','operating_cash_days':60,
    'maximum_unassigned_claims_fraction_of_low_ev':.25,'debt_capacity_nopat_multiple':2.,
    'minimum_interest_coverage':4.,'financing_credit_stress':.02,
    'current_investment_liquidation_tax_stress':.35,'nonoperating_cash_income_spread':.03,
    'reinvestment_normalization_years':10,
    'basis':'Analytical uncertainty/financing limits, not issuer guidance, audited facts or investment recommendations.'}


def estimate(payload,assessment):
    l=payload.get('effective_financial_ledger') if (payload.get('provider_eodhd') or {}).get('status')=='received' else None
    l=l or payload['financial_ledger'];s=payload.get('capital_structure') or {}
    reasons=[]
    def block(code,reason,remedy):reasons.append({'code':code,'reason':reason,'remedy':remedy})
    output={'level':'diagnostic','admissible':False,'policy':POLICY,'blocking_reasons':reasons,'actionable':False,
        'fair_value_validated':None,'fair_value_estimated':None,'range':None,'cases':{},'assumptions':[],
        'sources':[{'url':r['url'],'sha256':r['sha256']} for r in payload.get('source_receipts',[]) if r.get('url','').endswith(('.htm','.html','.pdf')) or '/companyfacts/' in r.get('url','') or 'eodhd.com/api/fundamentals/' in r.get('url','')],
        'evidence_kind':'Observed accounting + explicitly estimated classification, reinvestment and financing; not validated'}
    if assessment['methodology']['framework']!='fcff':
        block('dedicated_method_required','Specialized/cyclical methodology cannot use this operating bridge','Reconcile the dedicated residual-income, normalized-cycle or FFO/NAV inputs');return output
    if len(assessment.get('cases',{}))!=3 or assessment.get('capital_reference') is None:
        block('economic_inputs_incomplete','Three coherent operating cases / native discount inputs unavailable','Resolve the common economic inputs and native capital profile');return output
    if any(r.get('capital_release_requires_evidence') for r in assessment.get('cases',{}).values()):
        block('recovery_cash_release','Contraction/working-capital release needs dedicated support','Provide a sourced recovery scenario rather than automatically releasing capital');return output
    if not assessment['quality'].get('balance_identity_verified'):
        block('balance_identity','Balance identity is not established','Reconcile assets, liabilities, equity and mezzanine claims');return output
    if not assessment.get('identity',{}).get('verified'):
        block('class_rights','Listing and economic class equivalence not established','Reconcile class rights and ordinary/ADR units');return output
    fx=assessment.get('native_fx_to_usd')
    if fx is None:
        block('currency_fx','Native-to-USD FX not evidenced','Provide dated native/USD conversion with original source');return output
    m=(l.get('ttm') or {}).get('metrics',{});b=l['balance']['metrics'];metrics=s.get('metrics') or {}
    v=lambda key:(m.get(key) or {}).get('value')
    mv=lambda key:(metrics.get(key) or {}).get('value')
    revenue,nopat,cfo,capex,sbc=(v(k) for k in ('revenue','nopat','ocf','capex','sbc'))
    if any(x is None for x in (revenue,nopat,cfo,capex,sbc)) or min(revenue,nopat,cfo)<=0 or min(capex,sbc)<0:
        block('cash_generation','Observed NOPAT/CFO/cash CAPEX/SBC insufficient for a capital-needs estimate','Reconcile exact fiscal TTM cash-flow inputs; no SBC=0 assumption');return output
    debt=s.get('identified_debt_and_leases_subtotal');leases=(s.get('finance_leases') or {}).get('value')
    if debt is None or leases is None:
        block('debt_lease_scope','Identified debt/leases cannot be separated without double count','Obtain debt note and lease inclusion/location reconciliation');return output
    other_current,other_noncurrent=mv('other_liabilities_current'),mv('other_liabilities_noncurrent')
    if other_current is None or other_noncurrent is None:
        block('unbounded_obligations','Other liability classes cannot be bounded from original statements','Reconcile other current/noncurrent liabilities and their financing/operating scope');return output
    other_upper=other_current+other_noncurrent
    if s.get('debt_includes_finance_leases') is False and len(s.get('finance_lease_presentation') or {})==2:other_upper-=leases
    if other_upper<0:
        block('claims_scope_inconsistent','Lease/other-liability scope is contradictory','Reconcile component totals');return output
    # Book common equity decomposition bounds unallocated preferred/NCI carrying
    # claims; it is an inference, not a fabricated zero tag or market valuation.
    common_parts=[mv(k) for k in ('common_paid_in_capital','retained_earnings','aoci')]
    parent=(b.get('equity_parent') or {}).get('value');total=(b.get('equity_total') or {}).get('value')
    tolerance=l['balance']['balance_check'].get('tolerance') or 1
    if any(x is None for x in common_parts) or parent is None or total is None or abs(sum(common_parts)-parent)>tolerance or abs(parent-total)>tolerance:
        block('equity_claims','Common/parent/total equity cannot establish the carrying-claim envelope','Reconcile preferred/common capital, NCI and other economic rights');return output
    point=mv('shares_balance');awards=s.get('award_envelope') or {};nonvest=awards.get('nonvested');available=awards.get('available')
    if point is None or point<=0 or not nonvest or not available:
        block('share_inventory','Closing shares and dated nonvested/available award envelope unavailable','Obtain closing common shares and latest award-plan inventory; EPS averages are not point shares');return output
    if any(r.get('value') is None or r['value']<0 for r in (nonvest,available)):
        block('dilution_invalid','Award inventory invalid','Reconcile overlapping award categories');return output
    lease_add=(s.get('finance_lease_additions_ttm') or {}).get('value')
    if lease_add is None and leases==0:lease_add=0. # explicit zero balance, still a disclosed analytical no-new-lease assumption
    if lease_add is None or lease_add<0:
        block('noncash_investment','Noncash finance-lease investment TTM unbounded','Reconcile FY + YTD - prior YTD noncash lease additions');return output
    cash=mv('cash');current=mv('investments_current');restriction=mv('restricted_investments_current')
    noncurrent=mv('investments_noncurrent');restricted_nc=mv('restricted_investments_noncurrent')
    if any(x is None for x in (cash,current,restriction,noncurrent,restricted_nc)) or min(cash,current,restriction,noncurrent,restricted_nc)<0 or restriction>current or restricted_nc>noncurrent:
        block('asset_restrictions','Liquid and noncurrent investment restrictions cannot be bounded','Reconcile cash, investment locations/restrictions; never call mixed cash/investments pure cash');return output
    cp=assessment['capital_cost'];ku=cp['ku'];kd=cp['kd_pre_tax'];ordinary_per_unit=assessment['identity']['ordinary_per_listed_unit']
    # The cash statement already includes WC cash effects. Use it as a disclosed
    # capital-needs proxy instead of inventing missing D&A/ΔNWC. Remove SBC and
    # noncash lease CAPEX; unlever interest and bound nonoperating investment cash
    # income. This is NOT an asserted accounting reconstruction of FCFF.
    tax=assessment['cases']['base']['tax'];interest=v('interest_expense')
    interest_kind='observed_TTM' if interest is not None else 'estimated_identified_debt_times_Kd'
    interest=interest if interest is not None else debt*kd
    cash_income_allowance=(cash+current+noncurrent)*(cp['risk_free']+POLICY['nonoperating_cash_income_spread'])
    cash_fcff_proxy=cfo-sbc-capex-lease_add+interest*(1-tax)-cash_income_allowance
    capital_floor=max(0,nopat-cash_fcff_proxy)/revenue
    inputs={'revenue_ttm':revenue,'nopat_proxy_ttm':nopat,'cfo_ttm':cfo,'cash_capex_ttm':capex,'sbc_retained_as_cost':sbc,
        'noncash_lease_additions_ttm':lease_add,'interest_input':interest,'interest_kind':interest_kind,
        'nonoperating_cash_income_allowance':cash_income_allowance,'cash_fcff_proxy':cash_fcff_proxy,
        'operating_reinvestment_floor_ratio_estimated':capital_floor,'identified_debt_leases':debt,'unassigned_other_claims_upper':other_upper,
        'closing_ordinary_shares':point,'nonvested_awards':nonvest,'available_awards':available,'liquid_current_investments_before_tax':current-restriction,
        'noncurrent_unrestricted_carrying_proxy':noncurrent-restricted_nc}
    output['inputs']=inputs
    output['assumptions']=[
        'Prior issuer historical growth/margin/tax sensitivities retained; they are not consensus probabilities.',
        'Cash-flow-implied investment floor includes WC cash effects and removes SBC/noncash leased CAPEX; interest and investment cash income may be estimated.',
        'Investment intensity converges over ten years to terminal incremental ROIC equal to Ku; no perpetual excess return.',
        'Future borrowing is conditional, NOT committed: up to 2× initial NOPAT, coverage at least 4×; stress credit spread +200bp.',
        'Base excludes noncurrent investment value and additional unassigned claims; low deducts the entire residual other-liability envelope. These are explicit estimates, not reported zeros.',
        'Liquidation tax uses normalized tax on gross liquid investments (conservative proxy); low stresses 35%, high 0%. Tax basis not certified.',
        'Base includes all latest disclosed nonvested awards; low also includes the unused plan reserve. Assumes no intervening plan expansion; EPS averages are not used as current shares.',
        'Book equity decomposition supports an estimated no-additional preferred/NCI carrying claim; economic/legal rights remain unvalidated.',
        'All future SBC remains in operating margins; no free financing or SBC addback. Future borrowing tax shields excluded from EV.']
    elapsed=(date.fromisoformat(assessment['as_of'])-date.fromisoformat(l['balance']['period_end'])).days/365.25
    output['valuation_as_of']=assessment['as_of'];output['financial_closing']=l['balance']['period_end']
    output['timing_policy']='Annual cash flows at fiscal anniversaries: time = year - elapsed since closing. Closing cash/shares retained as anchor; no interim distributions/issuance assumed. Level 3 requires actual roll-forward.'
    funding_failure=False
    for name,original in assessment['cases'].items():
        case=deepcopy(original);rows=case['projection'];margin=case['margin'];tax=case['tax'];g=case['growth_terminal']
        coefficient=(1-margin)*POLICY['operating_cash_days']/365.25
        denominator=margin*(1-tax)/ku-coefficient
        if denominator<=0:
            block('terminal_capital','Terminal reserve consumes more than admissible total operating capital','Review normalized margins, reserve policy and native cost of capital');return output
        terminal_sc=1/denominator;initial_sc=assessment['scenario_policy']['sales_to_capital']
        liquidation_tax=.35 if name=='conservador' else tax if name=='base' else 0.
        liquid=cash+(current-restriction)*(1-liquidation_tax);opening_reserve=revenue*coefficient
        extra_claims=other_upper if name=='conservador' else 0.
        nonoperating_value=(noncurrent-restricted_nc)*(1-tax) if name=='optimista' else 0.
        shares=point+nonvest['value']+(available['value'] if name=='conservador' else 0.)
        if name=='optimista':shares=point
        projected_debt=debt+extra_claims;capacity=max(0,POLICY['debt_capacity_nopat_multiple']*nopat-projected_debt)
        opening_excess=liquid-opening_reserve;cash_balance=liquid;reserve=opening_reserve;issued=0.;feasible=True
        initial_gap=max(0,reserve-cash_balance);first_unfunded=0 if initial_gap>capacity else None
        if initial_gap>capacity:feasible=False
        else:projected_debt+=initial_gap;cash_balance+=initial_gap;issued+=initial_gap
        for index,row in enumerate(rows):
            row['time']=row['year']-elapsed
            next_rev=rows[index+1]['revenue'] if index+1<len(rows) else row['revenue']*(1+g)
            next_nopat=rows[index+1]['nopat'] if index+1<len(rows) else row['nopat']*(1+g)
            target_reserve=next_rev*coefficient;reserve_change=target_reserve-reserve
            fade=index/9;sc=initial_sc+(terminal_sc-initial_sc)*fade
            growth_investment=(next_rev-row['revenue'])/sc
            # At year ten total investment exactly finances next NOPAT at Ku.
            normalized_floor=capital_floor*row['revenue']*(1-fade)+growth_investment*fade
            operating_investment=max(growth_investment,normalized_floor)
            investment=operating_investment+reserve_change;fcff=row['nopat']-investment
            interest_cash=projected_debt*(kd+POLICY['financing_credit_stress']) # no assumed financing tax shield
            cash_balance+=fcff+reserve_change-interest_cash
            borrowing=max(0,target_reserve-cash_balance);remaining=max(0,capacity-issued)
            if borrowing>remaining:
                feasible=False
                if first_unfunded is None:first_unfunded=row['year']
            draw=min(borrowing,remaining);projected_debt+=draw;cash_balance+=draw;issued+=draw
            coverage=(row['nopat']/(1-tax))/interest_cash if interest_cash>0 else None
            if coverage is not None and coverage<POLICY['minimum_interest_coverage']:feasible=False
            row.update(reinvestment=investment,fcff=fcff,sales_to_capital=sc,growth_linked_investment=growth_investment,normalized_investment_floor=normalized_floor,interest=interest_cash,other_operating_reinvestment=operating_investment,operating_reinvestment=operating_investment,operating_cash_change=reserve_change,
                operating_cash_reserve=target_reserve,cash=cash_balance,debt=projected_debt,interest_cash=interest_cash,
                debt_issued=draw,unfunded=max(0,target_reserve-cash_balance),interest_coverage=coverage,
                roiic=(next_nopat-row['nopat'])/investment if investment else None)
            reserve=target_reserve
        pv=discount_fcff(rows,ku,g,rows[-1]['nopat']*(1+g),ku)
        equity=pv['unlevered_ev']+opening_excess+nonoperating_value-debt-extra_claims
        per_share=equity/shares*ordinary_per_unit*fx
        case.update(pv,projection=rows,opening_liquidity=liquid,opening_funding_gap=initial_gap,opening_operating_cash_reserve=opening_reserve,enterprise_value_estimated=pv['unlevered_ev'],enterprise_value_diagnostic=pv['unlevered_ev'],equity_value_estimated=equity,fair_value_estimated=per_share,
            bridge={'enterprise_value':pv['unlevered_ev'],'excess_liquidity':opening_excess,'noncurrent_investments_estimated':nonoperating_value,
                'identified_debt_leases':debt,'other_claims_estimated':extra_claims,'equity_value':equity,'ordinary_shares_estimated':shares,
                'ordinary_per_listed_unit':ordinary_per_unit,'native_to_usd':fx,'fair_value_estimated':per_share},
            funding_feasible_under_policy=feasible,first_unfunded_year=first_unfunded,policy='Level 2 bounded conditional financing; not committed facilities',future_borrowing_conditional=issued,financing_committed=False,actionable=False)
        output['cases'][name]=case;funding_failure|=not feasible
    minimum_ev=min(r['unlevered_ev'] for r in output['cases'].values())
    if minimum_ev<=0 or other_upper/minimum_ev>POLICY['maximum_unassigned_claims_fraction_of_low_ev']:
        block('material_unassigned_claims','Unassigned liability envelope is too large relative to business value','Classify other liabilities before presenting an estimated share value')
    if funding_failure:block('financing_insufficient','At least one scenario exceeds bounded borrowing capacity or coverage','Reconcile capital needs, secure financing or provide a defensible alternative financing scenario')
    prices=[r['fair_value_estimated'] for r in output['cases'].values()]
    if min(prices)<=0:block('equity_exhausted','A scenario exhausts common equity','Use a restructuring/recovery model')
    if reasons:return output
    base=output['cases']['base']['fair_value_estimated'];quote=assessment.get('price') or {};price=quote.get('price_usd')
    output.update(level='estimated',admissible=True,fair_value_estimated=base,range={'currency':'USD','low':min(prices),'base':base,'high':max(prices)},
        margin_of_safety_conditional=1-price/base if assessment.get('quote_usable') and price and base>0 else None,
        upside_conditional=base/price-1 if assessment.get('quote_usable') and price else None,
        uncertainty_claim_fraction=other_upper/minimum_ev,evidence_quality='estimated_bounded_not_validated')
    output['capital_cost_estimated']=None
    if assessment.get('quote_usable') and price:
        market_equity=market_equity_native(price,point,ordinary_per_unit,fx)
        weighted=capital_cost(assessment['capital_reference'],debt,market_equity,assessment['cases']['base']['tax'])
        weighted['method']='Estimated CAPM/WACC on identified carrying debt + finance leases and dated market capitalization. FCFF EV uses Ku and excludes financing tax shields; WACC is not used to fit the price.'
        output['capital_cost_estimated']=weighted
    output['sensitivity']=[]
    baseline=output['cases']['base']
    for shift in (-.01,0,.01):
        rate=ku+shift
        if rate<=baseline['growth_terminal']:continue
        value=discount_fcff(baseline['projection'],rate,baseline['growth_terminal'],baseline['projection'][-1]['nopat']*(1+baseline['growth_terminal']),ku)
        equity=value['unlevered_ev']+baseline['bridge']['excess_liquidity']+baseline['bridge']['noncurrent_investments_estimated']-baseline['bridge']['identified_debt_leases']-baseline['bridge']['other_claims_estimated']
        output['sensitivity'].append({'ku':rate,'fair_value_estimated':equity/baseline['bridge']['ordinary_shares_estimated']*ordinary_per_unit*fx,
            'definition':'Discount-only sensitivity; terminal ROIIC and bridge held fixed'})
    return output
