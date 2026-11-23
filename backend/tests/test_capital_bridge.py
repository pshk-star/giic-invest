"""Counterexamples for evidence scope, lease overlap, dilution and native curves."""
from copy import deepcopy
import math
import pytest
from app.research.capital_structure import observation,combine,debt_and_leases,diluted_shares,filing_facts,cash_adjustment,investment_adjustment
from app.research.currency_capital import select_currency,ecb_profile,native_fx,market_equity_native


def row(value,**extra):
    return {'value':value,'concept':'us-gaap:FinanceLeaseLiability','period_start':None,
        'period_end':'2026-09-30','unit':'USD','dimensions':{},'row_label':'',**extra}


def test_reused_lease_tag_needs_presented_total_not_first_or_last():
    rows=[row(5,row_label='Current'),row(66,row_label='Noncurrent'),row(71,row_label='Total finance lease liabilities')]
    assert observation(rows,['FinanceLeaseLiability'],'2026-09-30','USD',total=True)['value']==71
    assert observation(rows[:2],['FinanceLeaseLiability'],'2026-09-30','USD',total=True)['value'] is None
    assert observation(rows+[row(72,row_label='Total')],['FinanceLeaseLiability'],'2026-09-30','USD',total=True)['status']=='conflicting'


@pytest.mark.parametrize('change',[{'dimensions':{'axis':'component'}},{'period_end':'2026-06-30'},{'unit':'EUR'},{'period_start':'2026-01-01'}])
def test_subtotals_currency_dates_and_durations_cannot_supply_closing_debt(change):
    assert observation([row(100,**change)],['FinanceLeaseLiability'],'2026-09-30','USD',total=True)['value'] is None


def test_lease_debt_overlap_and_missing_are_not_zero():
    assert debt_and_leases(100,20,debt_includes_leases=True)==100
    assert debt_and_leases(100,20,debt_includes_leases=False)==120
    assert debt_and_leases(100,None,debt_includes_leases=False) is None
    assert debt_and_leases(100,20,debt_includes_leases=None) is None
    with pytest.raises(ValueError):debt_and_leases(10,20,debt_includes_leases=True)
    assert combine({'a':{'value':1},'b':{'value':None}},'debt','USD','2026-09-30')['value'] is None


def test_current_dilution_treasury_stock_not_historical_eps_average():
    d=diluted_shares(100,5,[{'count':10,'strike':50},{'count':10,'strike':150}],100)
    assert d['diluted_point_shares']==110
    assert d['incremental_claims']==10
    assert diluted_shares(100,0,[],100)['diluted_point_shares']==100
    with pytest.raises(ValueError):diluted_shares(100,None,[],100)


def test_cash_restrictions_are_removed_only_from_the_scope_that_contains_them():
    assert cash_adjustment(110,20,10,cash_includes_restricted=True)['excess_cash']==80
    assert cash_adjustment(100,20,10,cash_includes_restricted=False)['excess_cash']==80
    assert cash_adjustment(100,20,None,cash_includes_restricted=False) is None
    assert cash_adjustment(10,20,0,cash_includes_restricted=False)['operating_cash_shortfall']==10


def test_investment_equity_method_book_values_and_duplicate_assets_are_not_fair_values():
    a={'id':'current','value':100,'restricted':False,'nonoperating':True,'valuation_basis':'quoted_fair_value'}
    assert investment_adjustment([a],tax_on_disposal=10)['investments_net_tax']==90
    assert investment_adjustment([{**a,'valuation_basis':'book_equity_method'}],tax_on_disposal=10) is None
    assert investment_adjustment([a],tax_on_disposal=None) is None
    with pytest.raises(ValueError):investment_adjustment([a,a],tax_on_disposal=0)


def test_currency_selection_never_falls_back_to_usd_and_checks_identity():
    usd={'currency':'USD','risk_free':{'value':.05}}
    assert select_currency(usd,'TWD')['unavailable']
    assert select_currency(usd,'USD')==usd
    with pytest.raises(ValueError):select_currency({'currency_profiles':{'EUR':usd}},'EUR')


