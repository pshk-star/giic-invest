# Escenarios económicos NVIDIA · continuación de 1f19f1b

El modelo está en `backend/app/research/economic_dcf.py`, integrado en Valoración
sin sustituir Research ni el expediente anterior. No publica al feed gobernante.
No calcula un precio por acción validado ni habilita recomendaciones.

## Hipótesis, no consenso ni probabilidades

- Ancla FY2027: nueve meses observados + guía Q4 (ventas 130.000 millones USD ±3%,
  margen bruto 71%–72%, opex GAAP 11.000 millones). No se confunde con cierre realizado.
- Primer año completo: ventas +10/+20/+30%; diez tasas explícitas desaceleran hasta
  +2/+2,5/+3%. Son elecciones analíticas frente al salto guiado FY2027, no tasas IEA.
- Margen operativo inicial 55/60/64%, terminal 35/40/45%. NYU Semiconductor enero
  2026 observa 35,33% agregado no ajustado; incluye NVDA y modelos de negocio mixtos.
  La prima sobre ese agregado es una hipótesis de ventaja competitiva, no un comparable
  independiente ni evidencia de persistencia hasta perpetuidad.
- Impuesto inicial 18/17/16% anclado en guía FY; terminal 23/21/19% plantea pérdida o
  persistencia de beneficios fiscales/mix. 21% es referencia federal del 10-K, no
  una tasa operativa normalizada observada ni escudo fiscal marginal acreditado.
- Inversión neta = incremento de ventas del período siguiente / ventas por capital incremental (2,5/3/3,5
  inicialmente). El proxy observado TTM vs FY aporta contexto, no valida esa ratio:
  NWC, M&A, FX y gastos intangibles todavía requieren reclasificación.
- ROIIC emerge de ΔNOPAT futuro/inversión actual. El año 10 paga el crecimiento del año 11, consistente con la reinversión terminal. Después del año 5, la intensidad converge hasta
  ROIIC incremental terminal = Ku. No se exige conservar rentas extraordinarias.
- IEA 2026 contextualiza crecimiento de infraestructura y límites energéticos/HBM;
  SEC identifica concentración/competidores/ASIC. No se convierte electricidad o
  capex de clientes en ventas NVDA mediante una regla automática.

## Descuento y financiación

Perfil fechado en `docs/evidence/economic-inputs/nvda-capital-2026-11-20.json`:
Treasury 10Y 19/11/2026 5,04%; ERP implícita NYU 01/11/2026 4,41%; beta activo
sectorial corregida por caja enero 2026 1,50; AA OAS 19/11/2026 0,68% como proxy.
Kd = Rf + spread; beta equity = beta activo × (1+(1−T)D/E). Se explicitan vintage,
fuentes y la aproximación de Hamada con beta de deuda cero, adecuada solo como
diagnóstico de bajo apalancamiento; no sustituye un modelo de distress.
fuentes, hashes y limitaciones. No es regresión NVDA ni cotización de un bono.
El peso inicial usa deuda contable y capitalización con precio archivado; no calibra EV.

Ku = 11,655%; WACC inicial base ≈11,6425%. Con deuda variable se usa APV:
PV de FCFF a Ku + PV de escudos fiscales a Kd. Intereses no se restan del FCFF ni
se duplica el escudo usando también WACC. El saldo nominal de deuda al final se
supone refinanciado: escudo terminal constante, sin hacerlo crecer con ventas.

Ventas/capital representa capital operativo total, incluida la reserva de caja.
La simulación aplica reserva analítica de 60 días de costos operativos futuros, realiza
valores negociables de deuda y retiene excedentes. La transferencia a reserva permanece en caja y se reconcilia con la otra reinversión;
no sale dos veces. Si la otra reinversión es negativa, implica liberar capital y
requiere justificación económica adicional. El proxy contable excluye caja y solo
aporta contexto. No presume vender inversiones
cotizadas de equity ni privadas. Presupuestos nuevos de deuda/equity son cero en
los casos de referencia. El estrés permite presupuestos hipotéticos explícitos,
emisiones al cierre y dilución según precio de colocación. Capacidad contratada,
vencimientos, intereses intraperíodo, distress y futura SBC no están validados.

El primer flujo es el stub restante hasta el cierre FY2027 derivado de la semana
adicional (14 semanas). Reconocimiento uniforme dentro del trimestre y arrastre
de saldos de octubre al as_of son hipótesis, no movimientos de caja observados.
Un déficit sin cubrir invalida la financiación del escenario desde ese momento;
años positivos posteriores no borran el incumplimiento. No se calibra ROIIC para evitarlo.

## Reproducir

Después de la ingesta local indicada en `NVDA_REPRODUCIBLE.md`:

```bash
PYTHONPATH=backend python scripts/verify_economic_scenarios.py \
  --database /ruta/ledger.sqlite --output-dir /ruta/evidencia
PYTHONPATH=backend python -m pytest backend/tests/test_economic_dcf.py -q
GIIC_WORKSPACE_CREDENTIALS=/ruta/usuario-aislado.json \
  node frontend/scripts/economic_scenario_browser.cjs
```

La primera orden recompone exactamente el modelo congelado y exporta NOPAT,
reinversión, FCFF, déficit, deuda, caja, intereses, equity y acciones de todos los
años y casos a CSV/JSON. La prueba de navegador utiliza API/JWT/SQLite reales,
sin interceptar transporte; las simulaciones no modifican el snapshot.

Tres niveles: EV diagnóstico matemático; rango EV condicionado a hipótesis y
financiación declaradas; Fair Value validado **null**. Los bloqueos patrimoniales,
operativos, de financiación y dilución permanecen activos. Un rango EV no es
equity, precio objetivo, infravaloración demostrada ni recomendación.
