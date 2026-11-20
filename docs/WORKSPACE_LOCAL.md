# GIIC — workspace de inversión local

Ruta funcional: Dashboard → Oportunidades → Investigación → Valoración → Riesgos → Cartera → Advisor. Comparte CompanyResearch, ledger y controles anteriores; no reemplaza main ni activa producción.

Arranque con el entorno Python/dependencias existentes:

```bash
python scripts/start_investment_workspace.py --database /ruta/giic-ledger.sqlite --credentials /ruta/credenciales-privadas.json
```

Abrir `http://127.0.0.1:5177`. Credenciales en el archivo privado del primer comando. API y sesión reales; proxy de desarrollo del mismo origen. No se incluyen contraseñas en evidencias.

- Investigación: tablas FY/TTM, márgenes/capital y gráficos; fuentes y fórmulas desplegables.
- Oportunidades: tres percentiles de igual peso (CAGR ventas FY, margen neto y FCF TTM), sin imputación de faltantes ni ajuste sectorial. Atractivo relativo no demuestra infravaloración.
- Valoración: hipótesis privadas guardadas por snapshot, recuperables al recargar, exportación JSON y CSV financiero trazable; puente por partidas, WACC, FCFF/déficit anual, hipótesis configuradas por el usuario y sensibilidad mecánica. Los nombres conservador/base/optimista no asignan multiplicadores ni probabilidades. Simulación fijada al snapshot visto. Sin dato material, no hay FV por acción/MOS ni recomendación.
- Cartera: posiciones largas y caja declaradas por usuario; pesos, concentración, industrias y P/L sin dividendos/costos. Admite títulos sin cobertura y deja NAV desconocido si falta un precio o caja. Simular impacto no ejecuta ni guarda una operación. No es contabilidad transaccional de un broker.
- Advisor: contexto de cartera, impedimentos y enlaces; recomendaciones bloqueadas.

Datos comprobados: cinco emisores, 21 originales oficiales ingeridos por HTTPS; precios **archivados del 18/11/2026**, no tiempo real. Los datos financieros de cada emisor conservan su moneda nativa; posiciones/precios de títulos cotizados se expresan en USD, sin duplicar el ratio ADR.

Prueba real: `GIIC_WORKSPACE_CREDENTIALS=/ruta/usuario-aislado.json npm --prefix frontend run test:workspace:real`. Usar solo la cuenta `workspace-proof` creada por `scripts/create_workspace_proof_user.py`, no posiciones de un inversor. Navegación/API/JWT/SQLite reales; cantidades introducidas por la prueba son sintéticas y se restauran. `scripts/verify_workspace_persistence.py` verifica posiciones/caja tras dos arranques de API. Las pruebas anteriores de rutas Supabase mantienen transporte simulado, identificado separadamente.

No se ha probado este incremento sobre Supabase/RLS/Cloudflare productivos ni se ha cerrado la validación económica profesional. No hubo push, merge, despliegue, migración productiva o servicio de pago nuevo.
