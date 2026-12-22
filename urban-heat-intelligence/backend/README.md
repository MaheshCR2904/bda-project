# Backend Module

FastAPI service layer for Urban Heat Intelligence & Environmental Inequality Analytics.

## Phase 1 Status
Currently implements minimal foundational endpoints in `backend/app/main.py`:
- `GET /` — Project identity and welcome message.
- `GET /api/health` — Runtime health, Python version, configuration status, and active environment.

## Future Phases
- Expose REST endpoints for city metadata, spatial heat layers, time-series trends, and environmental inequality indicators backed by Spark/HDFS curated outputs.
