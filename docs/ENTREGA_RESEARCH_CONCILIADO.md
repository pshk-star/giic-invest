# GIIC — primer incremento de Research conciliado

19 de noviembre de 2026. Rama de trabajo: `feat/research-financial-reconciliation`, basada en el SHA aprobado `69819ae3cca1ecebe9a3708568de86ee8a556586`. Sin merge, despliegue o migraciones productivas. El PR #2 no se modifica.

## A. Estado funcional real, sin repetir la auditoría P0

Este inventario distingue código disponible, lecturas reales y funcionamiento productivo. Main continúa en `5c4f6e3`: que una capacidad esté en la rama aprobada no demuestra que esté activa en producción.

| Capacidad | Clasificación | Qué existe y evidencia / límite concreto |
|---|---|---|
| Lectura de fundamentales y cotizaciones | Funcional con datos reales | Lectura de Supabase de las cinco empresas y companyfacts SEC recuperados hoy; el job read-only obtiene cotizaciones de 2026-11-18. No demuestra que todos los campos estén conciliados o actuales. |
| Investigación de empresa | Parcialmente funcional | `Ficha.tsx`, `FinancialFiche.tsx` e historia anual real de seis ejercicios en las cinco filas persistidas. ROIC y EV/EBITDA estaban null en las cinco; no hay una ficha profesional completa de EBITDA, leases y capital. Este incremento añade evidencia y conciliación por métrica. |
| Comparables | Parcialmente funcional | Medianas del sector y comparación limitada del scanner. No hay normalización completa de períodos/industria ni una selección profesional de competidores. No se presenta como resuelto. |
| Ranking y búsqueda de oportunidades | Parcialmente funcional | Scanner multifactor real, búsqueda y comparación limitada en `OpportunityScanner.tsx`; `/opportunities` usa el ranking persistido y mantiene el aviso no accionable. Filtros completos por industria, crecimiento, valoración, rentabilidad y riesgo no están integrados como producto terminado. |
| Panorama integrado de índices/mercados | No implementada como capacidad completa | Dashboard actual se concentra en patrimonio y scanner. Existen lecturas SPY/QQQ e históricos reutilizables, pero no un panorama de mercado equivalente a Koyfin. |
| DCF, escenarios y sensibilidades | Parcialmente funcional | El motor aprobado calcula con datos reales y publica bajo controles P0. WACC, capital, ROIIC y escenarios aún contienen estimaciones/políticas pendientes. Una corrida real hoy produjo cinco candidatos, todos en revisión y no accionables. Este incremento bloquea además las bases con fechas antiguas detectadas. |
| Advisor y simulaciones de asignación | Parcialmente funcional | Existen orquestador, concentración, límites y conexiones con posiciones/fuentes. P0 bloquea recomendaciones por metodología. País/geografía no están completos y riesgo/correlaciones dependen de suficientes precios. No se certificó la cuenta real del usuario en esta entrega. |
| Posiciones, coste y P&L | Parcialmente funcional como producto global | `portfolio-tx`, Portfolio y P3.0 derivan posiciones/P&L desde transacciones; existen distribuciones y simulación. Benchmark agregado, evolución, FX y cobertura histórica no se consideran terminados. No se inventaron operaciones ni costes para la demo. |
| Conciliación automática integrada | Implementada en este incremento; cobertura todavía parcial | El parser EDGAR y enriquecimiento adjuntan evidencia por métrica a JSON existente; el job de valoración contrasta los inputs y Research consume el reporte. No sustituye la conciliación detallada de deuda/leases/acciones ni un adaptador IR trimestral para todos los emisores. |
| Datos de ejemplo / demostraciones | Mock o demostración cuando se indica | Existen proveedores Sample y fixtures. La demo nueva usa cifras oficiales reales y fundamentales persistidos reales, pero Auth/REST local simulados. Lo declara en un banner y en su manifest; no es una validación de producción ni utiliza una cartera inventada. |

Lectura real de fundamentales, sin escritura: https://github.com/pshk-star/giic-invest/actions/runs/44577176860. Las cinco filas tenían seis registros anuales; TSM seguía anclada en FY2024. No se deduce actualidad de que una API responda 200.

## B. Tres obstáculos prioritarios

