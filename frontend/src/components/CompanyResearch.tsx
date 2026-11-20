import { FinancialLedgerView } from './FinancialLedgerView';
import { isFinancialLedger } from '../core/financial-ledger';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getFundamentalValuations } from '../data';
import { FinancialFiche } from './FinancialFiche';
import { FairValue } from './FairValue';
import { isFinancialQuality, type FinancialQuality } from '../core/financial-quality';
import { FinancialQualityView } from './FinancialQualityView';
import type { CompanyValuation } from '../core/fundval';
import type { FundamentalsPayload } from '../core/valuation';

export function CompanyResearch({ticker,fund,onQuality,onRefresh}:{ticker:string;fund:FundamentalsPayload;onQuality?:(quality:FinancialQuality|undefined)=>void;onRefresh?:()=>void}){
 const [valuation,setValuation]=useState<CompanyValuation>();
 const [error,setError]=useState<string>();
 const [loading,setLoading]=useState(true);
 const [refresh,setRefresh]=useState(0);
 useEffect(()=>{
  let current=true;setLoading(true);setValuation(undefined);setError(undefined);
  getFundamentalValuations().then(d=>{if(current)setValuation(d.resultados[ticker]);})
   .catch(e=>{if(current)setError(e instanceof Error?e.message:e?.message??String(e));})
   .finally(()=>{if(current)setLoading(false);});
  return()=>{current=false;};
 },[ticker,refresh]);
 const ledger=valuation?.financial_ledger??fund.financial_ledger;
 const quality=valuation?.financial_quality??fund.financial_quality;
 useEffect(()=>{onQuality?.(isFinancialQuality(quality,ticker)?quality:undefined);},[quality,ticker,onQuality]);
 return <>
  <nav aria-label="Recorrido de investigación" className="flex gap-3 text-sm text-term-accent">
   <a href="#financials">Estados financieros</a><a href="#valuation">Valoración</a><a href="#risks">Riesgos</a><Link to="/portfolio">Mi cartera</Link><Link to="/advisor">Contexto y decisión</Link>
  </nav>
  {loading&&<p role="status">Cargando la publicación y su evidencia financiera…</p>}
  {error&&<p role="alert" className="text-term-warn">No se pudo cargar el feed de valoración: {error}. La información histórica disponible no queda certificada por ello.</p>}
  <button className="text-xs text-term-accent underline" onClick={()=>{if(onRefresh)onRefresh();else setRefresh(n=>n+1);}} disabled={loading}>Actualizar investigación</button>
  {isFinancialQuality(quality,ticker)?<><FinancialQualityView report={quality}/>
   {!Object.values(quality.metrics).some(m=>m.official||m.provider)&&<><p className="text-term-warn">Sin evidencia detallada de conciliación: se conservan los datos persistidos, sin certificarlos.</p><FinancialFiche fund={fund}/></>}
  </>:<section id="financials">
   {!loading&&!!quality&&!isFinancialQuality(quality,ticker)&&<p role="alert">La evidencia recibida tiene un formato inválido; no se usa para validar métricas.</p>}
   {!loading&&<p className="text-term-warn text-xs">Esta publicación todavía no incluye conciliación automática por métrica. La ficha persistida es información histórica, no evidencia de valoración validada.</p>}
   <FinancialFiche fund={fund}/>
  </section>}
  {isFinancialLedger(ledger,ticker)&&<FinancialLedgerView key={ticker} ledger={ledger}/>}
  <section id="valuation"><FairValue ticker={ticker} managed valuation={valuation} loadError={error}/></section>
 </>;
}
