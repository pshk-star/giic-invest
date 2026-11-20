# Incremento: evidencia del puente y financiación del crecimiento

Continuación de `7ea5e97` según las prioridades del [Issue #3](https://github.com/pshk-star/giic-invest/issues/3). La coordinación de futuras entregas queda recogida en `AGENTS.md`. No se suben ramas, ni se hace merge, despliegue o cambios productivos.

## Comportamiento visible

Research presenta un resumen ejecutivo con ventas, utilidad, flujo libre, deuda, ROIC y estado del valor por acción. El balance y las reconstrucciones conservan sus fuentes y fórmulas en un detalle desplegable separado. Los períodos de flujo y de saldo se identifican por separado.

El puente EV→equity ahora enumera cuatro controles independientes: cobertura de deuda, saldo de inversiones corrientes, minoritarios y clasificación de leases financieros. Cada control conserva moneda, período, calidad y fuentes. «Saldo disponible» acredita un dato contable; no certifica su tratamiento económico. Se conservan las reglas de admisión previas: un lease positivo requiere conciliar inclusión en deuda; no se añade otra vez ni se presume cero un dato ausente.

La proyección muestra la financiación implícita cuando la reinversión supera el NOPAT. El diagnóstico suma FCFF negativos nominales sin compensarlos con años positivos posteriores. No se identifica esa suma con un saldo de caja proyectado ni con una necesidad definitiva de préstamo: faltan caja operativa mínima, deuda venciente, intereses de financiación nueva, dividendos, recompras, emisiones y capacidad de crédito.

## NVDA: evidencia y límites concretos

Con las fuentes incorporadas al 20/11/2026, balance de 25/10/2026:

| Ajuste | Millones USD | Estado |
|---|---:|---|
| Caja | 29.089 | Reportada; política de excedente aún no validada |
| Deuda identificada | 32.371 | Cobertura corriente/no corriente disponible; no resuelve clasificación de leases |
| Inversiones corrientes | 24.423 | Saldo disponible, no se presenta erróneamente como faltante |
| Minoritarios | — | No acreditados; no se presume cero |
| Leases financieros | — | Falta saldo/clasificación e inclusión/exclusión en deuda |

Con los **supuestos heredados y sin modificarlos**, g inicial 25% y ROIIC 15% implican reinversión/NOPAT de **166,6667%**. La proyección arroja FCFF negativos en años 1–4, cuya suma nominal es **USD 451.359.111.772,01**. La capacidad de financiarlos no está acreditada. El motor no oculta ese déficit ni aumenta ROIIC para eliminarlo.

EV diagnóstico **USD 2.369.595.486.945,25**; equity definitivo y FV por acción siguen ausentes. La paridad contra la evidencia de `7ea5e97` confirma EV, equity y valores por acción **idénticos para los cinco emisores**. Se cambiaron explicación y controles desglosados, no tasas, supuestos, proyecciones ni cifras para acercarlas al mercado. Impuesto operativo, caja excedente, derechos sobre equity y supuestos económicos siguen pendientes de validación profesional.

Fuentes oficiales accesibles:
- [NVDA: comunicado Q3 FY2027](https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-third-quarter-fiscal-2027).
- [NVDA: estados originales PDF](https://nvidianews.nvidia.com/_gallery/download_pdf/6afcc55b3d633299c104d103/), SHA-256 `9a18609509e46dd846f7e1f9bc18445807f332314ff28c1d27b329082dab3813`.
- [SEC companyfacts NVDA](https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json).

## Comprobación real y reproducibilidad

Se repitió la ingesta real HTTPS de 21 originales para NVDA, TSM, META, PFE y ASML, con escritura local SQLite atómica. API/JWT y navegador son reales y locales; se comprobó de nuevo persistencia tras dos arranques. La nueva vista ejecutiva y los controles se verifican contra la respuesta API, no contra texto estático favorable. La prueba de rutas de la aplicación conserva su transporte Supabase simulado y se identifica separadamente. Supabase/RLS/Cloudflare productivos siguen sin demostrarse.

Los comandos de [reproducción existentes](ENTREGA_LEDGER_FINANCIERO.md#reproducir-y-abrir-la-experiencia) permanecen válidos. Nuevos módulos: `backend/app/research/valuation_explanation.py` y `frontend/src/components/FinancialExecutiveView.tsx`. Evidencia financiera: [valuation-readiness-2026-11-20.json](evidence/valuation-readiness-2026-11-20.json).

Validación: **558 backend aprobadas, 15 omitidas; 355 frontend; build TypeScript/Vite correcto**. Las omisiones no se cuentan como evidencia de servicios. Cuatro regresiones financieras nuevas distinguen ausente/cero explícito, leases positivos y doble conteo, FCFF negativos sin neteo temporal y ausencia de certificación de solvencia. Se conserva el bloqueo de recomendaciones y el PR #2 aprobado.

La evidencia textual accesible para revisión remota se publica en el Issue #3. El commit permanece local mientras no se confirme que subir código no disparará Cloudflare.
