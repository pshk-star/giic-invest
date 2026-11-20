"""Financial regressions from original NVDA 10-K rows; no target price fixture."""
from datetime import date
from pathlib import Path
import pytest
from app.research.filing_sources import filing_observations
from app.research.statement_sources import pick, pdf_observations
from app.research.economic_case import disclosure_evidence, guidance_evidence

SOURCE='https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm'
FIXTURE=Path(__file__).parent/'fixtures/ledger/nvda-cfo-ix.html'

def parse(content):
    return filing_observations(content,cik=1045810,ccy='USD',url=SOURCE,
        accession='0001045810-26-000021',filed='2026-02-25',form='10-K',cutoff=date(2026,11,20))

def test_original_cfo_signs_preserve_asset_increases_and_investment_gain_reversals():
    rows=parse(FIXTURE.read_bytes())
    expected={'cf_receivables':-15399e6,'cf_inventory':-11324e6,
              'cf_other_assets':577e6,'cf_equity_gains':-8918e6,
              'cf_deferred_tax':-1424e6,'cf_other_adjustments':-287e6,
              'cf_payables':3096e6,'cf_accrued':5257e6,'cf_other_liabilities':1844e6}
    for key, value in expected.items():
        o=pick(rows,key,start='2025-01-27',end='2026-01-25')
        assert o is not None and o['value']==value
        assert o['source']['url']==SOURCE and len(o['source']['sha256'])==64

def test_missing_asset_fact_cannot_be_replaced_by_another_year_or_zero():
    content=FIXTURE.read_text().replace('name="us-gaap:IncreaseDecreaseInAccountsReceivable"','name="other:Unknown"')
    assert pick(parse(content.encode()),'cf_receivables',start='2025-01-27',end='2026-01-25') is None

def test_finance_lease_cost_disclosure_is_not_a_zero_liability_observation():
    content=b'<p>Short-term, variable, and finance lease costs were not significant.</p>'
    notes=disclosure_evidence(content,SOURCE,'2026-07-26','2026-08-26')
    assert notes[0]['topic']=='leases' and notes[0]['period_end']=='2026-07-26'
    assert 'value' not in notes[0]  # no conversion of qualitative materiality to a monetary zero
    assert parse(content)==[]

def test_dimensioned_or_wrong_currency_cashflows_are_not_consolidated_dollars():
    content=FIXTURE.read_text().replace('iso4217:USD','iso4217:EUR')
    assert not any(o['metric']=='cf_receivables' for o in parse(content.encode()))

@pytest.mark.parametrize('missing_equity_row',[False,True])
def test_original_nvda_balance_current_investments_require_both_distinct_rows(tmp_path,monkeypatch,missing_equity_row):
    text=(FIXTURE.parent/'nvda.txt').read_text()
    if missing_equity_row:
        text=text.replace('Marketable equity securities','Unknown other securities')
    monkeypatch.setattr('app.research.statement_sources.pdf_pages',lambda _:text.split('\f'))
    path=tmp_path/'original.pdf';path.write_bytes(b'parser test transport, original table text fixture')
    rows=pdf_observations(path,'nvidia','https://nvidianews.nvidia.com/', '2026-11-20')
    total=pick(rows,'investments_current',end='2026-10-25',instant=True)
    if missing_equity_row:
        assert total is None  # debt securities cannot masquerade as the complete total
    else:
        assert total['value']==(24423+44219)*1e6
        assert pick(rows,'investments_nonmarketable',end='2026-10-25',instant=True)['value']==65528e6

def test_guidance_is_near_term_management_expectation_not_a_realized_flow():
    text=(FIXTURE.parent/'nvda-outlook.txt').read_text()
    g=guidance_evidence(text,'https://nvidianews.nvidia.com/','a'*64,'2026-11-20')
    assert g['status']=='management_guidance_not_realized'
    assert g['quarter_revenue_low']==pytest.approx(126.1e9)
    assert g['quarter_revenue_high']==pytest.approx(133.9e9)
    assert g['quarter_ebit_arithmetic_low']==pytest.approx(126.1e9*.71-11e9)
    assert g['fiscal_year_tax_low']==.16 and g['fiscal_year_tax_high']==.18
    assert guidance_evidence(text.replace('Revenue is expected to be','Unavailable sales outlook'),'', '', '2026-11-20') is None
