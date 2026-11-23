"""Financial selection, dimensional invariants and failure gates, not target-price fixtures."""
from copy import deepcopy
from datetime import date,datetime,timezone,timedelta
import json
import pytest
from app.research.method_registry import select_method,industry_for_sic
from app.research.listing_identity import listing_identity
from app.research.valuation_math import equity_bridge,residual_income,nav
from app.research.universe_valuation import current_assessment,compact,_admit_equity_bridge
from app.research.statement_sources import sec_observations,pick
from app.research.company_research import reporting_currency

@pytest.mark.parametrize('sic,method',[(6021,'residual_income'),(6311,'residual_income'),(6798,'ffo_nav'),(7372,'fcff'),(1311,'normalized_fcff'),(None,'not_valuable'),(6722,'not_valuable')])
def test_method_is_driven_by_official_economics_not_ticker(sic,method):
    assert select_method({'sic':sic,'name':'Previously unknown issuer'})['framework']==method

def test_losses_require_recovery_not_absolute_nopat_or_market_fitting():
    assert select_method({'sic':3674},{'ttm':{'metrics':{'nopat':{'value':-100}}}})['recovery_required']

def title(text):return ('<ix:nonNumeric name="dei:Security12bTitle">'+text+'</ix:nonNumeric>').encode()

def test_listing_basis_is_documented_not_inferred_from_currency():
    a=listing_identity(title('American Depositary Shares, each representing five ordinary shares'),'https://sec.gov/report',['NEW'])
    assert a['verified'] and a['ordinary_per_listed_unit']==5
    assert listing_identity(title('Ordinary shares, EUR 0.09 par'),'https://sec.gov/report',['NEW'])['ordinary_per_listed_unit']==1
    assert listing_identity(title('American Depositary Shares'),'https://sec.gov/report',['NEW'])['ordinary_per_listed_unit'] is None
    assert not listing_identity(title('Class A Common Stock'),'https://sec.gov/report',['NEW.A','NEW.B'])['verified']

def test_equity_bridge_uses_ordinary_shares_adr_and_fx_exactly_once():
    params=dict(excess_cash=100,investments_net_tax=50,debt=200,incremental_leases=10,minorities=20,other_claims=0,
        ordinary_shares=100,ordinary_per_unit=5,fx_to_usd=.03)
    r=equity_bridge(1000,**params)
    assert r['equity_value']==920 and r['per_listed_unit_usd']==pytest.approx(1.38)
    missing=equity_bridge(1000,**{**params,'other_claims':None})
    assert missing['equity_value'] is None and missing['missing']==['other_claims']

def test_banks_use_common_book_and_excess_income_not_industrial_debt():
    r=residual_income(100,[.1]*10,.1,.5,.1)
    assert r['equity_value_diagnostic']==100
    assert all(p['residual_income']==0 for p in r['projection'])
    assert residual_income(100,[.15]*10,.1,.5,.1)['equity_value_diagnostic']>100
    with pytest.raises(ValueError):residual_income(100,[.15]*10,.1,.5,.15)
    with pytest.raises(ValueError):nav(None,20,0,0)

def test_preferred_book_value_is_not_par_value_or_zero():
    row={'end':'2026-09-30','val':1,'filed':'2026-11-01','form':'10-Q','accn':'0000000001-26-000001'}
    facts={'cik':1,'facts':{'us-gaap':{'PreferredStockValue':{'units':{'USD':[row]}},
        'PreferredStockIncludingAdditionalPaidInCapital':{'units':{'USD':[{**row,'val':30}]}}}}}
    assert pick(sec_observations(facts,'USD',date(2026,11,23)),'preferred_equity',instant=True)['value']==30
    del facts['facts']['us-gaap']['PreferredStockIncludingAdditionalPaidInCapital']
    assert pick(sec_observations(facts,'USD',date(2026,11,23)),'preferred_equity',instant=True) is None

