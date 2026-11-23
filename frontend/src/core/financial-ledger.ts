export interface LedgerSource {kind?:string;url?:string;sha256?:string;concept?:string;label?:string;description?:string}
export interface LedgerMetric {value:number|null;unit?:string;currency?:string;definition:string;period_start?:string|null;period_end?:string|null;quality:string;inputs:string[];input_values?:Record<string,{value:number|null;unit?:string;period_start?:string|null;period_end?:string|null}>;sources:LedgerSource[];notes:string[]}
export interface LedgerPeriod {start:string;end:string;method:string;metrics:Record<string,LedgerMetric>;opening_balance_date?:string}
export interface FinancialLedger {
 economic_case?:unknown;
 economic_model?:unknown;
 schema_version:'financial-ledger-v1';ticker:string;as_of:string;currency:string;
 balance:{period_end:string;metrics:Record<string,LedgerMetric>;balance_check:Record<string,unknown>;debt_scope:string};
 ttm:LedgerPeriod|null;latest_reported:LedgerPeriod|null;annual_history:LedgerPeriod[];
 shares:{outstanding:LedgerMetric;weighted_diluted:LedgerMetric;weighted_basic:LedgerMetric;ordinary_per_listed_unit:number|null;definition:string};
 valuation:{bridge_controls?:{code:string;metric:string;passed:boolean;reason:string;value:number|null;currency:string|null;period_end:string;quality:string;sources:LedgerSource[]}[];financing_diagnostic?:{requires_financing_plan:boolean;first_deficit_year:number|null;negative_fcff_years:number[];gross_negative_fcff:number;first_year_reinvestment_over_nopat:number|null;definition:string;funding_capacity_verified:false;limitation:string}|null;status:string;explicit_pv?:number;terminal_pv?:number;terminal_weight?:number;growth_initial?:number;terminal?:Record<string,unknown>;blocking_reasons:string[];wacc:Record<string,unknown>;assumptions:Record<string,unknown>;projection:Record<string,number>[];bridge?:Record<string,unknown>;enterprise_value?:number;equity_value?:number|null;fair_value_per_listed_unit_usd?:number|null};
 labels:Record<string,string>;limitations:string[];actionable:false;methodology_validated:false;
}
export function isFinancialLedger(value:unknown,ticker:string):value is FinancialLedger {
 const v=value as FinancialLedger|undefined;
 const validMetric=(m:LedgerMetric)=>!!m&&(m.value===null||typeof m.value==='number'&&Number.isFinite(m.value))&&typeof m.definition==='string'&&typeof m.quality==='string'&&Array.isArray(m.inputs)&&Array.isArray(m.sources)&&Array.isArray(m.notes);
 const validPeriod=(p:LedgerPeriod|null)=>p===null||!!p&&typeof p.start==='string'&&typeof p.end==='string'&&!!p.metrics&&Object.values(p.metrics).every(validMetric);
 return !!v&&v.schema_version==='financial-ledger-v1'&&v.ticker===ticker&&typeof v.as_of==='string'&&typeof v.currency==='string'
  &&!!v.balance?.metrics&&typeof v.balance.period_end==='string'&&Object.values(v.balance.metrics).every(validMetric)
  &&Array.isArray(v.annual_history)&&v.annual_history.every(validPeriod)&&validPeriod(v.ttm)&&validPeriod(v.latest_reported)
  &&!!v.shares&&[v.shares.outstanding,v.shares.weighted_diluted,v.shares.weighted_basic].every(validMetric)
  &&(v.shares.ordinary_per_listed_unit===null||typeof v.shares.ordinary_per_listed_unit==='number'&&v.shares.ordinary_per_listed_unit>0&&Number.isFinite(v.shares.ordinary_per_listed_unit))
  &&!!v.valuation?.wacc&&!!v.valuation.assumptions&&Array.isArray(v.valuation.projection)&&Array.isArray(v.valuation.blocking_reasons)
  &&!!v.labels&&Array.isArray(v.limitations)&&v.actionable===false&&v.methodology_validated===false;
}
export function ledgerValue(m:Pick<LedgerMetric,'value'|'unit'>|undefined):string {
 if(m?.value==null||!Number.isFinite(m.value))return 'No disponible';
 if(m.unit==='ratio')return new Intl.NumberFormat('es',{style:'percent',maximumFractionDigits:2}).format(m.value);
 return new Intl.NumberFormat('es',{maximumFractionDigits:2}).format(m.value)+(m.unit?` ${m.unit}`:'');
}
