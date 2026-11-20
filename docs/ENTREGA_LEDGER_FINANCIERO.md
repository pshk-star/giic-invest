# Entrega funcional: Research y construcción financiera del valor

Esta entrega conserva su captura original. La continuación con documentos completos y conciliaciones adicionales está en [ENTREGA_LEDGER_DOCUMENTOS_COMPLETOS.md](ENTREGA_LEDGER_DOCUMENTOS_COMPLETOS.md).

Fecha de comprobación: 20 de noviembre de 2026. Desarrollo local, sin merge, despliegue, migraciones productivas ni nuevas suscripciones.

Se añadió un ledger financiero al Research existente. Cada cifra permite desplegar su definición, las cantidades de entrada, fechas, moneda y documentos. Los resultados incompletos se conservan como investigación y nunca sustituyen la política gobernante del PR #2.

## Qué funciona

- **Balance:** selecciona el cierre más reciente incorporado; ninguna partida se rellena con un saldo de otro cierre. Controla activos − pasivos − patrimonio con tolerancia de precisión documental, no un porcentaje económico arbitrario.
- **Caja, deuda y leases:** distingue total reportado, suma corriente/no corriente y subtotal de largo plazo. No suma simultáneamente un total y sus componentes. Un dato ausente no significa cero. Los leases IFRS totales se mantienen separados de la categoría «financieros». Se conserva un residual de caja frente a CFO + inversión + financiación + FX cuando existen todos los componentes comparables.
- **Acciones:** muestra cantidades ordinarias vigentes, promedio básico y promedio diluido por separado. El TTM de promedios ponderados usa días, no una suma de promedios. La nota original de TSM acredita cinco ordinarias por ADR; una contradicción con los metadatos bloquea el cálculo. Un promedio diluido no sustituye una cantidad vigente ausente.
- **Capital:** muestra IC de financiación, NWC core y proxy amplio de NWC como definiciones distintas. ROIC usa capital medio de apertura/cierre; no se trunca. ROIIC histórico conserva valores negativos/extremos y no se presenta como ROIIC sostenible. Los retornos de períodos menores al año no se anualizan silenciosamente.
- **Flujos:** reconstruye NOPAT con tasa fiscal efectiva, CAPEX, cambio del proxy de NWC, reinversión, FCF, FCFF contable, puente desde CFO y FCFE con financiación identificada. Conserva diferencias entre puentes, sin forzarlas a cero. La tasa efectiva no se etiqueta como impuesto operativo normalizado.
- **Valor:** expone componentes y pesos del WACC en una misma moneda, precio fechado, FX, crecimiento, ROIIC supuesto, reinversión anual y valor terminal. EV → equity identifica caja, inversiones, deuda, minoritarios y clasificación pendiente de leases. Sin puente completo, no hay valor final por acción.

El ledger es **indicativo y no accionable**, incluso en un caso con datos completos. No modifica `valuation_engine.py`, sus tasas o supuestos, ni las migraciones 0013/0014. La proyección explicativa utiliza sus constantes y helper FCFF con ROIIC inicial manual declarado; no es una certificación ni una reproducción del Fair Value gobernante anterior.

## Recorrido real comprobado

`financial_research_run.py --refresh` descargó **diez documentos oficiales mediante HTTPS**: cinco companyfacts SEC, estados de NVDA, tres estados de TSM (actual, anual y comparativo previo), y estados de ASML.

1. Los originales se identificaron por SHA-256 y se guardaron, junto con los cinco resultados, en **SQLite persistente**, en una transacción.
2. La API FastAPI existente, con **login/JWT real y usuario en base de datos**, devolvió esos snapshots y originales. No hay fallback de proveedor de ejemplo en `/research`.
3. El cliente local autenticó una sesión real, abrió cinco empresas y renderizó `FinancialLedgerView`, el mismo componente conectado a `CompanyResearch`.
4. Playwright verificó fechas, paridad de ingresos/CFO/FCF entre API y pantalla, y hashes de los diez originales recuperados de la API. No utilizó `page.route` ni tokens simulados.
5. Dos arranques independientes de la API devolvieron los mismos IDs y contenido, contrastados contra los bytes de SQLite.

**Límite de esa evidencia:** la entrada `research-local.html` es de desarrollo y usa la API local, no la sesión Supabase de la aplicación publicada. La ruta activa `App → Research` también se probó con el nuevo ledger, pero en esa prueba se simulan Auth/PostgREST; se identifica como tal. No se ha demostrado este incremento sobre Supabase/PostgreSQL/RLS productivos, Cloudflare, ni una publicación productiva completa. No se consultó un proveedor bursátil en vivo: los precios son los valores archivados del job citado en `evidence/financial-ledger-prices-2026-11-18.json`.

## Resultados contrastados con originales

Importes TTM en **millones de la moneda indicada**, sin conversión implícita. FCF aquí significa CFO − CAPEX; no se equipara a FCFF.

| Emisor | Balance más reciente incorporado | Moneda | Ventas TTM | CFO TTM | FCF TTM |
|---|---|---|---:|---:|---:|
| NVDA | 2026-10-25 | USD | 361.808 | 158.863 | 148.723 |
| TSM | 2026-09-30 | TWD | 4.944.817 | 3.127.626 | 1.480.749 |
| META | 2026-09-30 | USD | 241.605 | 133.087 | 28.649 |
| PFE | 2026-09-27 | USD | 63.624 | 14.173 | 11.786 |
| ASML | 2026-09-27 | EUR | 39.473,5 | 22.725,3 | 21.162,3 |

