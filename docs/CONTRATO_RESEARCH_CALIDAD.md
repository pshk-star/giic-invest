# Contrato de integración para Research y UX/UI

Versión: `financial-quality-v1`. Primera entrega funcional, no certificación financiera ni autorización de activación.

## Puntos de integración existentes

1. Ingesta oficial: `EDGARProvider → parse_companyfacts → Fundamentals.financial_quality`.
2. Scanner/cache ya serializan el dataclass con `asdict`; el JSON llega a `fundamentals.payload.financial_quality`, sin nueva tabla.
3. Enriquecimiento: `enrich_one` usa el raw EODHD ya resuelto; actualiza el reporte sin solicitudes extra de otro servicio. Ausencia de duraciones equivalentes produce `not_comparable`.
4. Valoración: `valuation_engine_run` genera reporte con los `audit_inputs` realmente usados y lo incluye en `valuation_snapshots.payload.financial_quality`. Todo ocurre antes de la RPC atómica; no se modifica historial anterior.
5. Frontend: `getFundamentals` y `getFundamentalValuations` conservan sus firmas. Se añaden propiedades opcionales; los consumidores existentes siguen siendo compatibles.
6. `CompanyResearch` orquesta carga/error/reintento y el reporte; `FinancialQualityView` es render puro. `FairValue` recibe la misma CompanyValuation en modo managed y no repite la consulta. Estos son los componentes de presentación que UX puede rediseñar.

## Forma resumida

```ts
interface FinancialQuality {
  schema_version: 'financial-quality-v1';
  ticker: string;
  generated_at: string; // corte de la revisión; no fecha fiscal ni promesa de actualidad perpetua
  currency?: string | null;
  metrics: Record<string, {
    official: Observation | null;
    provider: Observation | null;
    status: string;
    reason: string;
    affects: string[];
    independent_primary_sources: number;
    valuation_eligibility?: string;
    difference: number | null;
    relative_tolerance: number;
    tolerance_basis: string;
    history: Observation[];
  }>;
  derived_metrics?: Record<string, {
    value: number | null; unit: string | null;
    formula: string; period_end: string | null;
    inputs: string[]; status: string; note: string;
  }>;
  valuation_input_checks?: InputCheck[];
  valuation_blocked: boolean; // solo bloqueos adicionales de los inputs revisados
  blocking_reasons: string[];
  limitations: string[];
}
```

Observación: valor normalizado y bruto cuando existen, unidad/moneda nativas, inicio/fin fiscal, FY/instantáneo/TTM, concepto, taxonomía, fuente, fecha de publicación y enlace/accession. El TTM conserva el valor del input y reconstruye el contexto oficial por trimestre desde companyfacts sobre la misma ventana P0; no debe convertirse visualmente en FY.

Estados: `missing`, `single_source`, `provider_only`, `corroborated`, `not_comparable`, `discrepancy`, `stale`, `ambiguous`. Ninguno significa «metodología económicamente validada». Un residual es una diferencia a investigar; no demuestra que una fuente esté equivocada.

Elegibilidad: `not_assessed`, `not_verified`, `input_checked_not_methodology`, `blocked`. No transformar estas etiquetas en una recomendación. `valuation_blocked=false` sin checks no certifica nada ni habilita una acción. La política gobernante sigue siendo `valuationInput → governingValuation` con sus barreras P0.

## Invariantes para UX

- No inferir USD si falta moneda. No convertir TWD/EUR a USD sin contrato de FX/versionado.
- No intercambiar acciones ponderadas básicas/diluidas, acciones vigentes y ADR. `shares` es una unidad, no una moneda.
- No rellenar faltantes con cero ni ocultar signos negativos. No sumar FY, YTD y trimestres.
- Mostrar fuente, fecha fiscal, publicación y motivo de estado junto a las cifras relevantes. El usuario debe poder seguir el enlace al documento.
- No recalcular DCF, escenarios, ROIC o ajustes de capital en el navegador. FCF y márgenes del reporte se renderizan desde backend con su fórmula.
- No colorear una discrepancia como compra ni llamar “verificado” a “corroborated”. El precio del mercado no valida el FV.
- Una valoración bloqueada no elimina la investigación sustentada; un dato histórico visible no revive el FV anterior.
- No unir una parcial diagnóstica con valoraciones antiguas ni fabricar una full de 38 para mostrar cinco empresas.
- Al faltar reporte, mostrar el estado de ausencia y la ficha persistida etiquetada como no certificada; si falla el feed, conservar la investigación y mostrar error/reintento.
- Las advertencias de calidad visibles en Estados financieros se reflejan en Riesgos. Una lista de riesgos vacía no significa inversión segura.

## Límites de esta versión

El esquema del JSON es aditivo. No se altera RLS ni las migraciones aprobadas. La política de cobertura/vigencia del feed se conserva; el nuevo límite de 185 días para los inputs de balance/acciones usados es una barrera adicional documentada en la entrega.

La fuente IR trimestral, conciliación completa de deuda/caja/leases/dilución, FCFF/FCFE/NWC y supuestos económicos continúan pendientes. No diseñar estados visuales que los presenten terminados. Las capturas de demo usan cifras reales pero transporte/sesión locales simulados y lo identifican explícitamente.
