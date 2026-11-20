import type {FinancialLedger,LedgerMetric} from './financial-ledger';
import type {ScenarioResult} from '../workspace/types';
// Text cells cannot become spreadsheet formulas; negative numeric observations remain numbers.
function textCell(value:unknown){const s=value==null?'':String(value);return /^(?:\s*[=+@\-]|[\t\r\n])/.test(s)?"'"+s:s;}
function csvCell(value:unknown,numeric=false){const s=numeric?(value==null?'':String(value)):textCell(value);return '"'+s.replace(/"/g,'""')+'"';}
export function financialCsv(ledger:FinancialLedger,snapshotId?:string):string{
 const header=['ticker','snapshot_id','as_of','period_type','period_start','period_end','metric','value','unit','currency','quality','definition','inputs_json','notes_json','source_urls','source_sha256','actionable','methodology_validated'];
 const rows:string[]=[header.map(v=>csvCell(v)).join(',')];
 const add=(kind:string,key:string,m:LedgerMetric)=>{const sourceUrls=[...new Set(m.sources.map(s=>s.url).filter(Boolean))].join(' | ');const shas=[...new Set(m.sources.map(s=>s.sha256).filter(Boolean))].join(' | ');
  const cells:unknown[]=[ledger.ticker,snapshotId??'not-provided',ledger.as_of,kind,m.period_start,m.period_end,key,m.value,m.unit,m.currency,m.quality,m.definition,JSON.stringify(m.input_values??{}),JSON.stringify(m.notes??[]),sourceUrls,shas,false,false];rows.push(cells.map((v,i)=>csvCell(v,i===7)).join(','));};
 if(ledger.shares){
  for(const k of ['outstanding','weighted_basic','weighted_diluted'] as const)add('shares',k,ledger.shares[k]);
  add('instrument_metadata','ordinary_per_listed_unit',{value:ledger.shares.ordinary_per_listed_unit,unit:'ratio',definition:ledger.shares.definition,quality:'instrument_metadata',inputs:[],sources:[],notes:['El ratio de metadatos no acredita por sí solo su evidencia documental.']});
  const evidence=(ledger.shares as typeof ledger.shares&{ratio_evidence?:LedgerMetric}).ratio_evidence;if(evidence)add('shares','ratio_document_evidence',evidence);
 }
 Object.entries(ledger.balance.metrics).forEach(([k,m])=>add('latest_balance',k,m));
 ledger.annual_history.forEach(p=>Object.entries(p.metrics).forEach(([k,m])=>add('FY',k,m)));
 if(ledger.latest_reported)Object.entries(ledger.latest_reported.metrics).forEach(([k,m])=>add('reported_period',k,m));
 if(ledger.ttm)Object.entries(ledger.ttm.metrics).forEach(([k,m])=>add('TTM',k,m));
 return '\uFEFF'+rows.join('\r\n')+'\r\n';
}
export function scenarioExport(ticker:string,label:string,result:ScenarioResult){
 if(result.actionable!==false||result.methodology_validated!==false||!/^([a-f0-9]{64})$/.test(result.snapshot_id))throw Error('La hipótesis no conserva el contrato de trazabilidad y bloqueo');
 const clean={snapshot_id:result.snapshot_id,assumptions:result.assumptions,enterprise_value:result.enterprise_value,equity_value:result.equity_value,fair_value_per_listed_unit_usd:result.fair_value_per_listed_unit_usd,explicit_pv:result.explicit_pv,terminal_pv:result.terminal_pv,terminal_weight:result.terminal_weight,terminal_roiic_assumed:result.terminal_roiic_assumed,projection:result.projection,sensitivity:result.sensitivity,currency:result.currency,blocking_reasons:result.blocking_reasons,definition:result.definition,provenance:(result as ScenarioResult&{provenance?:unknown}).provenance,actionable:false,methodology_validated:false};
 return JSON.stringify({kind:'unvalidated_user_hypothesis',ticker,label,snapshot_id:result.snapshot_id,actionable:false,methodology_validated:false,notes:['Not a governing valuation or investment recommendation.','Sources and observations remain tied to the immutable snapshot; missing amounts are null, not zero.'],result:clean},null,2);
}
export function downloadResearch(filename:string,content:string,mime:string){const url=URL.createObjectURL(new Blob([content],{type:mime}));const a=document.createElement('a');a.href=url;a.download=filename.replace(/[^a-zA-Z0-9._-]/g,'_');a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
