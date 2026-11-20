Extractos de tablas oficiales, conservando columnas, espacios y saltos de página de `pdftotext -layout`.
Se prueban fechas fiscales, unidad en millones, columna nativa y acciones ponderadas (no EPS).
No son objetivos de Fair Value ni importes elegidos para acercarse a cotizaciones.

Fuentes y SHA-256 de los documentos completos: `docs/evidence/financial-ledger-five-2026-11-20.json`.
- NVDA: estados condensados del comunicado Q3 FY2027; se excluyó la narrativa comercial.
- TSM: estados condensados 3Q2026, incluida la nota «1 ADR equals 5 ordinary shares».
- ASML: resumen US GAAP Q3 2026; las tablas históricas al final permiten comprobar que no se confunden con el YTD actual.
- META/PFE: los contextos SEC exactos usados en regresión están en `../research_official_excerpts.json`.

Los extractos `meta-ix.html` y `pfe-ix.html` conservan contextos, unidades y hechos inline-XBRL originales de los documentos completos. `inline-metadata.json` identifica presentación, accession y URL. No contienen cantidades sintéticas de Fair Value. Se usan también variantes deliberadamente dañadas para verificar rechazos.
