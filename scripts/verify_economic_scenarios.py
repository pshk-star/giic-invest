"""Recompute frozen NVDA economic scenarios and export all annual cash flows.
Reads an ingested SQLite snapshot in read-only mode. No target FV, database mutation,
network calls, credentials or production service. Inputs and assumptions remain frozen.
"""
import argparse,csv,hashlib,json,sqlite3
from copy import deepcopy
from pathlib import Path
from app.research.economic_dcf import build_scenarios,simulate,default_policy

p=argparse.ArgumentParser(description=__doc__);p.add_argument('--database',required=True);p.add_argument('--output-dir',required=True)
a=p.parse_args();out=Path(a.output_dir);out.mkdir(parents=True,exist_ok=True)
db=sqlite3.connect(Path(a.database).resolve().as_uri()+'?mode=ro',uri=True)
sid,encoded=db.execute("select id,payload_json from financial_research_snapshots where ticker='NVDA' order by created_at desc,id desc limit 1").fetchone()
assert hashlib.sha256(encoded.encode()).hexdigest()==sid
ledger=json.loads(encoded)['financial_ledger'];frozen=ledger['economic_model']
rebuilt=build_scenarios(ledger,frozen['capital_profile']);assert rebuilt==frozen
policy=default_policy(ledger);stress=deepcopy(frozen['cases']['base']['scenario']);stress['growth'][0]=.5;stress['roiic_override']=.15
failed=simulate(ledger,frozen['capital_profile'],stress,policy)
policy['equity_capacity']=1e12;funded=simulate(ledger,frozen['capital_profile'],stress,policy)
assert not failed['funding_feasible_under_policy'] and failed['first_unfunded_year']==1
assert funded['funding_feasible_under_policy'] and funded['equity_issued_total']>0
assert failed['unlevered_ev']==funded['unlevered_ev']
assert funded['projection'][-1]['dilution']>0
rows=[]
for name,result in [*frozen['cases'].items(),('stress_unfunded',failed),('stress_equity_funded',funded)]:
    for r in result['projection']:
        assert abs(r['fcff']-(r['nopat']-r['reinvestment']))<.001
        assert result['actionable'] is False and result['validated_fair_value'] is None
        rows.append({'scenario':name,**r})
with (out/'annual-scenarios-usd.csv').open('w',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
receipt={'snapshot_id':sid,'profile_id':frozen['profile_id'],'frozen_model_recomputed_exactly':True,
    'model':frozen,'stress_unfunded':failed,'stress_equity_funded':funded,
    'csv_units':'USD raw units; ratios as fractions; shares raw units; duration in years',
    'methodology_validated':False,'professional_fair_value':None,'actionable':False,'production_tested':False}
(out/'economic-scenarios-proof.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'snapshot_id':sid,'wacc_base':frozen['cases']['base']['capital']['wacc'],
    'conditional_ev':frozen['conditional_enterprise_value_range'],'unfunded_year':failed['first_unfunded_year'],
    'equity_required_in_stress':funded['equity_issued_total'],'funded_dilution':funded['projection'][-1]['dilution']}))
