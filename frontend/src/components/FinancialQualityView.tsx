import { Panel } from './Panel';
import { METRIC_LABEL, QUALITY_LABEL, type FinancialQuality } from '../core/financial-quality';

function amount(value:number|undefined|null,unit?:string|null){
 return typeof value==='number'&&Number.isFinite(value)?`${new Intl.NumberFormat('es-MX',{maximumFractionDigits:2}).format(value)} ${unit??''}`:'No disponible';
}
export function FinancialQualityView({report}:{report:FinancialQuality}){
 return <section id="financials" data-testid="financial-quality">
  <Panel title="Estados financieros · calidad y conciliación">
   <p className="text-sm text-term-muted">{report.ticker} · revisión automática {report.generated_at} · moneda de reporte {report.currency??'no verificada'}.
    Una fuente oficial o un contraste coincidente no valida la metodología de valoración.</p>
   {report.valuation_blocked&&<p role="alert" className="my-2 text-term-warn">Valoración bloqueada por datos: {report.blocking_reasons.join('; ')}. La investigación documentada permanece disponible.</p>}
   <div className="overflow-x-auto"><table className="w-full text-xs text-left">
    <thead><tr><th>Métrica</th><th>Dato oficial · unidad</th><th>Período fiscal</th><th>Documento publicado</th><th>Contraste</th><th>Estado y cálculos afectados</th></tr></thead>
    <tbody>{Object.entries(report.metrics).map(([key,m])=><tr key={key} data-metric={key} className="border-t border-term-border align-top">
     <td className="p-2">{METRIC_LABEL[key]??(key.endsWith("_ttm")?`${METRIC_LABEL[key.slice(0,-4)]??key} · TTM`:key)}</td>
     <td className="p-2 font-mono">{amount(m.official?.value,m.official?.unit)}
      <div className="text-term-muted">{m.official?.taxonomy} {m.official?.concept}</div></td>
     <td className="p-2">{m.official?<>{m.official.period_type} · {m.official.period_start??'instantáneo'} → {m.official.period_end}</>:'Sin período verificable'}</td>
     <td className="p-2">{m.official?.document_url?<a href={m.official.document_url} target="_blank" rel="noreferrer" className="text-term-accent underline">{m.official.source} · {m.official.published_at??'fecha no disponible'}</a>:'Sin documento'}
      <div>{m.independent_primary_sources} fuente(s) primaria(s), sin contar réplica de proveedor</div></td>
     <td className="p-2">{m.provider?<>{m.provider.source}: {amount(m.provider.value,m.provider.unit)} · {m.provider.period_end}</>:'Sin contraparte comparable'}
      {m.difference!=null&&<div>Residual absoluto {amount(m.difference,m.official?.unit)}</div>}</td>
     <td className="p-2"><strong>{QUALITY_LABEL[m.status]??m.status}</strong><div>{m.reason}</div><div>Afecta: {m.affects.join(', ')}</div><div>Uso como insumo: {m.valuation_eligibility==='blocked'?'bloqueado':m.valuation_eligibility==='input_checked_not_methodology'?'contraste del input; metodología sin validar':'no certificado por esta revisión'}</div>
      <details><summary>Regla de contraste</summary>{m.tolerance_basis}</details></td>
    </tr>)}</tbody>
   </table></div>
   {report.derived_metrics&&<div className="grid grid-cols-2 gap-2 my-3">{Object.entries(report.derived_metrics).map(([key,d])=><div key={key} className="border border-term-border p-2 text-xs">
    <strong>{key}</strong>: {d.unit==='ratio'&&d.value!=null?`${(d.value*100).toFixed(2)}%`:amount(d.value,d.unit)}
    <div>{d.formula} · {d.period_end??'sin período comparable'}</div><div>{d.note}</div>
   </div>)}</div>}
   {!!report.valuation_input_checks?.length&&<details className="mt-3"><summary>Comprobar la base efectivamente usada por el motor</summary>
    {report.valuation_input_checks.map(c=><p key={c.metric}>{METRIC_LABEL[c.metric]??c.metric} · {c.period_end}: motor {amount(c.used_value,c.metric.startsWith("shares")?"shares":report.currency)} / oficial {amount(c.official_value,c.metric.startsWith("shares")?"shares":report.currency)} · {c.status} · {c.blocking?'bloqueado':'sin bloqueo adicional'}</p>)}
   </details>}
   <details className="mt-3"><summary>Historia oficial y limitaciones</summary>
    {Object.entries(report.metrics).filter(([,m])=>m.history?.length).map(([k,m])=><p key={k}>{METRIC_LABEL[k]??k}: {m.history.map(o=>`${o.period_end}: ${amount(o.value,o.unit)}`).join(' · ')}</p>)}
    <ul>{report.limitations.map((l,i)=><li key={i}>• {l}</li>)}</ul>
   </details>
  </Panel>
 </section>;
}
