# Continuación funcional: documentos completos y Research real

20 de noviembre de 2026. Incremento sobre `50e0029`; conserva PR #2 y ambos incrementos previos. Sin merge, despliegue, migraciones productivas ni servicios nuevos de pago.

## Cambios entregados

El escritor local ahora descubre las presentaciones oficiales mediante SEC submissions e incorpora los documentos completos inline-XBRL, además de los companyfacts y PDFs originales. El parser conserva contexto fiscal, unidad, escala, signo, precisión documental e identidad del emisor. Excluye subtotales dimensionales, unidades compuestas, transformaciones no soportadas, documentos futuros y datos de otra entidad.

Un filing solicitado sin balance admisible —incluida una página de error con HTTP 200— hace fallar la ingesta antes de publicar. La persistencia sigue siendo una única transacción, con historial inmutable. `--skip-filings` es un replay deliberado con menor cobertura, nunca el modo predeterminado.

### Conciliaciones incorporadas

- **META:** portada del 10-Q, al **16/10/2026**: clase A **2.214.472.367** + clase B **341.768.886** = **2.556.241.253 ordinarias vigentes**. Se cuenta cada clase una vez; ausencia, contradicción o clase inesperada impide agregar. El agregado no certifica por sí mismo que pueda aplicarse un único precio a ambas clases: esa equivalencia económica continúa bloqueada.
- **META, deuda:** nominal de largo plazo **USD 84.000 millones** − descuentos/costos no amortizados **331 millones** = deuda contable **83.669 millones**. Coincide con corriente de largo plazo **2.747** + no corriente **80.922**; residual **cero**. Esta conciliación de largo plazo no acredita ausencia de otras obligaciones corrientes, por lo que no levanta el bloqueo de cobertura de deuda.
- **PFE, inversiones:** la línea del balance «Short-term investments» acredita **USD 12.448 millones** al 27/09/2026. No se suman AFS y HTM a ese total. El concepto genérico `OtherShortTermInvestments` no se trata automáticamente como total en cualquier compañía: se exige la presentación del balance.
- **PFE, operación:** nueve meses: ingresos **46.067** − costo de ventas **11.668** − SG&A **9.651** − I+D **8.315** − IPR&D adquirido **822** − amortización **3.497** − reestructuración/adquisiciones **1.347** = **USD 10.767 millones**. No se retiran gastos denominados excepcionales. Con otros resultados no operativos, la diferencia frente a pretax reportado es **−USD 1 millón**, dentro de la precisión de las líneas originales; se conserva, no se fuerza a cero.
- **PFE, EBIT TTM reconstruido:** FY 2025 **14.244** + YTD 2026 **10.767** − YTD comparable 2025 **11.374** = **USD 13.637 millones**. La ventana y cada entrada quedan desplegables. Es una reconstrucción de presentación identificada como estimación, no un EBIT reportado ni normalizado.
- **Precisión:** un documento puede contener el importe preciso en una tabla y el mismo hecho redondeado en la narrativa. Solo se conserva el más preciso si los intervalos de redondeo declarados son compatibles; las contradicciones materiales permanecen ambiguas. No se promedian ni ajustan importes.

## Estado visible de los cinco emisores

| Emisor | Cierre del balance | Resultado de esta continuación |
|---|---|---|
| NVDA | 2026-10-25 | Se conserva el ledger trimestral y el EV indicativo; sin FV final por puente de equity incompleto. |
| META | 2026-09-30 | Cantidad vigente por clases y deuda nominal/contable conciliadas; WACC bloqueado por cobertura de deuda y equivalencia económica de clases pendiente. |
| PFE | 2026-09-27 | Inversiones corrientes y EBIT reconstruido incorporados; IC de financiación **USD 137.700 millones**, bajo la política/proxies ya declarados. EV indicativo **USD 320.174.014.054,53**; sin equity/FV final mientras no se cierre el puente. |
| TSM | 2026-09-30 | Se mantiene el control sobre el subtotal de bonos y la antigüedad de acciones vigentes. ADR 5:1 verificado; sin WACC/FV forzados. |
| ASML | 2026-09-27 | Se conserva EUR y el período fiscal exacto; deuda corriente completa y acciones vigentes recientes siguen sin acreditarse en las fuentes incorporadas. |

