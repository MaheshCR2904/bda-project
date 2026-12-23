# Analytics Module (Phases 4–6)

Temporal analysis, cross-sensor comparisons, spatial hotspot detection, population heat exposure, Heat Inequality Index (HII v1.0), and Cooling Priority Ranking (CPS v1.0).

## Phase 4 Components
- `temporal.py`: Multi-date summaries, period delta comparisons, Landsat vs. MODIS coverage checks, and LST vs. ERA5 2m air-temperature context alignment.
- `hotspots.py`: Local Getis-Ord $G_i^*$ z-scores, two-sided p-values, and hotspot/coldspot classification over metric grid centroids.
- `pipeline.py`: `run_phase4_geospatial_analytics(...)`, strictly gated behind `check_real_data_activation(...)`.

## Phase 5 Components
- `exposure.py`: Computes population-weighted LST (`sum(pop_i * lst_i) / sum(pop_i)`), unweighted vs. population-weighted delta, and population shares across temperature bands (`<25°C`, `25–30°C`, `30–35°C`, `35–40°C`, `>=40°C`), excluding any zone missing LST or population without zero-imputation.
- `inequality.py`: Implements **Composite Heat Inequality Index (HII v1.0)** (`0.0–1.0`):
  $$\text{HII} = 0.45 \cdot \text{norm}(\text{LST}) + 0.30 \cdot \text{norm}(\text{PopMetric}) + 0.15 \cdot (1 - \text{norm}(\text{NDVI})) + 0.10 \cdot \text{norm}(\text{BuiltUp})$$
- `phase5_pipeline.py`: Real-data-gated orchestrator (`run_phase5_inequality_analytics`) requiring verified city boundaries, validated Phase 2 datasets (including WorldPop), and real Phase 4 spatial outputs.

## Phase 6 Components (Cooling Priority & Intervention Planning)
- `cooling_validation.py`: Validates CPS weights (non-negative, sum to `1.0`) and per-zone input completeness; rejects missing/NaN/inf/negative values without zero imputation.
- `cooling_priority.py`: Implements **Project-Defined Cooling Priority Score (CPS v1.0)** (`0–100` scale):
  $$\text{CPS} = 100 \times \left(0.30\,\text{norm}(\text{HeatHazard}) + 0.25\,\text{norm}(\text{PopExposure}) + 0.20\,\text{norm}(\text{VegDeficit}) + 0.10\,\text{norm}(\text{BuiltUp}) + 0.15\,\text{norm}(\text{HII})\right)$$
  - Priority Tiers (planning aids only, not official government risk classes): `Very High Priority` ($\ge 80$), `High Priority` ($60\text{--}79.99$), `Medium Priority` ($40\text{--}59.99$), `Low Priority` ($<40$).
  - Deterministic ranking (`1` = highest CPS) with sensitivity analysis across alternative weight scenarios.
- `cooling_recommendations.py`: Generates preliminary analytical intervention suggestions (urban tree plantation, green corridors, park improvements, cool roofs, shade infrastructure, permeable surfaces, vegetation protection) explicitly marked as requiring local feasibility verification.
- `phase6_pipeline.py`: Real-data-gated orchestrator (`run_phase6_cooling_priority`) requiring verified boundaries, validated Phase 2 datasets with SHA-256 checksums, real Phase 4 layers, and completed Phase 5 HII + exposure reports.

### HII v1.0 vs. CPS v1.0
- **HII v1.0 (0–1)** characterizes spatial co-occurrence of thermal hazard, population density, vegetation deficit, and built-up surface as an inequality metric.
- **CPS v1.0 (0–100)** combines physical stressors with Phase 5 HII (`15%`) into a planning-oriented prioritization score, accompanied by sensitivity checks to disclose multi-factor overlap. Neither is an official municipal risk standard.

## Deferred to Phase 7+
- Interactive frontend dashboard (React + Vite + Leaflet + Plotly)