def test_stale_or_updating_research_cannot_keep_a_current_range_or_mos():
    a={'status':'conditional_enterprise_value','as_of':'2026-11-23','quality':{'balance_date':'2026-09-30'},
        'conditional_range':{'low':1,'high':2},'per_share_range':{'low':1,'high':2},'margin_of_safety_conditional':.2,
        'price':{'price_usd':1,'as_of':'2026-11-23'},'blocking_reasons':[],
        'capital_dates':{'risk_free':'2026-11-20'}}
    now=datetime(2026,11,23,tzinfo=timezone.utc)
    for state,pub in [('completed',now-timedelta(hours=97)),('running',now)]:
        r=current_assessment(deepcopy(a),state,pub,now)
        assert r['conditional_range'] is None and r['margin_of_safety_conditional'] is None
    assert current_assessment(a,'completed',now,now)['conditional_range'] is not None
    assert compact(a)['capital_dates']==a['capital_dates']

def test_unknown_sector_cannot_borrow_nvidia_beta():
    assert industry_for_sic(9999) is None
    assert industry_for_sic(7372)!='Semiconductor'

@pytest.mark.parametrize('growth,intensity',[(.15,.1),(-.1,2.)])
def test_common_operating_model_preserves_financial_stress(growth,intensity):
    from app.research.universe_valuation import _operating
    metric=lambda x:{'value':x}
    history=[]
    for year in range(2022,2026):
        revenue=100*(1+growth)**(year-2022)
        history.append({'end':f'{year}-12-31','metrics':{k:metric(v) for k,v in
            {'revenue':revenue,'ebit':revenue*.2,'pretax':revenue*.2,'tax':revenue*.04,'reinvestment':None}.items()}})
    ledger={'annual_history':history,'currency':'USD','ttm':{'metrics':{'revenue':metric(200)}},
        'balance':{'metrics':{'cash':metric(0),'financial_debt':metric(100)},'debt_scope':'total_reported'},
        'shares':{'outstanding':{'value':10}}}
    profile={'risk_free':{'value':.04},'erp':{'value':.05},'asset_beta':{'value':1},'credit_spread':{'value':.01}}
    out={'blocking_reasons':[],'risks':[],'methodology':{'normalization_required':False},'price':None,
        'quote_usable':False,'identity':{'verified':False},'cases':{},'sensitivity':[],'conditional_range':None}
    _operating(out,ledger,profile,{'sales_to_capital':intensity})
    assert len(out['cases'])==3 and out['conditional_range'] is None
    for case in out['cases'].values():
        assert case['growth_initial']==pytest.approx(growth,abs=.001)
        assert not case['funding_feasible_under_policy']
        for row in case['projection']:
            assert row['fcff']==pytest.approx(row['nopat']-row['reinvestment'])
            assert row['reinvestment']*row['sales_to_capital']==pytest.approx(row['next_period_sales_change_financed'])
    if growth>0:
        assert out['cases']['base']['projection'][0]['fcff']<0
        assert out['cases']['base']['first_unfunded_year']==0
    else:
        assert out['cases']['base']['capital_release_requires_evidence']

def test_cached_erp_and_future_publication_are_rejected():
    now=datetime(2026,11,23,tzinfo=timezone.utc)
    a={'conditional_range':{'low':1,'high':2},'blocking_reasons':[],
        'capital_dates':{'risk_free':'2026-11-23','erp':'2026-10-01'}}
    assert current_assessment(a,'completed',now,now)['conditional_range'] is None
    a['capital_dates']['erp']='2026-11-01'
    assert current_assessment(a,'completed',now+timedelta(seconds=1),now)['conditional_range'] is None

