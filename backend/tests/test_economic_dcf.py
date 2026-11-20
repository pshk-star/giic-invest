"""Economic invariants, financing failures and sensitivities over sourced NVDA inputs."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from app.research.economic_dcf import simulate, build_scenarios, default_policy, SCENARIOS, capital_cost, CALCULATOR_VERSION

ROOT=Path(__file__).resolve().parents[2]
@pytest.fixture
def inputs():
    ledger=json.loads((Path(__file__).parent/'fixtures/ledger/nvda-economic-drivers.json').read_text())
    profile=json.loads((ROOT/'docs/evidence/economic-inputs/nvda-capital-2026-11-20.json').read_text())
    return ledger,profile

def test_operating_identity_and_terminal_economics_without_inherited_roiic(inputs):
    l,p=inputs;r=simulate(l,p,SCENARIOS['base'],default_policy(l))
    assert r['capital']['wacc']==pytest.approx(.11642503610147581)
    assert r['ku']==pytest.approx(.11655)
    assert capital_cost(p,0,1,.17)['wacc']==pytest.approx(r['ku'])
    assert r['terminal_roiic']==r['ku']
    assert r['terminal_pv']==pytest.approx(r['projection'][-1]['nopat']*1.025/r['ku']/(1+r['ku'])**r['projection'][-1]['time'])
    assert r['terminal_reinvestment']/ (r['terminal_fcff']+r['terminal_reinvestment'])==pytest.approx(.025/r['ku'])
    for row in r['projection']:
        assert row['fcff']==pytest.approx(row['nopat']-row['reinvestment'])
        assert row['cash']==pytest.approx(row['cash_open']+row['fcff']+row['operating_cash_change']-row['interest']+row['tax_shield']+row['debt_issued']+row['equity_issued']-row['payout'])
        assert row['debt']==row['debt_open']+row['debt_issued']
    assert r['anchor']['fy2027_revenue']==(293681+130000)*1e6
    assert r['projection'][0]['duration']==pytest.approx(72/365.25)
    assert r['validated_fair_value'] is None and r['actionable'] is False

def stressed(l,p,**policy_changes):
    s=deepcopy(SCENARIOS['base']);s['growth'][0]=.5;s['roiic_override']=.15
    policy=default_policy(l);policy.update(policy_changes)
    return simulate(l,p,s,policy)

def test_high_growth_low_roiic_has_explicit_deficits_not_recalibrated(inputs):
    l,p=inputs;r=stressed(l,p)
    assert r['projection'][0]['reinvestment']>r['projection'][0]['nopat']
    assert r['projection'][0]['fcff']<0
    assert not r['funding_feasible_under_policy']
    assert r['first_unfunded_year']==0
    assert not r['conditional_range_eligible']
    assert all(not row['feasible_so_far'] for row in r['projection'][2:])
    assert r['scenario']['roiic_override']==.15

def test_equity_financing_dilutes_but_does_not_create_enterprise_value(inputs):
    l,p=inputs;failed=stressed(l,p);funded=stressed(l,p,equity_capacity=1e12)
    assert funded['funding_feasible_under_policy']
    assert funded['equity_issued_total']>0
    assert funded['projection'][-1]['shares']>l['shares']['outstanding']['value']
    assert funded['projection'][-1]['dilution']>0
    assert funded['unlevered_ev']==failed['unlevered_ev']
    assert funded['enterprise_value_diagnostic']==failed['enterprise_value_diagnostic']
    cheaper=stressed(l,p,equity_capacity=1e12,issue_price_usd=50.)
    assert cheaper['projection'][-1]['shares']>funded['projection'][-1]['shares']

def test_debt_capacity_is_finite_and_affects_interest_beta_and_cost(inputs):
    l,p=inputs;r=stressed(l,p,debt_capacity=5e10)
    assert r['debt_issued_total']<=5e10
    assert not r['funding_feasible_under_policy']
    assert r['projection'][1]['interest']>r['capital']['kd_pre_tax']*l['balance']['metrics']['financial_debt']['value']
    assert r['projection'][1]['levered_beta']>r['capital']['levered_beta']
    assert r['projection'][1]['wacc']!=r['capital']['wacc']

@pytest.mark.parametrize('mutation',['currency','future','perpetuity','nan','negative_capacity','terminal_jump'])
def test_inconsistent_capital_or_financing_never_returns_a_range(inputs,mutation):
    l,p=inputs;s=deepcopy(SCENARIOS['base']);policy=default_policy(l)
    if mutation=='currency':p['currency']='EUR'
    if mutation=='future':p['erp']['date']='2027-01-01'
    if mutation=='perpetuity':p['risk_free']['value']=.001;p['erp']['value']=.001
    if mutation=='nan':p['asset_beta']['value']=float('nan')
    if mutation=='negative_capacity':policy['equity_capacity']=-1
    if mutation=='terminal_jump':s['growth'][-1]=.15
    with pytest.raises(ValueError):simulate(l,p,s,policy)

def test_higher_discount_and_reinvestment_reduce_operating_value_not_fit_price(inputs):
    l,p=inputs;a=simulate(l,p,SCENARIOS['base'],default_policy(l));p2=deepcopy(p);p2['asset_beta']['value']=1.8
    b=simulate(l,p2,SCENARIOS['base'],default_policy(l))
    s=deepcopy(SCENARIOS['base']);s['sales_to_capital']=2
    c=simulate(l,p,s,default_policy(l))
    assert b['unlevered_ev']<a['unlevered_ev'] and c['unlevered_ev']<a['unlevered_ev']
    l['valuation']['wacc']['quote']['price_usd']*=2
    assert simulate(l,p,SCENARIOS['base'],default_policy(l))['unlevered_ev']==a['unlevered_ev']

def test_sourced_profile_and_three_result_levels_are_separate(inputs):
    l,p=inputs;r=build_scenarios(l,p)
    assert len(r['sensitivity'])==9
    assert len(r['value_drivers'])==6
    assert r['calculator_version']==CALCULATOR_VERSION
    assert r['conditional_enterprise_value_range']['low']<r['conditional_enterprise_value_range']['high']
    assert r['validated_fair_value'] is None and r['actionable'] is False
    assert p['risk_free']['date']=='2026-11-19' and p['erp']['date']=='2026-11-01'
    assert p['asset_beta']['value']==1.5 and p['asset_beta']['kind']=='third_party_estimate'
    assert all(len(s['sha256'])==64 for s in p['sources'].values())


def test_explicit_investment_pays_next_period_growth_consistently_with_terminal(inputs):
    l,p=inputs;r=simulate(l,p,SCENARIOS['base'],default_policy(l))
    for row in r['projection'][1:]:
        assert row['reinvestment']==pytest.approx(row['next_period_sales_change_financed']/row['sales_to_capital'])
        assert row['roiic']==pytest.approx(row['next_period_nopat_change_financed']/row['reinvestment'])
    last=r['projection'][-1];g=SCENARIOS['base']['terminal_growth'];ku=r['ku']
    assert last['reinvestment']==pytest.approx(last['nopat']*g/ku)
    assert last['roiic']==pytest.approx(ku)
    # Year-10 investment offsets the apparent growth uplift in terminal value.
    tv=r['terminal_pv']*(1+ku)**last['time']
    assert last['fcff']+tv==pytest.approx(last['nopat']+last['nopat']/ku)


def test_operating_cash_reserve_is_counted_once_as_part_of_total_reinvestment(inputs):
    l,p=inputs;r=simulate(l,p,SCENARIOS['base'],default_policy(l))
    for row in r['projection']:
        assert row['reinvestment']==pytest.approx(row['other_operating_reinvestment']+row['operating_cash_change'])
        assert row['cash']-row['cash_open']==pytest.approx(row['nopat']-row['other_operating_reinvestment']-row['interest']+row['tax_shield']+row['debt_issued']+row['equity_issued']-row['payout'])
