# EODHD + niveles de valoración — 23 noviembre 2026

Incremento local desde 2c82067. No hay push, merge, despliegue, migración productiva ni gasto nuevo.

## Resultado comprobado

43 empresas documentadas, sin ampliar universo; 43 ledgers oficiales originales idénticos al incremento anterior.
42 diagnósticos, 1 estimación admisible (MSFT), 0 Fair Values validados.
El catálogo contiene además un marcador inválido preexistente, no una empresa investigada adicional.

MSFT: estimación base USD 193,0363; rango condicionado 126,1810–219,7222.
EV base USD 1.534.511 millones + liquidez excedente neta estimada 20.680 millones
− deuda/finance leases identificados 106.454 millones = equity 1.448.737 millones;
7.505 millones de acciones estimadas. No son acciones diluidas certificadas.
Ku 10,4325% descuenta FCFF sin beneficio de escudo fiscal; WACC estimado 10,4079% se muestra como contraste.
No se calibra al precio. El caso conservador requiere USD 34.799 millones de nueva deuda neta **no comprometida**.
La financiación supone refinanciación de principal existente a la par, retención de caja y ausencia de dividendos/recompras.
No equivale a capacidad de financiación garantizada.

## EODHD: integración lista, acceso real no demostrado

No hay EODHD_API_KEY en la configuración segura disponible. Cero llamadas reales, empresas o campos recibidos;
cero mejora de cobertura atribuible al proveedor. No se reinterpretan pruebas HTTP simuladas como conexión real.
Configurar EODHD_API_KEY únicamente en el entorno privado del backend y reiniciar el proceso;
no incluirla en argumentos, frontend, Git, comentarios, capturas o documentación.

La interfaz muestra el estado autenticado de /workspace/providers/eodhd.
Research permite elegir proveedor EODHD para empresas ya documentadas.
CLI local, con DATABASE_URL apuntando a una base de desarrollo:

```sh
PYTHONPATH=backend python -m app.jobs.research_universe --help
# Seleccionar --eodhd-stored; --tickers MSFT META limita deliberadamente la actualización.
```

Se valida cuota base mediante /user; límite local 500 llamadas ponderadas/día,
fundamentals=10, EOD=1, sin extraLimit. Caché persistente, actualización por empresa,
reintentos acotados, rechazo explícito por autenticación/plan y ninguna muestra como fallback.
/user no se almacena. No se admite cache vencida como dato vigente.
La compatibilidad final del plan/esquema real y las discrepancias reales del proveedor requieren credencial y prueba posterior.

## Política económica y trazabilidad

Nivel 1: diagnóstico ante un faltante material no acotado.
Nivel 2: estimación con fuentes, hipótesis visibles y límites cuantificados; no certificación.
Nivel 3: validación integral, todavía ninguna empresa.
No se habilitan recomendaciones ni órdenes.

La reinversión mínima incorpora CFO menos SBC, capex monetario, adiciones de leases no monetarias,
intereses después de impuestos y una provisión por ingresos financieros no operativos.
Es un proxy analítico, no una reconstrucción histórica auditada de FCFF cuando falta D&A/ΔNWC.
Las proyecciones conservan el crecimiento/margen observado como hipótesis con escenarios, no previsiones de terceros.
El retorno incremental terminal converge a Ku; se comprueban déficit, deuda y cobertura.
Los flujos se descuentan desde el cierre con tiempos fiscales explícitos.

Caja restringida e inversiones, reserva operativa, impuestos estimados sobre inversiones,
acciones pendientes y otros derechos se muestran separados.
El cero del ajuste base de otros derechos es una hipótesis acotada, no un cero reportado;
el caso bajo descuenta el límite completo de pasivos residuales. Inversiones no corrientes excluidas del caso base.
La incertidumbre no se oculta: derechos entre clases, moneda/ADR, deuda no conciliada,
flujos de recuperación y métodos especiales mantienen bloqueos.
Bancos/seguros, REIT y cíclicas no reciben automáticamente un DCF operativo inapropiado.

Scanner filtra mercado, sector, método, nivel, margen condicionado y cobertura de evidencia.
Research muestra fuentes/fechas, puente EV→equity, escenarios, financiación y sensibilidad.
Cartera/Advisor conectan posiciones declaradas con estimaciones teóricas sin sustituir el NAV de mercado.

## Evidencia y reproducción

- Backend: 664 pasan, 15 omitidas; frontend: 358 pasan; build correcto.
- HTTP EODHD simulado: cuota/cache/errores/TTM/unidades/reconciliación y contrato API→SQLite→valoración→scanner.
- Navegador real local: TCP, JWT, API, SQLite y fuentes por SHA; no interceptación. 11 rutas, cero errores JS.
- Posiciones de demostración aisladas restauradas. Prueba de ausencia de credencial: cero llamadas reales.
- NVDA: regresión exacta con parámetros congelados. Replay: 43 evaluaciones exactas, 60 casos diagnósticos y 3 estimados.
- No se prueba producción ni una instalación limpia de dependencias.

```sh
PYTHONPATH=backend python scripts/verify_universe_replay.py --bundle evidence/public-research-replay.json.gz
PYTHONPATH=backend python scripts/restore_public_research.py --bundle evidence/public-research-replay.json.gz --database /tmp/review-new.sqlite --originals evidence/originals
# Luego iniciar el workspace local con esa base nueva y un archivo privado nuevo de credenciales:
python scripts/start_investment_workspace.py --database /tmp/review-new.sqlite --credentials /tmp/review-private.json
```

El importador rechaza bases existentes y no importa usuarios, posiciones ni tokens.
Conserva fechas históricas: no renueva vigencia por importar/recalcular.
El paquete incluye originales públicos MSFT/META trimestrales/anuales; las demás fuentes mantienen URLs/hashes,
no se afirma reauditar sus documentos originales mediante el replay.

Pendientes externos: credencial segura EODHD, verificación real del plan y cuota, conciliación de los datos recibidos.
Pendientes financieros: 42 emisores bloqueados con causas individuales en la evidencia; ninguno se fuerza a FV.
Cualquier integración productiva requiere autorización independiente; la metodología sigue bloqueada para recomendaciones.