def test_specific_primary_currency_wins_over_dual_convenience_translation():
    row={'end':'2026-09-30','filed':'2026-11-01','val':100}
    facts={'facts':{'ifrs-full':{'Assets':{'units':{'TWD':[row],'USD':[row]}},
        'Revenue':{'units':{'TWD':[row],'USD':[row]}},'RevenueFromContractsWithCustomers':{'units':{'TWD':[row]}}}}}
    evidence=reporting_currency(facts,'2026-11-23',True)
    assert evidence['currency']=='TWD' and evidence['concept']=='ifrs-full:RevenueFromContractsWithCustomers'
    facts['facts']['ifrs-full']['RevenueFromContractsWithCustomers']['units']['USD']=[row]
    with pytest.raises(ValueError,match='Multiple'):reporting_currency(facts,'2026-11-23')

def test_currency_detection_does_not_select_an_old_concept_over_latest_balance():
    facts={'facts':{'us-gaap':{'Assets':{'units':{'USD':[{'end':'2026-09-30','filed':'2026-11-01'}]}},
        'RevenueFromContractWithCustomerExcludingAssessedTax':{'units':{'EUR':[{'end':'2025-12-31','filed':'2026-02-01'}]}}}}}
    assert reporting_currency(facts,'2026-11-23')=='USD'

def test_conditional_share_range_requires_every_evidenced_economic_adjustment():
    sha='a'*64;end='2026-09-30'
    a={'conditional_range':{'kind':'enterprise_value','low':1000,'high':2000},'as_of':'2026-11-23',
        'identity':{'verified':True,'ordinary_per_listed_unit':5},'bridge':{'pending':['missing']},
        'per_share_range':None,'quote_usable':True,'price':{'price_usd':1},'fair_value_validated':None,'actionable':False,
        'bridge_analysis':{'steps':{'base':{'enterprise_value':1000}}}}
    values={'excess_cash':100,'investments_net_tax':50,'debt':200,'incremental_leases':10,'minorities':20,'other_claims':0}
    adjustments={k:{'value':v,'currency':'TWD','period_end':end,'source_url':'https://issuer.example/original',
        'source_sha256':sha,'classification':'documented_economic_adjustment'} for k,v in values.items()}
    adjustments['fx_to_usd']={'value':.03,'date':'2026-11-20','source_sha256':sha}
    p={'financial_ledger':{'currency':'TWD','balance':{'period_end':end},'shares':{'outstanding':{'value':100,'period_end':end}}},
        'equity_adjustments':adjustments,'source_receipts':[{'sha256':sha}],
        'fx_observation':{'base_currency':'TWD','quote_currency':'USD','value':.03,'date':'2026-11-20',
            'source_url':'https://issuer.example/fx','source_sha256':sha},
        'dilution_inventory':{'scope':'complete_outstanding_awards','unit':'ordinary_shares','period_end':end,
            'source_url':'https://issuer.example/original','source_sha256':sha,'rsus':0,'options':[],
            'settlement_price':100,'settlement_currency':'TWD','settlement_date':'2026-11-20'}}
    result=deepcopy(a);_admit_equity_bridge(result,p)
    assert result['per_share_range']['low']==pytest.approx(1.38)
    assert result['bridge_analysis']['admissible'] and result['bridge_analysis']['steps']['base']['fair_value_per_share']==pytest.approx(1.38)
    assert result['margin_of_safety_conditional']==pytest.approx(1-1/1.38)
    assert result['fair_value_validated'] is None and not result['actionable']
    no_awards=deepcopy(p);del no_awards['dilution_inventory']
    result=deepcopy(a);_admit_equity_bridge(result,no_awards);assert result['per_share_range'] is None
    for key in values:
        missing=deepcopy(p);del missing['equity_adjustments'][key]
        blocked=deepcopy(a);_admit_equity_bridge(blocked,missing)
        assert blocked['per_share_range'] is None
    stale=deepcopy(p);stale['financial_ledger']['shares']['outstanding']['period_end']='2026-06-30'
    result=deepcopy(a);_admit_equity_bridge(result,stale);assert result['per_share_range'] is None
    later=deepcopy(p);later['financial_ledger']['shares']['outstanding']['period_end']='2026-10-15'
    result=deepcopy(a);_admit_equity_bridge(result,later);assert result['per_share_range'] is None
