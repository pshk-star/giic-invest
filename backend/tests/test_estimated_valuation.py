"""Real normalized filing inputs; invariants and adverse cases, no price targets."""
import gzip,json
from pathlib import Path
from copy import deepcopy
import pytest
from app.research.universe_valuation import assess,current_assessment,compact
from app.research.estimated_valuation import POLICY
from datetime import datetime,timezone,timedelta


@pytest.fixture
def inputs():
    root=Path(__file__).resolve().parents[2]
    with gzip.open(Path(__file__).with_name('fixtures')/'msft-official-2026-11-23.json.gz','rt') as f:p=json.load(f)
    capital=json.loads((root/'docs/evidence/economic-inputs/currency-capital-2026-11-23.json').read_text())
    return p,capital


def test_real_estimate_bridge_fcff_terminal_roiic_and_timing(inputs):
    p,capital=inputs;a=assess(p,capital,'2026-11-23');e=a['estimated_valuation']
    assert e['admissible'] and a['valuation_level']=='estimated'
    assert e['fair_value_validated'] is None and not a['actionable'] and not a['methodology_validated']
    assert e['inputs']['noncash_lease_additions_ttm']==24608000000+5192000000-9147000000
    for case in e['cases'].values():
        assert len(case['projection'])==10 and 0<case['projection'][0]['time']<1
        assert case['opening_funding_gap']==max(0,case['opening_operating_cash_reserve']-case['opening_liquidity'])
        cash=case['opening_liquidity']+case['opening_funding_gap']
        for row in case['projection']:
            assert row['fcff']==pytest.approx(row['nopat']-row['reinvestment'])
            assert row['reinvestment']==pytest.approx(row['operating_reinvestment']+row['operating_cash_change'])
            assert row['growth_linked_investment']*row['sales_to_capital']==pytest.approx(row['next_period_sales_change_financed'])
            assert row['interest']==row['interest_cash']
            assert row['cash']==pytest.approx(cash+row['fcff']+row['operating_cash_change']-row['interest_cash']+row['debt_issued'])
            cash=row['cash']
            assert row['unfunded']==0
        assert case['projection'][-1]['roiic']==pytest.approx(a['capital_cost']['ku'])
        b=case['bridge']
        assert b['equity_value']==pytest.approx(b['enterprise_value']+b['excess_liquidity']+b['noncurrent_investments_estimated']-b['identified_debt_leases']-b['other_claims_estimated'])
        assert b['fair_value_estimated']==pytest.approx(b['equity_value']/b['ordinary_shares_estimated']*b['ordinary_per_listed_unit']*b['native_to_usd'])
    low=e['cases']['conservador']
    assert low['projection'][0]['fcff']<0 and low['future_borrowing_conditional']>0
    assert not low['financing_committed'] # hypothesis, not credit agreement


def test_estimate_is_independent_of_market_price(inputs):
    p,capital=inputs;base=assess(p,capital,'2026-11-23')['estimated_valuation']
    p=deepcopy(p);p['quote']['price_usd']*=10
    changed=assess(p,capital,'2026-11-23')['estimated_valuation']
    assert changed['fair_value_estimated']==pytest.approx(base['fair_value_estimated'],rel=1e-14)
    assert changed['margin_of_safety_conditional']!=base['margin_of_safety_conditional']


def test_insufficient_financing_never_becomes_estimate(inputs,monkeypatch):
    p,c=inputs;monkeypatch.setitem(POLICY,'debt_capacity_nopat_multiple',0)
    e=assess(p,c,'2026-11-23')['estimated_valuation']
    assert not e['admissible'] and e['fair_value_estimated'] is None
    assert any(b['code']=='financing_insufficient' for b in e['blocking_reasons'])


@pytest.mark.parametrize('mutation,code',[
    ('liability','unbounded_obligations'),('awards','share_inventory'),('classes','class_rights'),('lease','noncash_investment')])
def test_missing_material_inputs_are_not_invented(inputs,mutation,code):
    p,c=inputs;p=deepcopy(p)
    if mutation=='liability':p['capital_structure']['metrics']['other_liabilities_noncurrent']['value']=None
    if mutation=='awards':p['capital_structure']['award_envelope'].pop('available')
    if mutation=='classes':p['listing_identity']['verified']=False
    if mutation=='lease':p['capital_structure']['finance_lease_additions_ttm']['value']=None
    e=assess(p,c,'2026-11-23')['estimated_valuation']
    assert not e['admissible'] and any(b['code']==code for b in e['blocking_reasons'])


def test_estimate_expiry_cannot_retain_current_share_value_or_mos(inputs):
    p,c=inputs;a=assess(p,c,'2026-11-23');now=datetime(2026,11,23,tzinfo=timezone.utc)
    for state,published in [('running',now),('completed',now-timedelta(hours=97))]:
        expired=current_assessment(compact(a),state,published,now)
        assert not expired['estimated_valuation']['admissible']
        assert expired['estimated_valuation']['fair_value_estimated'] is None
        assert expired['estimated_valuation']['margin_of_safety_conditional'] is None
