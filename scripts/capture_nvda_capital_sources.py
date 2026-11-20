"""Capture free public capital references. No credentials, deployment or database writes.
Raw pages stay in --source-dir; the published profile contains small dated observations,
links, hashes, methodology and analytical limitations, not an index data history.
"""
import argparse, hashlib, json, re, urllib.request
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

class Rows(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows=[]; self.row=None; self.cell=None
    def handle_starttag(self,t,a):
        if t=='tr': self.row=[]
        if t in ('th','td') and self.row is not None: self.cell=[]
    def handle_data(self,d):
        if self.cell is not None: self.cell.append(d)
    def handle_endtag(self,t):
        if t in ('th','td') and self.cell is not None:
            self.row.append(' '.join(' '.join(self.cell).split())); self.cell=None
        if t=='tr' and self.row: self.rows.append(self.row); self.row=None

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--source-dir',required=True); p.add_argument('--output',required=True)
p.add_argument('--refresh',action='store_true')
a=p.parse_args(); folder=Path(a.source_dir); folder.mkdir(parents=True,exist_ok=True)
refs={
 'treasury':('treasury.html','https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve&field_tdr_date_value=2026'),
 'beta':('betas.html','https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/Betas.html'),
 'erp':('erp.html','https://pages.stern.nyu.edu/~adamodar/New_Home_Page/home.htm'),
 'credit':('credit.html','https://fred.stlouisfed.org/series/BAMLC0A2CAA'),
 'margins':('margins.html','https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/margin.html'),
}
pages={}; sources={}
for key,(name,url) in refs.items():
    path=folder/name
    if a.refresh or not path.exists():
        req=urllib.request.Request(url,headers={'User-Agent':'GIIC financial research research@giic.local'})
        with urllib.request.urlopen(req,timeout=35) as r: data=r.read(4*1024*1024+1)
        if len(data)>4*1024*1024: raise ValueError('Source too large')
        path.write_bytes(data)
    data=path.read_bytes(); pages[key]=data.decode('utf-8')
    sources[key]={'url':url,'sha256':hashlib.sha256(data).hexdigest(),
        'captured_at':datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(),
        'transport':'live HTTPS' if a.refresh else 'cached original; live transport not asserted'}
tr=Rows();tr.feed(pages['treasury'])
header=next(r for r in tr.rows if '10 Yr' in r)
rate=next(r for r in tr.rows if r[0]=='11/19/2026')
rf=float(rate[header.index('10 Yr')])/100
br=Rows();br.feed(pages['beta']); sector=next(r for r in br.rows if r[0]=='Semiconductor')
if not re.search(r'January\s+2026',re.sub('<[^>]+>',' ',pages['beta'])):
    raise ValueError('Beta source date changed; review vintage instead of relabelling it January 2026')
beta=float(sector[7])  # unlevered beta corrected for cash, not levered equity beta
beta_header=next(r for r in br.rows if r[0]=='Industry Name')
if beta_header[7].lower()!='unlevered beta corrected for cash':raise ValueError('Beta column changed')
def text(s): return ' '.join(re.sub('<[^>]+>',' ',s).split())
erp=float(re.search(r'Implied ERP on November 1, 2026\s*=\s*([\d.]+)\s*%\s*\(Trailing 12 month, with adjusted payout\)',text(pages['erp']))[1])/100
credit_text=text(pages['credit'])
credit=float(re.search(r'2026-11-19:\s*([\d.]+)',credit_text)[1])/100
mr=Rows();mr.feed(pages['margins']);sector_margin=next(r for r in mr.rows if r[0]=='Semiconductor')
if not re.search(r'January\s+2026',re.sub('<[^>]+>',' ',pages['margins'])):
    raise ValueError('Margin reference date changed; review vintage')
operating_margin=float(sector_margin[5].rstrip('%'))/100
margin_header=next(r for r in mr.rows if r[0]=='Industry Name')
if margin_header[5].lower()!='pre-tax unadjusted operating margin':raise ValueError('Operating margin column changed')
if not (0<rf<.2 and 0<erp<.2 and 0<beta<4 and 0<credit<.1): raise ValueError('Invalid capital observations')
profile={'schema_version':'capital-reference-v1','as_of':'2026-11-20','currency':'USD',
 'risk_free':{'value':rf,'date':'2026-11-19','kind':'observed','source':'treasury','method':'Treasury nominal 10-year par yield; USD nominal discounting. No US default-spread adjustment.'},
 'erp':{'value':erp,'date':'2026-11-01','kind':'third_party_estimate','source':'erp','method':'NYU implied ERP, trailing 12-month adjusted payout. Unadjusted Treasury convention; 18-day timing mismatch disclosed.'},
 'asset_beta':{'value':beta,'date':'2026-01-01','kind':'third_party_estimate','source':'beta','method':'US Semiconductor sector, unlevered beta corrected for cash, '+sector[1]+' firms. Sector proxy, not NVDA regression; January estimate is old and exposed to sensitivity.'},
 'credit_spread':{'value':credit,'date':'2026-11-19','kind':'observed_benchmark_proxy','source':'credit','method':'AA corporate OAS benchmark added to 10-year Treasury. Not an NVDA bond quote, rating verification or binding loan offer.'},
 'sources':sources,'methodology_validated':False,'actionable':False}
profile['sector_margin_reference']={'value':operating_margin,'date':'2026-01-01','kind':'third_party_sector_aggregate','source':'margins',
 'method':'US Semiconductor pre-tax unadjusted operating margin, '+sector_margin[1]+' firms. Aggregation includes NVDA and mixed business models; not an independent comparable-company forecast. Terminal 35/40/45% are analytical benchmark/premium assumptions.'}
Path(a.output).parent.mkdir(parents=True,exist_ok=True)
Path(a.output).write_text(json.dumps(profile,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({k:profile[k]['value'] for k in ['risk_free','erp','asset_beta','credit_spread']}))