**No se modificó `valuation_engine.py`, sus supuestos económicos ni los controles gobernantes.** Los nuevos valores son investigación indicativa obtenida con mejores datos, no sustitutos de los Fair Values aprobados anteriores. NOPAT con tasa efectiva, IC que excluye toda caja/inversión corriente y NWC amplio siguen siendo políticas/proxies declarados. No se presentan como conciliación económica profesional terminada. Ninguna de las cinco empresas obtiene un FV final por acción o una recomendación accionable.

## Demostración real adicional

Se descargaron **21 originales por HTTPS**: cinco companyfacts, cinco PDFs, cinco manifests SEC submissions y seis filings HTML completos, incluido el anual necesario para el puente TTM de PFE.

La prueba real utiliza ahora **`CompanyResearch`**, no solo una vista aislada del ledger:

`fuentes oficiales → ingesta → SQLite persistente → API FastAPI con JWT real → CompanyResearch → ledger/valoración indicativa`.

El modo de investigación sin publicación no consulta Supabase ni inventa una publicación gobernante. El componente conserva el comportamiento normal en la aplicación existente, incluidos los fundamentales anteriores y su política de valoración. Los documentos HTML almacenados se sirven como descargas con sandbox y `nosniff`, no como páginas ejecutables en el origen de la API.

Playwright abrió NVDA, TSM, META, PFE y ASML con credenciales reales de la base local, contrastó importes API/pantalla, verificó hashes de los **21 originales** y comprobó que el navegador no hizo solicitudes externas. No hubo interceptación de red ni tokens fabricados. Dos arranques reales independientes de la API devolvieron los mismos snapshots y bytes de base de datos.

**Límite:** esto demuestra servicios reales **locales**. No demuestra Supabase/PostgreSQL/RLS productivos, la autenticación de la aplicación publicada, Cloudflare o una publicación productiva completa de 38 emisores. Los precios siguen siendo los archivados del 18/11/2026, con fuente y fecha explícitas; no se comprobó un proveedor de precios en vivo.

Las rutas activas de la aplicación con el nuevo ledger también se probaron conservando las pruebas anteriores; allí Auth/PostgREST siguen simulados y así se identifican. No se confunde esa prueba con la anterior.

## Reproducción y evidencias

Los comandos de [la entrega previa](ENTREGA_LEDGER_FINANCIERO.md#reproducir-y-abrir-la-experiencia) siguen funcionando. El modo predeterminado del escritor añade ahora los filings completos; necesita acceso a `data.sec.gov` y `www.sec.gov`. Los documentos y cifras nuevas se detallan en [la evidencia de esta continuación](evidence/financial-ledger-full-filings-2026-11-20.json), sin reemplazar las capturas anteriores.

- Backend: **554 passed, 15 skipped**. Los skips siguen correspondiendo a integraciones no configuradas/live opt-in y sklearn ausente; no se cuentan como verificaciones reales.
- Frontend: **355 passed / 37 archivos**. TypeScript/Vite correctos, con la advertencia de tamaño del bundle existente.
- Regresiones nuevas: clases incompletas/contradictorias, moneda/entidad/período incorrectos, signo/escala/transformaciones, gastos operativos faltantes, identidad pretax, precisión documental, deuda nominal/contable y filing fallido sin publicación parcial.
- Navegador real: cinco empresas, 21 originales, cero errores JS y cero solicitudes externas.
- Persistencia tras dos arranques y rutas activas/P0 conservadas.

La rama `feat/financial-ledger-filings` depende de `feat/financial-ledger` (`50e0029`), que depende de Research (`0db6d8e`) y del PR #2 aprobado (`69819ae`). `main` permanece en `5c4f6e3`. No se hizo push ni se ejecutó CI remoto para este incremento: se evita activar previews sin autorización. Se entrega commit local, patch, bundle, capturas y logs reproducibles.
