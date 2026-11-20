"""Reproduce NVDA arithmetic from official original files, without API mocks or target FV.

Run with PYTHONPATH=backend python scripts/verify_nvda_economic_case.py
--source-dir <originals> --quotes <archived quote JSON> --output <evidence JSON>.
No writes to any database or production service. Source hashes included in receipt.
"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
from app.research.statement_sources import sec_observations, pdf_observations, pdf_pages
from app.research.filing_sources import filing_observations
from app.research.financial_ledger import build_financial_ledger
from app.research.economic_case import economic_case, disclosure_evidence, guidance_evidence

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--source-dir',required=True)
p.add_argument('--quotes',required=True)
p.add_argument('--output',required=True)
a=p.parse_args()
base=Path(a.source_dir)
cutoff=date(2026,11,20)
facts=json.loads((base/'NVDA.json').read_bytes())
obs=sec_observations(facts,'USD',cutoff)
for o in obs:o['source']['sha256']=hashlib.sha256((base/'NVDA.json').read_bytes()).hexdigest()
url='https://nvidianews.nvidia.com/_gallery/download_pdf/6afcc55b3d633299c104d103/'
obs+=pdf_observations(base/'NVDA-news.pdf','nvidia',url,cutoff.isoformat(),fiscal_history=obs)
f=json.loads((base/'NVDA-submissions.json').read_bytes())['filings']['recent']
disclosures=[]
for form,name in [('10-Q','NVDA-filing.html'),('10-K','NVDA-annual-filing.html')]:
 i=next(i for i,x in enumerate(f['form']) if x==form and f['filingDate'][i]<=cutoff.isoformat())
 url='https://www.sec.gov/Archives/edgar/data/1045810/'+f['accessionNumber'][i].replace('-','')+'/'+f['primaryDocument'][i]
 content=(base/name).read_bytes()
 parsed=filing_observations(content,cik=1045810,ccy='USD',url=url,accession=f['accessionNumber'][i],filed=f['filingDate'][i],form=form,cutoff=cutoff)
 obs+=parsed
 disclosures+=disclosure_evidence(content,url,f['reportDate'][i],f['filingDate'][i])
q=json.loads(Path(a.quotes).read_text())['resultados']['NVDA']
ledger=build_financial_ledger('NVDA',obs,'USD',as_of=cutoff.isoformat(),quote={'price_usd':q['precio'],'as_of':q['precio_fecha']},adr_ratio=1)
guidance=guidance_evidence('\n'.join(pdf_pages(base/'NVDA-news.pdf')),'https://nvidianews.nvidia.com/_gallery/download_pdf/6afcc55b3d633299c104d103/',hashlib.sha256((base/'NVDA-news.pdf').read_bytes()).hexdigest(),cutoff.isoformat())
assert guidance is not None and guidance['quarter_revenue_center']==130e9
assert guidance['fiscal_year_tax_low']==.16 and guidance['fiscal_year_tax_high']==.18
case=economic_case(ledger,disclosures,guidance)
b=ledger['balance']['metrics']
# Independently checked face-balance rows, USD millions. Components are not double-counted.
assert b['investments_current']['value']==(24423+44219)*1e6
assert b['investments_nonmarketable']['value']==65528*1e6
assert b['ic']['value']==(266666+32371-29089-68642)*1e6
assert b['nwc_proxy']['value']==(221994-29089-68642-54361+0)*1e6
assert b['financial_debt']['value']==32371e6
assert b['leases_finance']['value'] is None and b['nci']['value'] is None
recon={x['period_type']:x for x in case['reconciliations']}
assert recon['latest_reported']['cfo_reconstructed']==122675e6
assert recon['ttm']['cfo_reconstructed']==158863e6
assert all(x['cfo_residual']==0 for x in recon.values())
assert all(r is not None and abs(r)<.001 for x in recon.values() for r in x['identity_residuals'].values())
assert recon['latest_reported']['balance_proxy_minus_cashflow_investment']==-8740e6
assert recon['ttm']['balance_proxy_minus_cashflow_investment']==-11988e6
assert all(not x['same_period_as_balance'] for x in case['disclosures'])
assert case['validated_fair_value'] is None and not case['actionable']
assert ledger['valuation']['fair_value_per_listed_unit_usd'] is None
assert case['funding_timeline'][0]['roiic']<case['funding_timeline'][0]['growth']
assert case['funding_timeline'][0]['fcff']<0
assert case['funding_timeline'][0]['minimum_roiic_for_nonnegative_fcff']==case['funding_timeline'][0]['growth']
receipt={'as_of':cutoff.isoformat(),'case':case,'diagnostic_ev':ledger['valuation']['enterprise_value'],
 'source_hashes':{name:hashlib.sha256((base/name).read_bytes()).hexdigest() for name in ['NVDA.json','NVDA-news.pdf','NVDA-submissions.json','NVDA-filing.html','NVDA-annual-filing.html']},
 'arithmetic_verified':True,'professional_fair_value_validated':False,'production_tested':False}
Path(a.output).write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
print('NVDA: current and TTM CFO reconciled; investment scope corrected; missing claims and economic validation keep final FV blocked.')
