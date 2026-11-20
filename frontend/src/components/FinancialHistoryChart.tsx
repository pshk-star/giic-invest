import type { FinancialLedger } from '../core/financial-ledger';
import { amount } from '../workspace/types';
export function FinancialHistoryChart({ ledger }: {
    ledger: FinancialLedger;
}) {
    const history = ledger.annual_history;
    const series = [['revenue', 'Ventas FY', '#56b6f7'], ['ocf', 'CFO FY', '#68d5ad'], ['fcf', 'FCF FY', '#e5ba67']];
    const values = history.flatMap(p => series.map(([k]) => p.metrics[k]?.value).filter((v): v is number => v != null && Number.isFinite(v)));
    if (history.length < 2 || !values.length)
        return <p>Sin historia anual comparable suficiente para graficar.</p>;
    const min = Math.min(0, ...values), max = Math.max(1, ...values), range = max - min;
    const x = (i: number) => 75 + i * 650 / (history.length - 1);
    const y = (v: number) => 185 - (v - min) / range * 150;
    return <section data-testid="financial-history" className="border border-term-border rounded p-4"><h3>Cómo ha evolucionado el negocio</h3><p className="text-xs text-term-muted">Ejercicios fiscales reportados; {ledger.currency}. No se anualizan trimestres ni se inventan puntos ausentes.</p><svg viewBox="0 0 780 225" role="img" aria-label={`Historia de ventas y flujo de caja de ${ledger.ticker}`} className="w-full"><line x1="75" x2="730" y1={y(0)} y2={y(0)} stroke="#526073"/><text x="0" y="35" fill="#8e9bac" fontSize="11">{amount(max / 1e9, 'mil M')}</text><text x="0" y="190" fill="#8e9bac" fontSize="11">{amount(min / 1e9, 'mil M')}</text>{series.map(([key, label, color]) => { let path = ''; let active = false; history.forEach((p, i) => { const v = p.metrics[key]?.value; if (v == null) {
        active = false;
        return;
    } path += `${active ? 'L' : 'M'} ${x(i)} ${y(v)} `; active = true; }); return <g key={key}><path d={path} fill="none" stroke={color} strokeWidth="2.5"/>{history.map((p, i) => { const v = p.metrics[key]?.value; return v == null ? null : <circle key={p.end} cx={x(i)} cy={y(v)} r="4" fill={color}><title>{label} · {p.end}: {amount(v, ledger.currency)}</title></circle>; })}</g>; })}{history.map((p, i) => <text key={p.end} x={x(i)} y="215" textAnchor="middle" fill="#8e9bac" fontSize="11">{p.end}</text>)}</svg><div className="flex gap-5 text-xs">{series.map(([k, l, c]) => <span key={k} style={{ color: c }}>● {l}</span>)}</div></section>;
}
