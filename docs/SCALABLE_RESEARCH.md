# Investigación y valoración multicompañía — incremento local

Continuación de `f1f8e7f`. No publica al feed gobernante ni cambia sus migraciones.
El bloqueo metodológico sigue activo. Esta entrega no certifica Fair Values.

## Uso

Arrancar el workspace existente con `scripts/start_investment_workspace.py` y las
credenciales locales. En **Oportunidades**, introducir un ticker o lote: la cola
descubre el CIK, descarga estados/originales SEC, normaliza moneda y períodos,
selecciona método y actualiza el scanner. Cada ticker termina con snapshot o error
explícito. Research/Valoración muestran fuentes, escenarios y partidas pendientes.

```bash
export ENVIRONMENT=development
export DATABASE_URL=sqlite:////ruta/giic-local.sqlite
export PYTHONPATH=backend
python -m app.jobs.research_universe --tickers MSFT JPM ALL O CAT COST
python -m app.jobs.research_universe --universe --limit 10
python -m app.jobs.research_universe --resume ID_DEL_LOTE
```

`--force` vuelve a consultar proveedores; sin él se reutilizan respuestas vigentes
y snapshots idénticos. `--queue-only` persiste el lote sin procesarlo. El worker
local es secuencial, limita peticiones, reintenta fallos transitorios y recupera
leases vencidas tras 15 minutos; debe reanudarse tras detener el proceso. No se ha
demostrado una infraestructura distribuida ni un servicio permanente en producción.
La prueba de 1.000 símbolos acredita encolado/cobertura, no 1.000 valoraciones reales.

## Métodos y límites económicos

La clasificación utiliza SIC oficial y componentes sectoriales existentes, sin
listas de supuestos por ticker. FCFF operativo y normalización cíclica usan historia
del emisor e intensidad de capital histórica o proxy sectorial identificado. Los
cuartiles son sensibilidades históricas, no previsiones de analistas ni escenarios
fundamentados individualmente. Crecimiento limitado y convergencia terminal son
hipótesis analíticas visibles. El modelo piloto NVDA permanece separado e intacto.

El EV genérico descuenta FCFF a Ku y excluye beneficios fiscales de financiación;
WACC se presenta solo como diagnóstico cuando deuda y capitalización son admisibles.
No es el APV particular de NVIDIA. El crecimiento financia el período siguiente;
contracciones que requieren liberar capital no acreditado bloquean el rango admisible.

Bancos/aseguradoras: ingreso residual sobre common equity, sin deuda industrial.
ROE sobre cierre y payout son proxies; falta solvencia/capital distribuible para
admitir el rango. REITs: selección FFO/NAV, bloqueada sin FFO atribuible y valoración
inmobiliaria; no se sustituye NAV por patrimonio contable. Pérdidas requieren hipótesis
de recuperación y financiación. Identidades o TTM incompletos bloquean el cálculo.

Puente EV→equity→acción común y ADR/FX existe como contrato reutilizable con ajustes
económicos documentados. La ingesta automática **no transforma caja contable en caja
excedente ni faltantes en cero**. En la demostración real no se admite ningún valor
por acción/MOS final: faltan ajustes patrimoniales y, para muchos emisores, deuda total.

## Cobertura y actualización

Directorio SEC de más de 10.000 títulos; cobertura efectiva limitada a registros SEC
y fuentes nativas previamente integradas. No hay cobertura mundial de todas las bolsas.
TSM/ASML conservan sus informes IR más recientes, TWD/EUR y base ADS/acción. No se
aplica Rf USD a sus flujos nativos. Faltan perfiles de descuento nativos y más adapters.
Yahoo chart aporta precio fechado, no estados oficiales ni garantía de tiempo real.

Fuentes de capital: Treasury, ERP y 96 sectores NYU, con fecha/hash. Los parámetros
sectoriales de enero son estimaciones antiguas y los spreads, hipótesis analíticas.
Actualizar sin servicios de pago:

```bash
python -m app.jobs.capture_capital_universe --cache-dir /ruta/cache-capital --output /ruta/capital.json
export GIIC_CAPITAL_PROFILE=/ruta/capital.json
python -m app.jobs.research_universe --tickers MSFT COST
```

Caducidad: publicación 96 h, balance 185 días, precio/Rf 7 días, ERP 45 días.
No existe cron productivo habilitado: el operador debe renovar lotes/referencias.
Un fallo no recupera automáticamente rangos anteriores. Los lotes parciales locales
no invalidan a otros tickers ni suplantan la publicación completa gobernante.

## Evidencia reproducible

`docs/evidence/universe-engine-2026-11-23.json`: matriz de 43 emisores con fuentes y un
fallo explícito. El lote original de 38 terminó 37/1; la ambigüedad de moneda de TSM
se corrigió con una regla general y un reintento separado, conservando el fallo histórico.
57 escenarios diagnósticos; cero Fair Values validados o recomendaciones.

```bash
python -m pytest backend/tests -q
npm --prefix frontend test
npm --prefix frontend run build
# Requiere workspace/API y cuenta aislada workspace-proof, sin interceptación:
GIIC_WORKSPACE_CREDENTIALS=/ruta/cuenta-prueba.json npm --prefix frontend run test:universe:real
GIIC_WORKSPACE_CREDENTIALS=/ruta/cuenta-prueba.json npm --prefix frontend run test:workspace:real
# Exportación pública acotada; nunca exporta usuarios/carteras/credenciales:
python scripts/verify_universe_replay.py --export-database /ruta/giic-local.sqlite --bundle /tmp/research.json.gz
python scripts/verify_universe_replay.py --bundle /tmp/research.json.gz
```

Replay verifica snapshots y recomposición exacta sin red; no reaudita los originales.
La prueba de navegador descarga un original por API y verifica su SHA256. Fallos de
proveedor, caducidad, supersesión e idempotencia también tienen pruebas deterministas;
no se presentan como una caída real de un proveedor. Producción no fue probada.
