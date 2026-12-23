# Development Roadmap

## Phase 1: Project Foundation & Development Environment Setup (Completed)
- Inspect Windows 11 and Ubuntu WSL2 development environments without modifying existing working setups.
- Establish modular directory structure (`data/`, `ingestion/`, `processing/`, `geospatial/`, `analytics/`, `backend/`, `frontend/`, `config/`, `logs/`, `tests/`, `docs/`, `scripts/`).
- Implement YAML + `.env` central configuration (`config/settings.yaml`, `config/cities.yaml`, `config/loader.py`) with Bengaluru as the initial configurable city.
- Implement secret-safe rotating file & console logging (`config/logging_config.py`).
- Build non-destructive environment validation CLI (`scripts/environment_check.py`).
- Stand up minimal FastAPI backend (`backend/app/main.py`, `run.py`) with `/` and `/api/health`.
- Create foundational `pytest` suite (`tests/test_project_setup.py`) and project documentation.

## Phase 2: Data Acquisition & Multi-Source Ingestion Module (Implemented)
- Created modular source adapters under `ingestion/sources/` for NASA/USGS Landsat (`landsat-c2l2-st`), NASA MODIS (`MOD11A2` v061), Copernicus ERA5 (`reanalysis-era5-single-levels`), WorldPop (`wpgpunadj`), and OpenStreetMap Overpass API.
- Implemented streaming downloader (`ingestion/downloader.py`), format/integrity validators (`ingestion/validators.py`), Pydantic metadata schema (`ingestion/schemas/dataset_metadata.py`), metadata persistence (`ingestion/metadata.py`), source registry (`ingestion/registry.py`), manager (`ingestion/manager.py`), reporting (`ingestion/reporting.py`), and `python -m ingestion` CLI with `--dry-run`.
- Added read-only FastAPI endpoints (`/api/ingestion/sources`, `/api/ingestion/datasets`, `/api/ingestion/report`).
- Remaining runtime prerequisites before live Bengaluru data pulls: populate verified Bengaluru bounding box in `config/cities.yaml` and configure `.env` tokens (`USGS_EROS_*`, `NASA_EARTHDATA_TOKEN`, `CDS_API_KEY`); start HDFS in WSL2 (`start-dfs.sh`) to push staged raw files to `/user/urban_heat_intelligence/`.

## Phase 3: Distributed Processing with Apache Spark & PySpark (Implemented)
- Verified existing Hadoop `3.3.6` (`OpenJDK 1.8.0_504`) in Ubuntu WSL2 without formatting the initialized NameNode or altering existing `/user/mahi` and `/user/sowndarya` data.
- Created `/user/urban_heat_intelligence/` zones (`raw/`, `staging/`, `cleaned/`, `processed/`, `metadata/`, `logs/`).
- Installed standalone **Apache Spark `3.5.10`** (`bin-hadoop3`) and an isolated **Python `3.12` + `PySpark 3.5.10`** virtual environment (`/home/mahi/.venvs/spark-py312`) in WSL2.
- Built `processing/` modules (`hdfs_client.py`, `spark_session.py`, `spark_reader.py`, `spark_writer.py`, `data_quality.py`, `transformations.py`, `pipeline.py`, `benchmark.py`) and diagnostics (`scripts/hdfs_check.py`, `scripts/spark_check.py`, `scripts/distributed_environment_check.py`).
- Deferred dataset-specific scientific transformations, spatial joins, and Heat Inequality Index calculations to Phase 4 once verified city boundaries and real datasets are acquired.

## Phase 4: Geospatial Analytics & Spatial Integration Infrastructure (Implemented)
- Built `geospatial/` (`gates.py`, `crs.py`, `raster_ops.py`, `lst_processor.py`, `ndvi_processor.py`, `land_use.py`, `spatial_integration.py`, `hdfs_sync.py`) and `analytics/` (`temporal.py`, `hotspots.py`, `pipeline.py`).
- Installed prebuilt geospatial wheels (`geopandas`, `rasterio`, `shapely`, `pyproj`, `scipy`) in the isolated Ubuntu WSL2 `/home/mahi/.venvs/spark-py312` environment while preserving Windows Python 3.14.3, Java 8, Hadoop 3.3.6, and Spark 3.5.10.
- Enforced real-data activation gates (`blocked`/`unavailable` when Bengaluru boundary or validated Phase 2 datasets are absent), separate Landsat 30m vs. MODIS 1000m vs. ERA5 2m air-temperature schemas, and SR-only NDVI guards.
- Deferred Heat Inequality Index and Cooling Priority ranking to subsequent phases.

## Phase 5: Population Exposure, Heat Inequality Index & API Endpoints (Implemented)
- Implemented WorldPop population extraction (`geospatial/population.py`), temperature-band population exposure (`analytics/exposure.py`), transparent min-max **Heat Inequality Index (HII v1.0)** (`analytics/inequality.py`), and gated orchestrator (`analytics/phase5_pipeline.py`).
- Enforced strict no-zero-imputation and missing-data exclusion rules across all exposure and HII calculations.
- Added read-only FastAPI endpoints (`/api/analytics/status`, `/api/analytics/exposure`, `/api/analytics/inequality`) returning explicit `blocked`/`unavailable` responses until real Bengaluru boundaries and validated datasets are processed.
- Kept Cooling Priority ranking deferred to Phase 6.

## Phase 6: Cooling Priority Ranking & Intervention Planning (Implemented)
- Implemented CPS v1.0 validation (`analytics/cooling_validation.py`), scoring & deterministic ranking with sensitivity analysis (`analytics/cooling_priority.py`), conditional intervention suggestions (`analytics/cooling_recommendations.py`), and gated pipeline (`analytics/phase6_pipeline.py`).
- Configured HDFS destination `/user/urban_heat_intelligence/processed/cooling_priority/` for verified real analytical outputs only.
- Added read-only FastAPI endpoints (`/api/cooling/status`, `/api/cooling/priority`, `/api/cooling/priority/summary`, `/api/cooling/recommendations`, `/api/cooling/zones/{zone_id}`).

## Phase 7: Interactive Frontend Dashboard (Implemented)
- Built React 18 + Vite + TypeScript + Tailwind CSS dark GIS intelligence dashboard in `frontend/` (`src/api/`, `src/components/`, `src/hooks/`, `src/pages/`, `src/routes/`, `src/styles/`, `src/types/`).
- Integrated all 13 FastAPI read-only endpoints across 10 pages (`Overview`, `Heat Map`, `Vegetation Analysis`, `Population Exposure`, `Heat Inequality`, `Cooling Priority`, `Temporal Analysis`, `Data Sources`, `System Status`, `Settings`).
- Enforced honest blocked/empty states (`"Data unavailable"`, `"Real data unavailable"`, backend blockers) and scientific guards (separate Landsat 30m vs. MODIS 1km, separate ERA5 2m air temperature, backend-only HII/CPS calculation, preliminary intervention disclaimers).
- Added Vitest + React Testing Library test suite (`frontend/src/test/Dashboard.test.tsx`) using `TEST_FIXTURE_ONLY` API mocks.

## Phase 8: Real-Data Onboarding, Multi-City Expansion & Final Evaluation (Pending)
- Onboard verified Bengaluru municipal boundaries, configure provider credentials in `.env`, acquire live datasets, and verify end-to-end Spark/HDFS execution on real inputs.
- Expand configuration to additional Indian cities via `config/cities.yaml`.
- Benchmark Spark/HDFS pipeline performance on real volumes and finalize MCA project report artifacts.
