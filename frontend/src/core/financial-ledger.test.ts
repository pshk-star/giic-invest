import {describe,it,expect} from 'vitest';
import {isFinancialLedger,ledgerValue} from './financial-ledger';
describe('financial research admission and display',()=>{
 it('never interprets unavailable/nonfinite metrics as zero',()=>{
  expect(ledgerValue(undefined)).toBe('No disponible');
  expect(ledgerValue({value:null} as never)).toBe('No disponible');
  expect(ledgerValue({value:NaN} as never)).toBe('No disponible');
  expect(ledgerValue({value:0,unit:'USD'} as never)).toContain('0');
 });
 it('shows negative observed ROIC without caps or an optimistic floor',()=>{
  expect(ledgerValue({value:-1.7,unit:'ratio'} as never)).toContain('-170');
 });
 it('rejects a foreign ticker or actionable/validated ledger',()=>{
  const metric={value:null,definition:'missing',quality:'missing',inputs:[],sources:[],notes:[]};
  const v={schema_version:'financial-ledger-v1',ticker:'NVDA',as_of:'2026-11-20',currency:'USD',balance:{metrics:{},period_end:'2026-09-30'},annual_history:[],ttm:null,latest_reported:null,shares:{outstanding:metric,weighted_diluted:metric,weighted_basic:metric,ordinary_per_listed_unit:1},valuation:{blocking_reasons:[],wacc:{},assumptions:{},projection:[]},labels:{},limitations:[],actionable:false,methodology_validated:false};
  expect(isFinancialLedger(v,'NVDA')).toBe(true);
  expect(isFinancialLedger(v,'TSM')).toBe(false);
  expect(isFinancialLedger({...v,shares:undefined},'NVDA')).toBe(false);
  expect(isFinancialLedger({...v,actionable:true},'NVDA')).toBe(false);
  expect(isFinancialLedger({...v,methodology_validated:true},'NVDA')).toBe(false);
 });
});
