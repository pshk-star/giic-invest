export interface FinancialObservation {
 value: number; raw_value?:number; period_start?:string|null; period_end:string;
 published_at?:string|null; period_type:string; currency?:string|null; unit:string;
 source:string; concept:string; taxonomy?:string; document_url?:string|null;
}
export interface QualityMetric {
 official: FinancialObservation|null; provider:FinancialObservation|null;
 valuation_eligibility?:string; status:string; reason:string; difference:number|null; relative_tolerance:number;
 tolerance_basis:string; independent_primary_sources:number; affects:string[];
 history:FinancialObservation[];
}
export interface FinancialQuality {
 schema_version:'financial-quality-v1'; ticker:string; generated_at:string; currency?:string|null;
 derived_metrics?:Record<string,{value:number|null;unit:string|null;formula:string;period_end:string|null;inputs:string[];status:string;note:string}>;
 metrics:Record<string,QualityMetric>; valuation_blocked:boolean; blocking_reasons:string[];
 valuation_input_checks?:{metric:string;period_end:string;used_value:number|null;official_value:number|null;status:string;affects:string[];blocking:boolean}[];
 limitations:string[];
}
export const METRIC_LABEL:Record<string,string> = {
 gross_profit:'Utilidad bruta',revenue:'Ingresos', operating_income:'EBIT operativo', net_income:'Utilidad neta', ocf:'Flujo operativo',capex:'CAPEX (salidas)',
 cash:'Caja y equivalentes',total_debt:'Deuda financiera total',equity:'Patrimonio',shares_basic:'Acciones básicas ponderadas',
 shares_diluted:'Acciones diluidas ponderadas',shares_outstanding:'Acciones vigentes',leases:'Pasivos por arrendamientos',
};
export const QUALITY_LABEL:Record<string,string>={
 provider_only:'Solo proveedor; sin ancla oficial',missing:'No disponible',single_source:'Una fuente oficial',corroborated:'Contraste coincidente',
 not_comparable:'No comparable',discrepancy:'Discrepancia',stale:'Dato antiguo',ambiguous:'Contexto ambiguo',
};
export function isFinancialQuality(value:unknown,ticker:string):value is FinancialQuality {
 if(!value||typeof value!=='object')return false;
 const r=value as FinancialQuality;
 return r.schema_version==='financial-quality-v1'&&r.ticker===ticker&&typeof r.generated_at==='string'
  &&!!r.metrics&&typeof r.metrics==='object'&&!Array.isArray(r.metrics)&&Array.isArray(r.limitations)
  &&Array.isArray(r.blocking_reasons)&&typeof r.valuation_blocked==='boolean'
  &&Object.values(r.metrics).every(m=>m&&typeof m.status==='string'&&typeof m.reason==='string'&&Array.isArray(m.affects)&&Array.isArray(m.history));
}
