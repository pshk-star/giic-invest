"""Extend public USD references with sourced native curves. Never guess missing rates."""
import argparse,json
from datetime import date
from pathlib import Path
from app.research.official_http import OfficialHTTP
from app.research.currency_capital import ecb_profile


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',required=True);p.add_argument('--output',required=True)
    p.add_argument('--cache-dir',required=True);p.add_argument('--as-of',default=date.today().isoformat());a=p.parse_args()
    profile=json.loads(Path(a.base).read_text());http=OfficialHTTP(a.cache_dir)
    url='https://data-api.ecb.europa.eu/service/data/YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y?startPeriod='+a.as_of[:7]+'-01&endPeriod='+a.as_of+'&format=csvdata'
    raw,receipt=http.get(url,ttl=86400)
    profile['currency_profiles']={'EUR':ecb_profile(profile,raw,receipt,a.as_of)}
    profile['missing_currency_profiles']={'TWD':'No verified dated local discount curve captured; not replaced with USD/EUR'}
    Path(a.output).write_text(json.dumps(profile,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'EUR':profile['currency_profiles']['EUR']['risk_free'],'TWD':'blocked'},indent=2))


if __name__=='__main__':main()
