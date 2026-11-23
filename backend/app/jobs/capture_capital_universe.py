"""Dated, free-source USD capital references for all industries, never per-ticker betas."""
import argparse,json,re,hashlib,calendar
from datetime import date,datetime
from pathlib import Path
from app.research.table_sources import Rows
from app.research.official_http import OfficialHTTP


def capture(cache_dir,as_of):
    http=OfficialHTTP(cache_dir);docs={};sources={};today=date.fromisoformat(as_of)
    urls={'rates':f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve&field_tdr_date_value={today.year}',
        'betas':'https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/Betas.html',
        'capital':'https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/cfbasics.html',
        'erp':'https://pages.stern.nyu.edu/~adamodar/New_Home_Page/home.htm'}
    for key,url in urls.items():
        raw,meta=http.get(url,ttl=86400);parser=Rows();parser.feed(raw.decode('utf-8'))
        docs[key]=(raw.decode('utf-8'),parser.rows);sources[key]=meta
    header=next(r for r in docs['rates'][1] if '10 Yr' in r);col=header.index('10 Yr')
    rates=[]
    for row in docs['rates'][1]:
        try:
            day=datetime.strptime(row[0],'%m/%d/%Y').date();value=float(row[col])/100
            if day<=today:rates.append((day,value))
        except (ValueError,IndexError):pass
    day,rf=max(rates)
    text=' '.join(re.sub('<[^>]+>',' ',docs['erp'][0]).split())
    erp_match=re.search(r'Implied ERP on (\w+) (\d+), (\d{4})\s*=\s*([\d.]+)\s*%\s*\(Trailing 12 month, with adjusted payout\)',text)
    if not erp_match:raise ValueError('Dated adjusted-payout ERP missing')
    erp_date=date(int(erp_match[3]),list(calendar.month_name).index(erp_match[1]),int(erp_match[2]))
    if erp_date>today:raise ValueError('Future ERP')
    beta_text=' '.join(re.sub('<[^>]+>',' ',docs['betas'][0]).split())
    vintage=re.search(r'as of (\w+) (\d{4})',beta_text)
    if not vintage:raise ValueError('Industry data vintage missing')
    beta_date=date(int(vintage[2]),list(calendar.month_name).index(vintage[1]),1)
    if beta_date>today:raise ValueError('Future sector estimates')
    bh=next(r for r in docs['betas'][1] if r[0]=='Industry Name')
    bc=bh.index('Unlevered beta corrected for cash');ec=bh.index('Beta')
    ch=next(r for r in docs['capital'][1] if r[0].lower()=='industry name')
    print('Capital columns:',ch)
    sc_col=next(i for i,x in enumerate(ch) if 'sales' in x.lower() and 'capital' in x.lower())
    industry_capital={r[0]:r for r in docs['capital'][1] if len(r)==len(ch)}
    industries={}
    for row in docs['betas'][1]:
        try:
            if len(row)!=len(bh) or row[0]=='Industry Name':continue
            beta=float(row[bc]);equity_beta=float(row[ec]);sc=None
            if row[0] in industry_capital:
                try:sc=float(industry_capital[row[0]][sc_col])
                except ValueError:pass
            industries[row[0]]={'asset_beta':beta,'equity_beta':equity_beta,'sales_to_capital':sc,
                'date':beta_date.isoformat(),'date_precision':'month','kind':'third_party_sector_proxy'}
        except (ValueError,IndexError):continue
    if not industries:raise ValueError('No industry capital rows parsed')
    profile={'version':'multi-industry-capital-v1','as_of':as_of,'currency':'USD',
        'risk_free':{'value':rf,'date':day.isoformat(),'kind':'observed_Treasury_10Y_par'},
        'erp':{'value':float(erp_match[4])/100,'date':erp_date.isoformat(),'kind':'NYU_adjusted_payout_implied_estimate'},
        'industries':industries,'sources':sources,
        'debt_spread_policy':{'value':.01,'kind':'analytical_stress_assumption','definition':'100bp sobre Treasury como hipótesis de sensibilidad; no cotización crediticia del emisor'},
        'limitations':['Beta y ventas/capital sectoriales, no regresión ni retorno incremental verificado del emisor.',
            'Perfil USD; no se reutiliza para EUR/TWD sin fuentes y FX compatibles.','No valida deuda, financiación ni ajustes patrimoniales.']}
    return profile


def main():
    p=argparse.ArgumentParser();p.add_argument('--cache-dir',required=True);p.add_argument('--output',required=True)
    p.add_argument('--as-of',default=date.today().isoformat());a=p.parse_args()
    profile=capture(a.cache_dir,a.as_of);path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(profile,ensure_ascii=False,indent=2)+'\n');print(len(profile['industries']),'industries',profile['risk_free'])

if __name__=='__main__':main()