Las ventanas fiscales exactas, partidas de balance, controles, componentes de descuento, URLs y hashes figuran en [la evidencia reproducible](evidence/financial-ledger-five-2026-11-20.json). No se ajustó ninguna cifra a una cotización o Fair Value objetivo.

### Qué no se da por resuelto

- **NVDA:** EV indicativo de USD 2.369.595.486.945,25 con supuestos heredados. No se publica equity final/FV por acción: falta cerrar minoritarios y clasificación/inclusión de leases. IC y NOPAT siguen teniendo políticas/proxies declarados.
- **TSM:** el resumen identifica bonos no corrientes, pero no acredita que sean toda la deuda no corriente. El ledger bloquea WACC en lugar de usar el subtotal como total; también señala antigüedad de las acciones vigentes disponibles. Esto no recalibra el FV aprobado anterior. ADR 5:1 sí tiene evidencia documental.
- **META:** los contextos incorporados no proporcionan una cantidad ordinaria vigente admisible. No se usa el promedio diluido para inventar capitalización bursátil.
- **PFE:** el mapeo incorporado no acredita EBIT y todas las inversiones financieras corrientes necesarias para IC. No se reconstruye EBIT como pretax + interés omitiendo otros resultados no operativos.
- **ASML:** el resumen trimestral no desglosa toda la deuda corriente. No se presume cero para completar deuda o IC.
- **Transversal:** NWC operativo completo, caja operativa mínima, clasificación de intereses IFRS, efectos de adquisiciones/FX, impuesto operativo normalizado, dilución futura y derechos adicionales requieren conciliación económica. Los proxies están marcados como tales. El ledger y los adaptadores funcionan; no se declara terminada la validación financiera profesional de estas partidas.

Las fuentes IR del comando local están fijadas a los documentos comprobados en esta entrega; no constituyen un descubridor automático de futuros comunicados trimestrales. El camino existente de ingesta EDGAR y el job gobernante adjuntan el ledger SEC automáticamente, sin nuevas llamadas IR ni escritura externa adicional; por ello pueden mostrar menos cobertura que la prueba local con los PDFs. La API nueva es de lectura; sus tablas locales no se han migrado a producción.

## Reproducir y abrir la experiencia

Requisitos existentes: Python con `backend/requirements.txt`, Node y dependencias del frontend. `pdftotext` y Chromium para los PDFs y navegador. Sin API de pago.

Desde la raíz del repositorio, con el entorno Python activado:

```bash
export DATABASE_URL=sqlite:////tmp/giic-ledger.sqlite
export PYTHONPATH=backend
python -m app.jobs.financial_research_run --source-dir /tmp/giic-official --refresh --quotes docs/evidence/financial-ledger-prices-2026-11-18.json --receipt /tmp/giic-ledger-receipt.json
python scripts/research_local.py --database /tmp/giic-ledger.sqlite --credentials /tmp/giic-ledger-credentials.json
```

En otra terminal:

```bash
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5176 --strictPort
```

Abrir `http://127.0.0.1:5176/research-local.html`. Usuario y contraseña se generan en el archivo privado `--credentials`; no se incluyen en commits o evidencias públicas. La entrada no se incluye en el build productivo normal.

Verificación con servicios anteriores en marcha:

```bash
GIIC_LOCAL_CREDENTIALS=/tmp/giic-ledger-credentials.json npm --prefix frontend run test:ledger:real
python scripts/verify_research_persistence.py --database /tmp/giic-ledger.sqlite --credentials /tmp/giic-ledger-credentials.json --output /tmp/giic-persistence.json
python -m pytest backend/tests -q -rs
npm --prefix frontend test
npm --prefix frontend run build
```

El escritor rechaza entornos productivos y bases distintas de SQLite de desarrollo. Un fallo de descarga/parseo ocurre antes de publicar snapshots; un fallo dentro de la transacción revierte todos los originales y snapshots nuevos. Repetir exactamente los mismos documentos/fecha/contexto no duplica snapshots. Triggers SQLite impiden UPDATE/DELETE del historial, y la API comprueba hashes al leer. Estos controles locales no se presentan como prueba de RLS productivo.

## Evidencia de pruebas y conservación del trabajo

- Backend: **536 passed, 15 skipped**. Los 15 skips corresponden a sklearn ausente, integraciones EODHD sin credenciales, pruebas live opt-in y stack externo no configurado. No se contabilizan como recorridos comprobados.
- Frontend: **355 passed / 37 archivos**. Build TypeScript/Vite correcto; persiste la advertencia de tamaño del bundle.
- Nuevas regresiones financieras: **22**; almacenamiento real SQLite: **5**. Incluyen ADR/FX dimensional, valor terminal independiente, pérdidas, fechas, deuda sin doble conteo, datos faltantes, cash bridge, parser sobre tablas originales y sectores dedicados.
- Navegador real local: cinco empresas, diez originales verificados, cero errores JS. La API persistente se comprobó tras dos arranques.
- Rutas activas de Research con ledger: cinco empresas y controles de error/reintento; transporte Supabase simulado y declarado. Se conservaron las regresiones P0 de 22 visitas.

La rama local `feat/financial-ledger` desciende de `feat/research-financial-reconciliation` (`0db6d8e`), que conserva el PR #2 aprobado (`69819ae`). No se reescribió ni actualizó esa rama remota. `main` sigue en `5c4f6e3`. No se hizo push: la integración de previews de Cloudflare puede activar despliegues con cambios remotos, y esta entrega tiene prohibición de despliegue. Se entrega commit local, patch y bundle para preservar y revisar ambos incrementos.
