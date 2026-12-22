# Development Roadmap

## Phase 1: Project Foundation & Development Environment Setup (Completed)
- Inspect Windows 11 and Ubuntu WSL2 development environments without modifying existing working setups.
- Establish modular directory structure (`data/`, `ingestion/`, `processing/`, `geospatial/`, `analytics/`, `backend/`, `frontend/`, `config/`, `logs/`, `tests/`, `docs/`, `scripts/`).
- Implement YAML + `.env` central configuration (`config/settings.yaml`, `config/cities.yaml`, `config/loader.py`) with Bengaluru as the initial configurable city.
- Implement secret-safe rotating file & console logging (`config/logging_config.py`).
- Build non-destructive environment validation CLI (`scripts/environment_check.py`).
- Stand up minimal FastAPI backend (`backend/app/main.py`, `run.py`) with `/` and `/api/health`.
- Create foundational `pytest` suite (`tests/test_project_setup.py`) and project documentation.

## Phase 2: Data Acquisition & HDFS Ingestion Pipeline
- Install Ubuntu WSL2 Python tooling (`python3-pip`, `python3-venv`) and geospatial system libraries (`libgdal-dev`, `proj-bin`).
- Acquire and verify official administrative ward boundaries for Bengaluru (replacing placeholders in `config/cities.yaml`).
- Implement modular ingestion connectors in `ingestion/` for NASA Landsat, MODIS, ERA5, WorldPop, and OpenStreetMap.
- Start Hadoop HDFS in WSL2 and initialize `/user/urban_heat_intelligence/<city>/` zones.

## Phase 3: Distributed Processing with Apache Spark & PySpark
- Install standalone Apache Spark 3.5.x (prebuilt for Hadoop 3) in Ubuntu WSL2 and configure `SPARK_HOME`.
- Create a dedicated Python 3.11/3.12 virtual environment in WSL2 compatible with PySpark 3.5.x.
- Build PySpark and Spark SQL ETL jobs in `processing/` for temporal alignment, quality filtering, and Parquet serialization.

## Phase 4: Geospatial Analytics & Environmental Inequality Metrics
- Integrate Apache Sedona, GeoPandas, and Rasterio in `geospatial/` for raster-to-vector zonal statistics and spatial indexing.
- Implement Urban Heat Island (UHI) intensity, vegetation deficit, population heat exposure, and inequality indices in `analytics/`.

## Phase 5: FastAPI Analytics Endpoints & Query Layer
- Expand `backend/app/` with versioned `/api/v1/` routes for city metadata, spatial layers, time-series metrics, and inequality comparisons.
- Add request validation, pagination/filtering, and integration tests.

## Phase 6: Interactive Frontend Dashboard
- Scaffold React + Vite application in `frontend/`.
- Integrate Leaflet for interactive spatial heatmaps and Plotly for multi-variable environmental inequality visualizations.

## Phase 7: Multi-City Expansion & Evaluation
- Onboard additional Indian cities via `config/cities.yaml`.
- Benchmark Spark/HDFS pipeline performance, refine test coverage, and finalize MCA project report artifacts.
