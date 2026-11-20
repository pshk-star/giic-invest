import {describe,it,expect} from 'vitest';
import {financialCsv,scenarioExport} from './research-export';
import type {FinancialLedger} from './financial-ledger';
import type {ScenarioResult} from '../workspace/types';
const metric=(value:number|null,definition='source')=>({value,definition,unit:'USD',currency:'USD',quality:value==null?'missing':'reported',inputs:[],sources:[{url:'https://issuer.example/report',sha256:'a'.repeat(64)}],notes:[],period_end:'2026-09-30',period_start:null});
const ledger={ticker:'NVDA',as_of:'2026-11-20',currency:'USD',balance:{metrics:{missing:metric(null),negative:metric(-123),zero:metric(0),untrusted:metric(1,' =HYPERLINK("bad")')}},annual_history:[],ttm:null,latest_reported:null} as unknown as FinancialLedger;
describe('traceable investor exports',()=>{
 it('keeps missing distinct from zero and preserves negative numeric amounts',()=>{
  const csv=financialCsv(ledger,'b'.repeat(64));
  expect(csv).toContain('"missing","","USD"');expect(csv).toContain('"zero","0","USD"');expect(csv).toContain('"negative","-123","USD"');expect(csv).not.toContain('"negative","\'-123"');
  expect(csv).toContain('https://issuer.example/report');expect(csv).toContain('b'.repeat(64));
 });
 it('neutralizes spreadsheet formulas in text fields without removing source evidence',()=>{expect(financialCsv(ledger)).toContain("' =HYPERLINK");});
 it('exports hypotheses as explicitly unvalidated and strips unrelated credential-like fields',()=>{
  const result={snapshot_id:'c'.repeat(64),actionable:false,methodology_validated:false,fair_value_per_listed_unit_usd:null,assumptions:{},projection:[],access_token:'do-not-export'} as unknown as ScenarioResult;
  const text=scenarioExport('NVDA','base',result);expect(text).not.toContain('do-not-export');const out=JSON.parse(text);expect(out.actionable).toBe(false);expect(out.result.fair_value_per_listed_unit_usd).toBeNull();expect(out.snapshot_id).toBe(result.snapshot_id);
  expect(()=>scenarioExport('NVDA','base',{...result,actionable:true} as never)).toThrow();
 });
});
