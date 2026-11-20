import { useState,useEffect } from 'react';
import {EconomicEvidence} from './EconomicEvidence';
import {scenarioExport,downloadResearch} from '../core/research-export';
import type { FinancialLedger, LedgerMetric } from '../core/financial-ledger';
import { amount, percent, type ScenarioLoader, type ScenarioParams, type ScenarioResult, type SavedHypothesis } from '../workspace/types';
function Source({ metric }: {
    metric: LedgerMetric | undefined;
}) { const s = metric?.sources?.find(s => s.url); return <span className="text-xs">{metric?.period_end ?? 'sin fecha'} · {metric?.quality ?? 'sin dato'} {s?.url && <a href={s.url} target="_blank" rel="noreferrer" className="underline text-term-accent">Documento</a>}</span>; }
export function ValuationWorkbench({ ledger, scenarioLoader,snapshotId,savedHypotheses,onSaveHypothesis }: {
    ledger: FinancialLedger;
    scenarioLoader?: ScenarioLoader;
    snapshotId?:string;
    savedHypotheses?:SavedHypothesis[];
    onSaveHypothesis?:(label:string,result:ScenarioResult)=>Promise<SavedHypothesis>;
}) {
    const v = ledger.valuation, b = ledger.balance.metrics;
    const [caseName, setCaseName] = useState('base');
    const [cases, setCases] = useState<Record<string, ScenarioResult>>({});
    const base: ScenarioParams = { wacc: Number(v.wacc.value ?? 0), growth_initial: Number((v as unknown as {
            growth_initial?: number;
        }).growth_initial ?? 0), growth_terminal: Number(v.assumptions.terminal_growth ?? 0), roiic_initial: Number(v.assumptions.roiic_initial ?? 0) };
    const [params, setParams] = useState(base);
    const [result, setResult] = useState<ScenarioResult>();
    const [error, setError] = useState('');
    const [notice,setNotice]=useState('');
    useEffect(()=>{if(!snapshotId||!savedHypotheses?.length)return;setCases(previous=>{const next={...previous};let changed=false;for(const h of savedHypotheses){if(h.snapshot_id===snapshotId&&!next[h.label]&&h.actionable===false&&h.methodology_validated===false){next[h.label]=h.result;changed=true;}}return changed?next:previous;});},[savedHypotheses,snapshotId]);
    const [busy, setBusy] = useState(false);
    const rows: [
        string,
        number | null | undefined,
        LedgerMetric | undefined,
        string
    ][] = [['Enterprise Value', v.enterprise_value, ledger.ttm?.metrics.nopat, 'Inferido: flujos descontados con supuestos manuales'], ['− Deuda financiera', b.financial_debt?.value, b.financial_debt, ledger.balance.debt_scope], ['+ Caja total observada', b.cash?.value, b.cash, 'Supuesto heredado: toda la caja excedente. Caja operativa mínima pendiente'], ['+ Inversiones corrientes', b.investments_current?.value, b.investments_current, 'Saldo observado; carácter no operativo pendiente de validación económica'], ['− Minoritarios', b.nci?.value, b.nci, 'Sin dato no se presume cero'], ['Leases financieros', b.leases_finance?.value, b.leases_finance, 'Conciliar inclusión en deuda antes de deducir; evitar doble conteo']];
    const projection = result?.projection ?? v.projection;
    async function simulate() { if (!scenarioLoader)
        return; setNotice('');setBusy(true); setError(''); try {
        const r = await scenarioLoader(params);
        setResult(r);
        setCases(c => ({ ...c, [caseName]: r }));
    }
    catch (e) {
        setError(String(e));
        setResult(undefined);
    }
    finally {
        setBusy(false);
    } }
    async function save(){if(!result||!onSaveHypothesis)return;setBusy(true);setError('');try{await onSaveHypothesis(caseName,result);setNotice('Hipótesis guardada en esta cuenta local, vinculada al snapshot. No altera la valoración gobernante.');}catch(e){setError(String(e));}finally{setBusy(false);}}
    function exportScenario(){if(!result)return;try{downloadResearch(`${ledger.ticker}-${caseName}-${result.snapshot_id.slice(0,8)}.json`,scenarioExport(ledger.ticker,caseName,result),'application/json');}catch(e){setError(String(e));}}
    function selectCase(name: string) { setNotice('');setCaseName(name); setResult(cases[name]); setParams(cases[name]?.assumptions ?? base); setError(''); }
    const priorCount=(savedHypotheses??[]).filter(h=>h.snapshot_id!==snapshotId).length;
    return <section data-testid="valuation-workbench" className="space-y-5 border border-term-border rounded p-4"><h2 className="text-xl">{ledger.economic_model?"Diagnóstico heredado y expediente contable":"Del negocio al valor de la acción"}</h2><p className="text-term-warn">Valoración indicativa · sin recomendación habilitada. Un escenario no valida los datos ni la metodología.</p>
 <EconomicEvidence ledger={ledger}/><div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr><th className="text-left">Partida EV → equity</th><th>Valor en {ledger.currency}</th><th>Fecha y evidencia</th><th>Tratamiento</th></tr></thead><tbody>{rows.map(([label, val, metric, note]) => <tr className="border-t border-term-border" key={label}><td className="py-3">{label}</td><td>{amount(val, ledger.currency)}</td><td><Source metric={metric}/></td><td className="text-xs max-w-xs">{note}</td></tr>)}<tr><td>Equity definitivo</td><td>{amount(v.equity_value, ledger.currency)}</td><td colSpan={2}>Requiere todos los ajustes y supuestos acreditados</td></tr><tr><td>Acciones ordinarias vigentes / ADR</td><td>{amount(ledger.shares.outstanding.value, 'ordinarias')} / {ledger.shares.ordinary_per_listed_unit}:1</td><td><Source metric={ledger.shares.outstanding}/></td><td>No se sustituye por promedio diluido; verificar splits y equivalencia económica</td></tr><tr><td>Valor por título cotizado</td><td>{amount(v.fair_value_per_listed_unit_usd)}</td><td colSpan={2}>Sin valor final no se calcula margen de seguridad</td></tr></tbody></table></div>
 <div className="bg-term-panel2 p-3 rounded"><h3>Bloqueos específicos</h3><ul className="list-disc pl-5">{v.blocking_reasons.map((r, i) => <li key={i}>{r}</li>)}<li>Caja operativa/excedente e impuesto operativo normalizado pendientes.</li><li>WACC, crecimiento y ROIIC son supuestos manuales, no estimaciones sectoriales validadas.</li></ul></div>
 <div className="grid sm:grid-cols-3 gap-3">{[['Valor actual de flujos explícitos', amount(result?.explicit_pv ?? v.explicit_pv, ledger.currency)], ['Valor actual terminal', amount(result?.terminal_pv ?? v.terminal_pv, ledger.currency)], ['Peso del valor terminal', percent(result?.terminal_weight ?? v.terminal_weight)]].map(([label, value]) => <div className="border border-term-border rounded p-3" key={label}><p className="text-xs text-term-muted">{label} · {result ? 'hipótesis' : 'base'}</p><strong>{value}</strong></div>)}</div>
 <details><summary>Componentes del WACC y procedencia de supuestos</summary><p className="text-xs">Componentes de la base almacenada. Una hipótesis con WACC editado usa la tasa total introducida por el usuario, sin atribuirla a estos componentes.</p><dl className="grid sm:grid-cols-2 gap-2 text-sm p-3">{([['risk_free', 'Tasa libre de riesgo'], ['erp', 'Prima de riesgo'], ['ke', 'Costo del patrimonio'], ['kd_pre_tax', 'Costo de deuda antes de impuestos'], ['kd_after_tax', 'Costo de deuda neto'], ['equity_weight', 'Peso de patrimonio'], ['debt_weight', 'Peso de deuda'], ['tax_shield_proxy', 'Tasa fiscal proxy']] as const).map(([key, label]) => <div key={key}><dt className="text-term-muted">{label}</dt><dd>{percent(typeof v.wacc[key] === 'number' ? v.wacc[key] as number : null)}</dd></div>)}<div><dt>Beta asumida</dt><dd>{typeof v.wacc.beta === 'number' ? v.wacc.beta : 'No disponible'}</dd></div></dl><p className="text-xs">{String(v.assumptions.source ?? 'Fuente del supuesto no disponible')} · {String(v.assumptions.params_date ?? 'sin fecha')}</p>{typeof v.assumptions.source_url === 'string' && <a className="text-term-accent text-xs underline" href={v.assumptions.source_url} target="_blank" rel="noreferrer">Definición del motor y constantes heredadas</a>}</details>
 <details><summary>Cómo se construye el valor terminal</summary><p className="text-sm">NOPAT del año siguiente × (1 − g terminal / ROIIC terminal), dividido por (WACC − g terminal), y descontado diez años. Se exige WACC mayor que g. El ROIIC terminal heredado aproxima 2×WACC con límites 10%–18%; es un supuesto manual, no una validación sectorial.</p></details>
 <div><h3>Explorar escenarios por supuestos</h3><p className="text-sm text-term-muted">Conservador y optimista comienzan sin configurar. No se asignan probabilidades ni multiplicadores al Fair Value. Editar los parámetros expresa tu hipótesis; no una recomendación de GIIC.</p>
 <div className="flex gap-3 my-3">{['conservador', 'base', 'optimista'].map(c => <button key={c} className={'border p-2 rounded ' + (caseName === c ? 'text-term-accent' : '')} disabled={busy} onClick={() => selectCase(c)}>{c}{cases[c] ? ' · calculado' : ' · por configurar'}</button>)}</div>
 {scenarioLoader && v.enterprise_value != null ? <><div className="grid sm:grid-cols-4 gap-3">{([['wacc', 'WACC'], ['growth_initial', 'Crecimiento inicial'], ['growth_terminal', 'Crecimiento terminal'], ['roiic_initial', 'ROIIC inicial']] as const).map(([k, label]) => <label key={k} className="text-sm">{label} (%)<input className="block bg-term-bg border border-term-border rounded p-2 w-full" aria-label={`${label} (%)`} type="number" disabled={busy} step="0.1" value={Number((params[k] * 100).toFixed(5))} onChange={e => { setParams(p => ({ ...p, [k]: Number(e.target.value) / 100 })); setResult(undefined); setError('');setNotice(''); }}/></label>)}</div><button className="border border-term-accent text-term-accent p-2 rounded mt-3" disabled={busy} onClick={() => { void simulate(); }}>{busy ? 'Calculando…' : 'Calcular hipótesis'}</button></> : <p>Simulación no disponible: faltan datos admisibles o el servicio de escenarios de este entorno.</p>}
 {error && <p role="alert" className="text-term-warn">{error}</p>}{result && <p role="status">EV de la hipótesis: {amount(result.enterprise_value, result.currency)} · peso terminal {percent(result.terminal_weight)}. FV por acción: {amount(result.fair_value_per_listed_unit_usd)}. Sin cambios en la valoración almacenada.</p>}
 {notice&&<p role="status" className="text-term-accent">{notice}</p>}
 {result&&<div className="flex gap-3">{onSaveHypothesis&&<button className="workspace-button" disabled={busy} onClick={()=>{void save();}}>Guardar hipótesis privada</button>}<button className="text-term-accent underline" onClick={exportScenario}>Exportar hipótesis JSON</button></div>}
 {savedHypotheses&&<p className="text-xs text-term-muted">Hipótesis privadas guardadas: {savedHypotheses.length}. De snapshots anteriores: {priorCount}; no se aplican automáticamente a los datos actuales.</p>}
 {!!savedHypotheses?.length&&<details><summary>Historial privado de hipótesis ({savedHypotheses.length})</summary><table className="w-full text-xs"><thead><tr><th>Hipótesis</th><th>Guardada · CDMX</th><th>Snapshot</th><th>EV indicativo</th><th>Revisión</th></tr></thead><tbody>{savedHypotheses.map(h=>{const raw=h.created_at;const d=new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(raw)?raw:raw+'Z');const date=Number.isNaN(d.getTime())?'sin fecha':new Intl.DateTimeFormat('es-MX',{dateStyle:'short',timeStyle:'short',timeZone:'America/Mexico_City'}).format(d);return <tr key={h.id} className="border-t border-term-border"><td>{h.label}</td><td>{date}</td><td>{h.snapshot_id.slice(0,8)} · {h.snapshot_id===snapshotId?'actual':'anterior'}</td><td>{amount(h.result.enterprise_value,h.result.currency)}</td><td><button className="text-term-accent mr-2" disabled={h.snapshot_id!==snapshotId||busy} onClick={()=>{setCaseName(h.label);setResult(h.result);setParams(h.result.assumptions);setCases(p=>({...p,[h.label]:h.result}));setNotice('');}}>Cargar versión {h.label}</button><button className="text-term-muted" onClick={()=>downloadResearch(`${ledger.ticker}-${h.label}-${h.id.slice(0,8)}.json`,scenarioExport(ledger.ticker,h.label,h.result),'application/json')}>Exportar versión JSON</button></td></tr>;})}</tbody></table></details>}
 {!!Object.keys(cases).length && <table className="w-full text-sm my-3"><thead><tr><th>Caso del usuario</th><th>g inicial</th><th>WACC</th><th>ROIIC</th><th>EV indicativo</th><th>FV por acción</th></tr></thead><tbody>{Object.entries(cases).map(([name, r]) => <tr key={name}><td>{name}</td><td>{percent(r.assumptions.growth_initial)}</td><td>{percent(r.assumptions.wacc)}</td><td>{percent(r.assumptions.roiic_initial)}</td><td>{amount(r.enterprise_value, r.currency)}</td><td>{amount(r.fair_value_per_listed_unit_usd)}</td></tr>)}</tbody></table>}
 </div>
 {result?.sensitivity && <details><summary>Sensibilidad mecánica del EV · no escenario económico</summary><p className="text-xs">WACC ±1 punto y crecimiento terminal ±0,5 puntos. No se interpreta como probabilidad ni rango profesional de Fair Value.</p><table className="w-full text-sm"><thead><tr><th>WACC</th><th>g terminal</th><th>EV ({ledger.currency})</th></tr></thead><tbody>{result.sensitivity.map((c, i) => <tr key={i}><td>{percent(c.wacc)}</td><td>{percent(c.growth_terminal)}</td><td>{c.enterprise_value == null ? c.reason : amount(c.enterprise_value, ledger.currency)}</td></tr>)}</tbody></table></details>}
 {!!projection.length && <div><h3>FCFF y financiación por año · {result ? 'hipótesis calculada' : 'base almacenada'}</h3><p className="text-xs">Proyección inferida de supuestos; no importes observados. Déficit = max(−FCFF, 0), antes de financiación, dividendos o vencimientos.</p><div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr><th>Año</th><th>g</th><th>ROIIC</th><th>NOPAT</th><th>Reinversión</th><th>FCFF</th><th>Déficit</th></tr></thead><tbody>{projection.map(p => <tr key={p.year} className="border-t border-term-border"><td>{p.year}</td><td>{percent(p.growth)}</td><td>{percent(p.roiic_assumed)}</td><td>{amount(p.nopat, ledger.currency)}</td><td>{amount(p.reinvestment, ledger.currency)}</td><td className={p.fcff < 0 ? 'text-term-warn' : ''}>{amount(p.fcff, ledger.currency)}</td><td>{amount(Math.max(-p.fcff, 0), ledger.currency)}</td></tr>)}</tbody></table></div></div>}
 </section>;
}
