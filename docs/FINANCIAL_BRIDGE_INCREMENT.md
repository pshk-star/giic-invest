# Puente patrimonial y capital por moneda — continuación de e766eb8

Este incremento no completa la certificación financiera universal. Implementa
componentes y evidencia nuevos, sin convertir hipótesis en datos acreditados.

## Resultado sobre los mismos 43 emisores

| Estado | e766eb8 | Incremento |
|---|---:|---:|
| Rango por acción admisible | 0 | 0 |
| Diagnóstico con escenarios | 19 | 20 |
| Bloqueado antes de escenarios comunes | 24 | 23 |

43 ejecuciones completadas, sin fallos técnicos ni nuevos emisores. ASML pasó a
diagnóstico al disponer de curva EUR. Ninguna empresa pasa a valoración admisible
por acción; las 43 mantienen ese bloqueo. Hay 60 escenarios matemáticos, no 60
valoraciones profesionales. Fair Value validado y recomendaciones permanecen nulos.

## Funcionalidad incorporada

- `capital_structure.py`: deuda contable/subtotal/valor razonable, leases y su
  inclusión, caja y restricciones, inversiones y origen de las cantidades. El
  lector reconoce un ámbito tipado de ubicación contable sin admitir dimensiones
  arbitrarias como totales consolidados. No modifica el parser del piloto NVDA.
- Caja excedente y déficit de reserva; inversiones no operativas netas de impuesto
  con inventario no solapado; deuda y leases contados una sola vez. Son componentes
  que requieren entradas completas, no supuestos de que los faltantes son cero.
- Dilución por RSU y treasury-stock de opciones. El promedio histórico EPS se
  conserva aparte. El puente admite un denominador diluido solo con inventario
  fechado de premios, fuente, moneda y capitalización del mismo cierre. Una cifra
  de portada posterior no sustituye al cierre sin roll-forward de caja/patrimonio.
- `currency_capital.py`: perfiles por moneda, FX con dirección/fecha/fuente y
  capitalización nativa para WACC. ADR y FX se aplican una vez. El precio USD no se
  mezcla directamente con deuda EUR/TWD. Sin FX verificado no se muestra WACC nativo.
- EUR: curva nominal spot AAA a 10 años del BCE, 20/11/2026, tasa continua observada
  3,3607776552%, efectiva anual `exp(r)-1` = 3,4178897956%. ERP/betas sectoriales
  siguen siendo proxies globales/EE. UU. identificados, no estimaciones de ASML.
  TWD continúa bloqueado sin curva local verificada; no se reutiliza Rf USD.
- Research y Valoración muestran datos, estados observado/derivado/no acreditado,
  fuentes, fechas, acciones puntuales, dilución histórica y pasos pendientes del
  puente, sin sustituir las pantallas existentes.

MSFT (30/09/2026): deuda LT incluida su parte corriente USD 35.481 millones;
leases financieros USD 70.973 millones presentados en otras cuentas de pasivo y
conciliados corriente/no corriente. Subtotal identificado sin duplicación:
USD 106.454 millones, **no deuda total certificada**. Inversiones restringidas
USD 12.600 millones (4.000 corrientes, 8.600 no corrientes). No se suman como liquidez libre.

META: caja restringida corriente USD 597 millones y no corriente USD 12.535 millones.
Portada del 16/10/2026: 2.214.472.367 acciones A y 341.768.886 B; suma 2.556.241.253,
sin certificar equivalencia económica o dilución puntual. No se usa esa suma como
denominador admisible del balance de septiembre. El adapter no certifica el total
de deuda/leases, impuestos sobre inversiones ni otros derechos materiales.

Los bloqueos son límites de conciliación/certificación del adapter; un campo no
incorporado no significa que el emisor no lo haya divulgado. El modelo conserva
sus hipótesis históricas anteriores. Además, detecta déficit de reserva operativa
en t=0 y deja de confundir la reserva inicial con la requerida para t+1; no cambia
crecimiento/ROIIC para financiar escenarios ni recalibra valores al mercado.

## Reproducción local

Los originales almacenados fueron comprobados por SHA y releídos; no se afirma
una nueva descarga de estados para los 43 emisores. Solo se capturó una nueva curva
EUR oficial. La publicación es investigación incremental local, no feed productivo.

```bash
export ENVIRONMENT=development
export DATABASE_URL=sqlite:////ruta/giic-local.sqlite
export PYTHONPATH=backend
python -m app.jobs.research_universe --reconcile-stored --tickers MSFT META
python -m app.jobs.research_universe --reconcile-stored
python -m pytest backend/tests -q
npm --prefix frontend test
npm --prefix frontend run build
GIIC_WORKSPACE_CREDENTIALS=/ruta/cuenta-prueba.json npm --prefix frontend run test:bridge:real
GIIC_WORKSPACE_CREDENTIALS=/ruta/cuenta-prueba.json npm --prefix frontend run test:workspace:real
python scripts/verify_universe_replay.py --bundle /ruta/public-research-replay.json.gz
python scripts/verify_economic_scenarios.py --database /ruta/giic-local.sqlite --output-dir /tmp/piloto
```

La prueba de navegador usa API/JWT/SQLite reales, verifica originales MSFT/META por
SHA y no intercepta transporte. El recorrido de cartera utiliza posiciones
sintéticas aisladas que se restauran. Replay offline recompone 43 investigaciones
y 60 escenarios; no reaudita documentos. El piloto NVDA se recompone exactamente.
Detalle por emisor: `docs/evidence/universe-bridge-2026-11-23.json`.

Faltan para admitir valores por acción: alcance integral de deuda y financiación,
inversión no monetaria de leases, caja excedente/restringida, valor/naturaleza/efecto
fiscal de inversiones, minoritarios/otros derechos, inventario de dilución y
roll-forwards. Para TWD falta también perfil nativo de descuento. No hay push,
merge, despliegue, migraciones productivas ni modificación de producción.
