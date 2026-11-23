import {amount} from '../workspace/types';

type Evidence={value:number|null;status?:string;quality?:string;unit?:string;currency?:string;period_end?:string;
 source_url?:string;source_sha256?:string;sources?:{url?:string}[]};
export type BridgeAnalysis={currency:string;period_end:string;admissible:boolean;pending:string[];
 identified_debt_and_leases_subtotal?:number|null;lease_inclusion?:boolean|null;
 evidence:Record<string,Evidence>;debt:Evidence;finance_leases:Evidence;point_shares:Evidence;
 eps_dilution_increment:Evidence;steps:Record<string,Record<string,number|string|null>>};

const names:Record<string,string>={cash:'Caja y equivalentes',cash_including_restricted:'Caja total, incluida restringida',
 restricted_cash_current:'Caja restringida corriente',restricted_cash_noncurrent:'Caja restringida no corriente',
 restricted_investments_total:'Inversiones restringidas totales',restricted_investments_current:'Inversiones restringidas corrientes',
 restricted_investments_noncurrent:'Inversiones restringidas no corrientes',investments_current:'Inversiones corrientes',
 investments_noncurrent:'Inversiones no corrientes',equity_method_investments:'Inversiones por participación',
 financial_debt_total:'Deuda financiera total reportada',debt_current:'Toda la deuda corriente',debt_noncurrent:'Deuda no corriente',
 long_term_debt_current:'Porción corriente de deuda a largo plazo',short_borrowings:'Préstamos a corto plazo',commercial_paper:'Papel comercial emitido',
 debt_fair_value:'Valor razonable divulgado de deuda a largo plazo',finance_leases:'Leases financieros',finance_leases_current:'Leases financieros corrientes',
 finance_leases_noncurrent:'Leases financieros no corrientes',operating_leases:'Leases operativos',operating_leases_current:'Leases operativos corrientes',
 operating_leases_noncurrent:'Leases operativos no corrientes',minorities:'Intereses minoritarios',preferred_equity:'Acciones preferentes',shares_balance:'Acciones al cierre del balance'};
const status=(m:Evidence)=>m.status==='observed_scoped'?'Observado · ámbito específico':m.status==='observed'||m.quality==='reported'?'Observado':m.value==null?'No acreditado':'Derivado · verificar alcance';

export function EquityBridge({data:d}:{data:BridgeAnalysis}){
 const cards:[string,Evidence][]=[['Deuda identificada · puede ser subtotal',d.debt],['Leases financieros · verificar inclusión',d.finance_leases],
 ['Caja observada · no equivale a excedente',d.evidence.cash],['Acciones puntuales · no plenamente diluidas',d.point_shares]];
 return <section data-testid="equity-bridge" className="border border-term-border rounded-xl p-4 space-y-4">
  <header><h3 className="text-lg">Del negocio a los accionistas</h3><p className="text-sm">Balance {d.period_end} · {d.currency}. Cada ajuste necesita evidencia económica además del saldo contable.</p></header>
  <div className="grid md:grid-cols-2 xl:grid-cols-4 gap-3">{cards.map(([label,m])=><div key={label}><p className="text-xs">{label}</p><strong>{amount(m?.value,m?.unit==='shares'?'acciones':d.currency)}</strong><p className="text-xs">{m?.period_end??'Sin fecha'} · {status(m)}</p></div>)}</div>
  <p className="text-sm">Deuda y leases identificados sin duplicar: {amount(d.identified_debt_and_leases_subtotal??null,d.currency)}. {d.lease_inclusion===false?'Los leases figuran en otras cuentas de pasivo y se concilian separadamente.':'La inclusión de leases no está acreditada.'} Este subtotal no certifica el total de obligaciones.</p>
  <p className="text-sm">Dilución histórica EPS: {amount(d.eps_dilution_increment.value,'acciones')}. Es la diferencia de promedios ponderados del mismo período; no se usa como número actual de acciones diluidas. Faltan inventario de premios/opciones, strikes, vesting y derechos de las clases.</p>
  {Object.keys(d.steps).length>0&&<div className="overflow-x-auto"><table className="w-full text-xs"><thead><tr><th>Escenario</th><th>EV</th><th>Caja observada</th><th>Reserva operativa supuesta</th><th>Excedente condicionado</th><th>Deuda identificada</th><th>Equity completo</th><th>Valor por acción</th></tr></thead><tbody>{Object.entries(d.steps).map(([name,s])=><tr key={name} className="border-t border-term-border"><td>{name}</td>{['enterprise_value','cash_observed','operating_reserve_assumption','cash_excess_conditional','debt_identified_carrying','equity_value','fair_value_per_share'].map(key=><td key={key}>{typeof s[key]==='number'?amount(s[key] as number,d.currency):'Pendiente'}</td>)}</tr>)}</tbody></table><p className="text-xs">La reserva de caja es una hipótesis del escenario, no una cifra declarada por el emisor. No se suman inversiones sin conciliar restricciones, naturaleza y tributación.</p></div>}
  <details><summary>Fuentes y conciliación de ajustes</summary><div className="overflow-x-auto"><table className="w-full text-xs"><thead><tr><th>Partida</th><th>Importe</th><th>Estado</th><th>Fecha</th><th>Original</th></tr></thead><tbody>{Object.entries(d.evidence).map(([key,m])=><tr key={key} className="border-t border-term-border"><td>{names[key]??key}</td><td>{amount(m.value,m.unit==='shares'?'acciones':d.currency)}</td><td>{status(m)}</td><td>{m.period_end??'—'}</td><td>{(m.source_url??m.sources?.[0]?.url)?<a className="text-term-accent" href={m.source_url??m.sources?.[0]?.url} target="_blank" rel="noreferrer">Documento oficial</a>:'No acreditado'}</td></tr>)}</tbody></table></div></details>
  <details open><summary>Qué impide cerrar el puente</summary><ul className="list-disc pl-5 text-sm">{d.pending.map(p=><li key={p}>{p}</li>)}</ul></details>
  <p className="text-sm">Fair Value final y recomendaciones bloqueados. Un subtotal del puente no es valor del patrimonio.</p>
 </section>;
}
