import {financialCsv,downloadResearch} from '../core/research-export';
import { useState } from 'react';
import type { FinancialLedger, LedgerMetric, LedgerPeriod } from '../core/financial-ledger';
import { amount, percent } from '../workspace/types';
export function FinancialStatements({ ledger,snapshotId }: {
    ledger: FinancialLedger;
    snapshotId?:string;
}) {
    const [tab, setTab] = useState('income');
    const periods = [...ledger.annual_history, ...(ledger.ttm ? [{ ...ledger.ttm, method: 'TTM' }] : [])];
    const rows: Record<string, [
        string,
        string
    ][]> = { income: [['revenue', 'Ventas reportadas'], ['ebit', 'Resultado operativo'], ['net_income', 'Utilidad neta'], ['net_margin', 'Margen neto'], ['nopat', 'NOPAT con tasa efectiva · proxy']], cash: [['ocf', 'Efectivo de operaciones'], ['capex', 'CAPEX pagado · salida'], ['fcf', 'CFO menos CAPEX'], ['reinvestment', 'Reinversión · proxy de NWC'], ['fcff', 'FCFF contable · proxy'], ['fcfe', 'FCFE · financiación identificada']], capital: [['capital_closing', 'Capital invertido al cierre · proxy'], ['average_ic', 'Capital invertido medio · proxy'], ['roic', 'ROIC del período · proxy'], ['roiic', 'ROIIC observado · sin truncado']] };
    function metric(p: LedgerPeriod, key: string): LedgerMetric | undefined {
        if (key === 'capital_closing')
            return (p as LedgerPeriod & {
                capital_closing?: LedgerMetric;
            }).capital_closing;
        if (key === 'net_margin') {
            const n = p.metrics.net_income?.value, r = p.metrics.revenue?.value;
            return { value: n != null && r ? n / r : null, unit: 'ratio', quality: 'derived', definition: 'Utilidad neta / ventas del mismo período', inputs: [], sources: [], notes: [] };
        }
        return p.metrics[key];
    }
    return <section data-testid="financial-statements" className="border border-term-border bg-term-panel rounded-xl p-4 space-y-3"><div className="flex justify-between gap-3"><h3 className="text-lg">Estados financieros comparables</h3><button className="text-term-accent text-sm" onClick={()=>downloadResearch(`${ledger.ticker}-financials-${ledger.as_of}.csv`,financialCsv(ledger,snapshotId),'text/csv;charset=utf-8')}>Exportar estados CSV</button></div><p className="text-xs text-term-muted">Importes en millones de {ledger.currency}; ratios en %. Cierres fiscales, sin mezclar monedas. * indica reconstrucción o proxy; no validación profesional.</p><div className="flex gap-3">{[['income', 'Resultados'], ['cash', 'Flujo de caja'], ['capital', 'Capital y rentabilidad']].map(([key, name]) => <button key={key} className={'border border-term-border rounded px-3 py-2 ' + (tab === key ? 'text-term-accent bg-term-panel2' : 'text-term-muted')} onClick={() => setTab(key)}>{name}</button>)}</div><div className="overflow-x-auto"><table className="w-full text-xs"><thead><tr><th className="text-left">Métrica</th>{periods.map((p, i) => <th key={i} className="p-2" title={`${p.start} → ${p.end}`}>{p.method === 'TTM' ? 'TTM al' : 'FY'}<br />{p.end}</th>)}</tr></thead><tbody>{rows[tab].map(([key, label]) => <tr key={key} className="border-t border-term-border"><th className="text-left font-normal p-2">{label}</th>{periods.map((p, i) => { const m = metric(p, key); return <td key={i} className="p-2 text-right font-mono" title={m?.definition}>{m?.value == null ? '—' : m.unit === 'ratio' ? percent(m.value) : amount(m.value / 1e6, '')}{m?.quality === 'estimated' ? ' *' : ''}</td>; })}</tr>)}</tbody></table></div><p className="text-xs text-term-muted">Cada período conserva fecha de apertura/cierre y fuentes. El detalle de fórmulas y documentos está desplegable debajo. Un guion significa dato ausente, nunca cero.</p></section>;
}