1. **No hay una base de investigación cuya evidencia, discrepancias y dependencia con la valoración sean visibles y automáticas.** El usuario no puede distinguir un dato oficial, una réplica de proveedor, un período diferente o un input antiguo. Primera entrega: capa y recorrido descritos abajo.
2. **El cálculo todavía depende de balances/acciones heterogéneos y falta cerrar el puente económico de flujos/capital.** Sin balance común, deuda/caja/leases y denominadores verificables, presentar un FV profesional sería prematuro. Requiere corregir inputs, no aproximar el resultado al mercado.
3. **El recorrido utilizable está fragmentado y no puede activarse todavía con seguridad operativa.** Filtros/mercados/portfolio no están completos; además falta confirmar Cloudflare, aplicar las migraciones autorizadamente y asegurar renovación del feed. Se reutilizarán las pantallas existentes, sin reconstruir la arquitectura.

## C. Código entregado para el primer obstáculo

- `backend/app/research/financial_reconciliation.py`: observaciones oficiales US GAAP/IFRS, moneda/unidad, duración o instantáneo, filing/documento, contraste y efectos sobre cálculos. Cero y ausente se distinguen; se rechazan valores no finitos, publicaciones futuras y contextos contradictorios.
- Comparación anual exige misma duración/inicio, cierre, moneda y unidad. Sin inicio del FY del proveedor, se declara no comparable. Para TTM se conserva la ventana admitida por P0 y se reconstruyen los trimestres desde los companyfacts originales para contrastar los importes usados; no basta con sumar el propio log ni se modifica el selector gobernante. Una regresión probó que un log alterado pero internamente consistente no pasa como referencia oficial.
- No se supone que SEC y EODHD sean dos fuentes primarias independientes. Un contraste coincidente no equivale a validación económica.
- No se inventa una tolerancia porcentual financiera: acciones se comparan exactamente; importes solo admiten ruido numérico relativo de 1e-12. Sin precisión documental no se declara una diferencia de 0,5% aceptable. El residual se muestra para investigar definiciones/perímetro, no para acusar de error a un proveedor.
- Reconstrucción de FCF anual/TTM y márgenes bruto, operativo y neto solo con datos oficiales comparables. Se conserva la fórmula; CFO−CAPEX no se etiqueta como FCFF.
- Integración automática en `parse_companyfacts`, `enrich_one/enrich_scan_payloads` y `valuation_engine_run.run`. El scanner ya serializa `Fundamentals` con `asdict`; no se crea otra base de datos ni otro motor. No se agrega ninguna migración.
- Reporte también en el payload de valoración existente. Un input usado con fecha antigua, discrepancia o ambigüedad bloquea el FV afectado. El candidato queda como diagnóstico; el modelo disponible, FV vigente, margen y escenarios quedan deshabilitados cuando corresponde. Un problema de un emisor no invalida automáticamente las otras empresas.
- **Nueva regla explícita de este incremento:** balance/acciones usados por el motor con más de 185 días se rechazan para esa valoración. Es una barrera de admisión conservadora y revisable, no una corrección de los saldos ni un supuesto económico. Su aplicación a shares no prueba que haya habido emisión/split; exige revisar el denominador vigente. No se atribuye esta regla al alcance ya aprobado de P0.
- `CompanyResearch` carga una vez la valoración para la ficha y Fair Value; usa el reporte del mismo payload si existe y, si no, la evidencia de fundamentales. La investigación puede seguir disponible cuando el FV caduca o el feed falla. Conservar investigación fechada no revive un FV anterior ni promueve una parcial.
- Fallos independientes en scanner/precio/fundamentales/identidad se identifican, sin ocultar automáticamente toda la empresa. Se corrigen respuestas tardías al cambiar de ticker. El botón Actualizar reintenta realmente la lectura.
- Enlaces activos: estados financieros → valoración → riesgos → cartera → contexto de decisión. Los bloqueos financieros aparecen también en Riesgos; se elimina el mensaje verde de ausencia de riesgos cuando simplemente no hay suficientes señales.

No se modificaron Rf, ERP, beta, FX, ROIIC ni fórmulas/proyecciones para ajustar ningún FV. `valuation_engine.py` y las migraciones 0013/0014 no cambian. `METHODOLOGY_VALIDATED=False` permanece.

### Límite de la primera entrega

Se entrega una capacidad usable de investigación y un control integrado, no el cierre de toda la validación financiera. Deuda/leases solo se muestran cuando hay un total explícito mapeado; no se suman componentes ambiguos. NWC, FCFF/FCFE observado, ROIC/ROIIC y WACC fundamentado siguen pendientes. `valuation_blocked=false` significa que este reporte no añadió un bloqueo; nunca significa «valoración validada». Cada métrica señala si se comprobó su uso como input o si no quedó certificado.

## D. Demostración y evidencia real

