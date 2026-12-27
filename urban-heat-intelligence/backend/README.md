# Backend Module

FastAPI service layer for Urban Heat Intelligence & Environmental Inequality Analytics.

## Intended Runtime (Ubuntu WSL2 Python 3.12)
Launch the FastAPI backend using the WSL2 geospatial + Spark virtual environment (`/home/mahi/.venvs/spark-py312`) so `shapely`, `pyproj`, `geopandas`, `rasterio`, and `pyspark` are active:

```bash
source /home/mahi/.venvs/spark-py312/bin/activate
cd "/mnt/d/SEM3/bda project/urban-heat-intelligence"
python run.py
```

Or run the convenience launcher:

```bash
bash scripts/start_backend_wsl.sh
```

Verify active interpreter & dependencies via `/api/health` or `/api/system/status`.

## Authentication, MongoDB & RBAC (Phase B)
See [docs/auth_and_mongodb.md](../docs/auth_and_mongodb.md) for the MongoDB operational database architecture, Argon2id/JWT security design, and role permissions (`standard_user`, `analyst`, `admin`):
- `POST /api/auth/register` — Public registration (assigns `standard_user`).
- `POST /api/auth/login` — Credential verification, access JWT, HttpOnly refresh cookie + CSRF token.
- `POST /api/auth/refresh` — Double-submit CSRF check, refresh token rotation, and reuse detection.
- `POST /api/auth/logout` — Revokes active refresh session family and clears auth cookies.
- `GET /api/auth/me` & `PATCH /api/auth/me` — Read and update permitted profile attributes.
- `POST /api/auth/change-password` — Argon2id password change with session revocation.
- `GET /api/admin/users`, `PATCH /api/admin/users/{user_id}/role`, `PATCH /api/admin/users/{user_id}/status`, `GET /api/admin/audit-logs` — Admin-only RBAC and sanitized audit log endpoints.
- `GET /api/analyst/workspace-summary` — Analyst/Admin protected workspace check.

## Endpoints
Implemented in `backend/app/main.py`, `backend/app/geo_boundary.py`, and `backend/app/system_diagnostics.py`:
- `GET /` — Project identity and welcome message.
- `GET /api/health` — Runtime health, active Python interpreter/version, WSL flag, configuration status, and environment.
- `GET /api/geo/boundary` — Validated city ward boundary GeoJSON (`EPSG:4326`), provenance, and authority/licence caveat (cached cleanly; failures never cached).
- `GET /api/system/status` — Bounded backend interpreter, geospatial dependencies, HDFS, Spark, boundary summary, dataset registry, and standardized layer-availability breakdown.
- `GET /api/ingestion/sources` — Read-only source adapter status and blockers.
- `GET /api/ingestion/datasets` — Read-only recorded Phase 2 dataset metadata.
- `GET /api/ingestion/report` — Read-only Phase 2 inventory summary report.
- `GET /api/ingestion/verify` — Explicit dataset SHA-256 integrity verification (`force_rehash=true` by default; dashboard GETs use cached metadata instead of hashing 2.1 GB per request).
- `GET /api/analytics/status` — Real-data activation gate status and Phase 5 output availability.
- `GET /api/analytics/exposure` — Persisted real population exposure report (`blocked` / `unavailable` when real inputs are absent).
- `GET /api/analytics/inequality` — Persisted real Heat Inequality Index report (`blocked` / `unavailable` when real inputs are absent).
- `GET /api/cooling/status` — Phase 6 activation gate and persisted cooling priority availability.
- `GET /api/cooling/priority` — Paginated ranked Cooling Priority zones (filterable by `category` and `zone_id`).
- `GET /api/cooling/priority/summary` — CPS summary, completeness, sensitivity analysis, and provenance.
- `GET /api/cooling/recommendations` — Preliminary cooling intervention suggestions (filterable by `zone_id` and `intervention_type`).
- `GET /api/cooling/zones/{zone_id}` — Zone-level CPS score, rank, and preliminary recommendations (`404` for unknown zones when results exist).
