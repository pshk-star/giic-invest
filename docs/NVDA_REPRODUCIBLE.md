# NVIDIA: evidencia económica integrada

Continuación de 758cc24; conserva las pantallas y los controles P0. No valida
un Fair Value final ni habilita recomendaciones. Ver Investigación y Valoración
de NVDA → «Qué está acreditado y qué falta».

Corrección de ingesta: las inversiones corrientes del balance del 25/10/2026 son
24.423 + 44.219 = 68.642 millones USD. El parser anterior trataba solo la primera
línea como total. Las inversiones no cotizadas de 65.528 millones van aparte.
No se presupone que todas sean excedentes realizables sin impuestos.

La corrección cambia IC/NWC y sus métricas derivadas. No cambia el EV diagnóstico:
el motor heredado proyecta reinversión mediante g/ROIIC genérico. Esa falta de
conexión económica con la inversión observada se muestra, no se oculta ni calibra.

Conciliación completa CFO: 9M 122.675 millones y TTM 158.863 millones, residual cero.
Los residuales entre ΔNWC proxy y la inversión equivalente del estado de caja son
−8.740 y −11.988 millones respectivamente; no se fuerzan a cero. Signos XBRL de
activos y ganancias de inversiones se convierten explícitamente al efecto de caja.
SBC sigue siendo gasto económico; el ajuste no monetario no elimina dilución.

El último 10-Q disponible en submissions al verificar es del 26/07/2026,
presentado 26/08/2026. No se extrapolan sus notas al balance de octubre.
La guía del comunicado para Q4 FY2027 y la tasa fiscal del ejercicio se muestran
como orientación empresarial; no sustituyen la previsión de diez años.

## Reproducir fuera de la sesión

El artefacto de entrega contiene `source/`, `originals/` y `evidence/`, sin SQLite,
credenciales, node_modules o entornos virtuales. Requiere Python 3.11+, Node 20+
y `pdftotext` (poppler-utils). Desde una carpeta elegida por el revisor:

```bash
cd source
python -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
npm --prefix frontend ci
PYTHONPATH=backend .venv/bin/python scripts/verify_nvda_economic_case.py \
  --source-dir ../originals \
  --quotes docs/evidence/financial-ledger-prices-2026-11-18.json \
  --output ../nvda-verification.json
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_nvda_economic_case.py -q
```

Para la aplicación completa, ingerir los originales empaquetados en una **nueva
base local**, sin red ni servicios productivos:

```bash
DATABASE_URL=sqlite:///$(pwd)/../review.sqlite ENVIRONMENT=development PYTHONPATH=backend \
  .venv/bin/python -m app.jobs.financial_research_run --source-dir ../originals \
  --quotes docs/evidence/financial-ledger-prices-2026-11-18.json
.venv/bin/python scripts/start_investment_workspace.py \
  --database ../review.sqlite --credentials ../private-review-login.json
```

Abrir http://127.0.0.1:5177. El archivo privado generado contiene las credenciales
locales; no publicarlo. Reiniciar la ingesta produce otro snapshot inmutable con
su as_of real. La prueba financiera fija 20/11/2026 para reproducir esta evidencia.
La disponibilidad de documentos posteriores requiere otra captura; el paquete
no demuestra datos actuales después de esa fecha.

La prueba de navegador usa Chromium/Playwright instalados y una cuenta aislada
`workspace-proof`, con cantidades sintéticas restauradas. Servicios locales reales;
Supabase/RLS/Cloudflare productivos no comprobados. Los precios son archivados
del 18/11/2026, no cotizaciones en tiempo real.

Bloqueos materiales: caja operativa/restricciones, inversiones netas de impuestos
y estratégicas, minoritarios y leases financieros actuales, cantidad puntual de
acciones posterior al balance y dilución futura, impuesto operativo/NWC depurados,
fuentes Rf/ERP/beta/deuda marginal y estructura objetivo, hipótesis g/ROIIC/terminal
y capacidad de financiación. Una identidad aritmética no valida estos criterios.