### Obtención y trazabilidad

- SEC companyfacts: HTTP 200 para NVDA, TSM, META, PFE y ASML el 19 de noviembre. URLs y SHA-256 en `docs/evidence/research-five-2026-11-19.json`.
- `backend/tests/fixtures/research_official_excerpts.json` conserva observaciones exactas seleccionadas de esos documentos, no cifras sintéticas. Las pruebas reconstruyen cifras literales y FCF independientemente de la vista.
- Nueva corrida del motor aprobado, **write=false, insertadas=0**: https://github.com/pshk-star/giic-invest/actions/runs/44578245033. Run_id `84997273-40b6-4baa-8310-900eb8aea000`. Se reutilizan esos inputs para contrastar la rama local; no se presenta como una ejecución del código nuevo en GitHub.

| Emisor | Ingresos oficiales de la observación seleccionada | FCF anual reconstruido | Base/currency | Candidato P0 de hoy, NO admitido por la nueva capa |
|---|---:|---:|---|---:|
| NVDA | 215.938 millones | 96.676 millones | FY terminado 2026-01-25, USD | US$151,11 |
| TSM | 2.894.307,7 millones | 870.170,6 millones | FY2024, TWD, antiguo | US$309,47 |
| META | 200.966 millones | 46.109 millones | FY2025, USD | US$567,93 |
| PFE | 62.579 millones | 9.075 millones | FY2025, USD | US$51,46 |
| ASML | 32.667,3 millones | 11.084,9 millones | FY2025, EUR | US$613,98 |

Los ingresos/FCF son nativos, no cifras por ADR ni conversiones a USD. Los cinco candidatos quedan bloqueados por antigüedad de alguno de los inputs usados: NVDA usa saldos/acciones anclados en enero de 2026; TSM, PFE y ASML en diciembre de 2025; META conserva deuda/acciones de diciembre de 2025 aunque otros saldos sean más recientes. El reporte identifica fecha y dependencia exactas. En PFE, el contraste TTM reconstruido desde SEC da ingresos de USD 63.625 millones frente a USD 63.624 millones usados: residual de USD 1 millón. Se registra como discrepancia pendiente, no como error financiero material demostrado; redondeo o clasificación requieren evidencia documental antes de aceptarlo. No se da por resuelta una discrepancia porque el cálculo produzca un número.

### TSM y ASML: contraste documental, sin mezclar períodos

- TSM: el companyfacts recuperado no aporta ingresos posteriores a FY2024 en los conceptos nativos utilizados. El reporte lo marca antiguo. Se recuperó también HTTP 200 el estado oficial Q3 2026:
  https://investor.tsmc.com/english/encrypt/files/encrypt_file/reports/2026-10/3a94d1034b9e6b22446b674f7aaf3d088a12a193/FS.pdf
- Su balance al 2026-09-30 presenta caja y equivalentes de **NTD 3.621.894 millones** (primera página). El informe contiene columnas USD de conveniencia y NTD: no son dos saldos a sumar ni dos fuentes independientes. El estado de flujos identifica 9M/YTD y trimestres: no se sumarán cuatro acumulados.
- La falta de ese balance vigente en el motor no se arregla reemplazando cifras a mano en este incremento. El adaptador IR estructurado y la reconciliación del balance común forman parte de la siguiente entrega.
- ASML: fuente IR https://investor.asml.com/quarterly-results y enlace PDF identificado https://investor.asml.com/static-files/d310262b-d037-485d-83b5-92c93cc462f0. El refresco del PDF devolvió **503** hoy. Existe un PDF Q3 2026 conservado de trabajo anterior, pero no se presenta como una descarga actual exitosa ni se incorporan sus cifras automáticamente como inputs vigentes. La SEC sí respondió 200 y se muestra con sus fechas/limitaciones.

### Recorrido reproducible

```bash
cd frontend
npm install
npx playwright install chromium
npm run test:research
# Alternativa con Chromium del sistema:
CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:research
```

El script abre Dashboard → Oportunidades → Research; busca NVDA y abre las cinco empresas; contrasta valor, moneda y documento con el reporte generado por backend; navega a estados, valoración y riesgos; llega a cartera y Advisor. No fabrica índices, ranking, transacciones, capital ni una full de 38 para habilitar el feed. Esas fuentes se muestran vacías cuando no forman parte de la evidencia.

La demo tiene **Auth/REST simulados y datos financieros reales archivados**, con banner inequívoco. Las pruebas reales de fuentes se documentan aparte. No se afirma haber probado login o RLS de producción con esta demo.

