# Backend Module

FastAPI service layer for Urban Heat Intelligence & Environmental Inequality Analytics.

## Phase 1–6 Endpoints
Implemented in `backend/app/main.py`:
- `GET /` — Project identity and welcome message.
- `GET /api/health` — Runtime health, Python version, configuration status, and active environment.
- `GET /api/ingestion/sources` — Read-only source adapter status and blockers.
- `GET /api/ingestion/datasets` — Read-only recorded Phase 2 dataset metadata.
- `GET /api/ingestion/report` — Read-only Phase 2 inventory summary report.
- `GET /api/analytics/status` — Real-data activation gate status and Phase 5 output availability.
- `GET /api/analytics/exposure` — Persisted real population exposure report (`blocked` / `unavailable` when real inputs are absent).
- `GET /api/analytics/inequality` — Persisted real Heat Inequality Index report (`blocked` / `unavailable` when real inputs are absent).
- `GET /api/cooling/status` — Phase 6 activation gate and persisted cooling priority availability.
- `GET /api/cooling/priority` — Paginated ranked Cooling Priority zones (`blocked` / `unavailable` when real inputs are absent).
- `GET /api/cooling/priority/summary` — CPS summary, completeness, sensitivity analysis, and provenance.
- `GET /api/cooling/recommendations` — Preliminary cooling intervention suggestions (filterable by `zone_id` and `intervention_type`).
- `GET /api/cooling/zones/{zone_id}` — Zone-level CPS score, rank, and preliminary recommendations (`404` for unknown zones when results exist).