def test_wacc_equity_currency_adr_and_fx_are_applied_once():
    assert market_equity_native(3,100,5,.03)==pytest.approx(2000)
    # Same enterprise represented with a different ADR unit has identical equity.
    assert market_equity_native(.6,100,1,.03)==pytest.approx(2000)
    sha='a'*64
    p={'financial_ledger':{'currency':'TWD'},'source_receipts':[{'sha256':sha}],
       'fx_observation':{'base_currency':'TWD','quote_currency':'USD','value':.03,'date':'2026-11-20',
                         'source_url':'https://official.example/fx','source_sha256':sha}}
    assert native_fx(p,'2026-11-23')==.03
    p['fx_observation']['base_currency']='USD'
    assert native_fx(p,'2026-11-23') is None
    p['fx_observation']['base_currency']='TWD';p['fx_observation']['date']='2026-10-20'
    assert native_fx(p,'2026-11-23') is None


def test_ecb_continuous_percent_converts_once_and_rejects_stale_units():
    text='CURRENCY,UNIT,DATA_TYPE_FM,FREQ,TIME_PERIOD,OBS_VALUE\nEUR,PCPA,SR_10Y,B,2026-11-20,3.5\n'
    base={'currency':'USD','sources':{},'risk_free':{'value':.05}}
    p=ecb_profile(base,text.encode(),{'url':'https://data-api.ecb.europa.eu'},'2026-11-23')
    assert p['risk_free']['value']==pytest.approx(math.expm1(.035))
    assert base['risk_free']['value']==.05 and p['currency']=='EUR'
    for bad in [text.replace('EUR,','USD,'),text.replace('PCPA','USD'),text.replace('2026-11-20','2026-10-20')]:
        with pytest.raises(ValueError):ecb_profile(base,bad.encode(),{},'2026-11-23')


def test_original_context_cik_and_scaling_are_required():
    raw=b'''<xbrli:context id="c"><xbrli:entity><xbrli:identifier>123</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period></xbrli:context><xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit><ix:nonFraction name="us-gaap:FinanceLeaseLiability" contextRef="c" unitRef="u" scale="6">71</ix:nonFraction>'''
    assert filing_facts(raw,'https://sec.gov/a.htm',123,'2026-11-23')[0]['value']==71e6
    assert filing_facts(raw,'https://sec.gov/a.htm',999,'2026-11-23')==[]
    assert filing_facts(raw,'https://sec.gov/a.htm',123,'2026-08-31')==[]


def test_typed_statement_location_is_evidence_not_a_consolidated_total():
    raw=b'''<xbrli:context id="c"><xbrli:entity><xbrli:identifier>123</xbrli:identifier><xbrli:segment><xbrldi:typedMember dimension="us-gaap:StatementOfFinancialPositionLocationBalanceAxis"><us-gaap:QName.domain>us-gaap:OtherLiabilitiesCurrent</us-gaap:QName.domain></xbrldi:typedMember></xbrli:segment></xbrli:entity><xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period></xbrli:context><xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit><ix:nonFraction name="us-gaap:FinanceLeaseLiability" contextRef="c" unitRef="u" scale="6">5</ix:nonFraction>'''
    facts=filing_facts(raw,'https://sec.gov/a.htm',123,'2026-11-23')
    assert facts[0]['financial_statement_location']=='us-gaap:OtherLiabilitiesCurrent'
    assert facts[0]['value']==5e6
    assert observation(facts,['FinanceLeaseLiability'],'2026-09-30','USD',total=True)['value'] is None
    # Unsupported typed dimensions never enter the financial inventory.
    assert filing_facts(raw.replace(b'StatementOfFinancialPositionLocationBalanceAxis',b'CounterpartyAxis'),'https://sec.gov/a.htm',123,'2026-11-23')==[]