También inyecta REST 503 del feed: Research permanece visible, aparece el error y Actualizar recupera el estado. Un 503 de fundamentales no elimina la ficha de empresa ni su precio disponible. Las capturas y `verification.json` se generan en `/tmp/giic-research-demo`, o en `GIIC_DEMO_OUTPUT`.

Para reconstruir el bundle desde las capturas originales, sin escritura:

```bash
cd backend
python -m app.jobs.research_evidence \
  --facts-dir /ruta/companyfacts-descargados \
  --valuation-run /ruta/valuation-write-false.json \
  --persisted /ruta/fundamentals-readonly.json \
  --output /ruta/research-evidence.json
```

Los archivos companyfacts deben llamarse TICKER.json. El bundle es evidencia local, no una publicación `full` ni un mecanismo para eludir el manifiesto de cobertura. El exportador rechaza una entrada declarada write=true.

### Validación

Se ejecutan backend, frontend, TypeScript/build, el recorrido P0 existente y el recorrido nuevo. El paso nuevo se incorpora a CI, pero la rama **no se publica aún**, porque un push puede generar un despliegue automático de preview que no está autorizado. Los resultados finales se entregan con el commit local; no se atribuye CI remota del nuevo código a los checks verdes del SHA P0.

## E. Siguientes dos entregas acotadas

1. **Balance vigente y denominador coherente.** Reutilizar selectores para un cierre común de caja, deuda, leases, equity y acciones; incorporar documentos regulatorios/IR estructurados de TSM/ASML donde SEC esté retrasada; resolver los bloqueos de fechas sin rellenar valores. Entregar ledger de las cinco y matriz de cobertura de 38. Aceptación: igualdad documental o residual explicado por componente, sin doble conteo y sin cambiar el modelo económico para compensar errores.
2. **Puente operativo observable.** NOPAT → FCFF con CAPEX/D&A/ΔNWC, y reconciliación FCFF→FCFE con financiación e intereses, sobre períodos comunes; capital invertido/ROIC observado sin truncado silencioso. Mostrar en Research qué cambia EV y equity. Aceptación: ledger independiente, signos y excepciones IFRS/pérdidas/M&A explicados, sin llamar FCFF a CFO−CAPEX. ROIIC prospectivo, WACC económicamente fundamentado y escenarios sectoriales no se declararán resueltos por este puente; sus supuestos pendientes seguirán visibles y bloqueados.

No se proponen una nueva arquitectura ni compras. Claude puede trabajar sobre el componente visual y contrato de datos documentados, sin recalcular ni alterar estados/controles.

## F. Comprobación puntual de Cloudflare y estado productivo

- La integración de GitHub confirmó un preview automático exitoso para `69819ae` en `https://3cb3ae31.giic-invest.pages.dev`.
- La consulta del proyecto mediante Cloudflare API respondió HTTP 400, código **9106**, por ausencia de cabeceras de autorización. No existen credenciales Cloudflare disponibles en este entorno ni herramienta de escritorio con sesión para leer el panel. La URL productiva `https://giic-invest.pages.dev` respondió 403 desde este entorno; no demuestra una caída global.
- Resultado preciso: **no se pudo verificar la configuración de autodespliegue de main**. No se sustituye esa comprobación por la existencia de previews o por un CI verde.
- Solución operativa simple: con acceso al panel, verificar rama productiva y desactivar el despliegue automático de producción de main antes del merge; confirmar la pausa. Pausar también previews para poder publicar la rama sin desplegarla, si se mantiene la prohibición de cualquier despliegue. Después, merge y release manuales solamente con las autorizaciones correspondientes. No se cambió esa configuración.
- Main y PR #2 permanecen intactos. No se aplicaron 0013/0014 ni otras migraciones. Las dos ejecuciones de GitHub realizadas fueron lecturas/diagnóstico; la valoración confirma write=false/0 inserciones.

### Resultado final de verificación del incremento

- Backend: **509 passed, 1 skipped**.
- Frontend: **352 passed / 36 archivos**.
- TypeScript y Vite build: correctos; aviso de tamaño del bundle existente.
- Recorrido P0: `BROWSER_FAILURES []`.
- Recorrido nuevo con las cinco empresas, errores de fuentes y ambos reintentos: `RESEARCH_BROWSER_ERRORS []`.
- Reportes y capturas generados con cifras oficiales reales; sesión/transporte de la demo simulados y señalados. No se ejecutó CI remota para el código nuevo, ni se afirma validación productiva.
