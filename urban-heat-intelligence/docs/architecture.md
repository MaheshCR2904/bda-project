# System Architecture — Urban Heat Intelligence

## 1. Architectural Overview

**Urban Heat Intelligence & Environmental Inequality Analytics Using Big Data** is designed as a modular, city-configurable Big Data and geospatial analytics platform. While **Bengaluru, Karnataka, India** is the primary study area, every pipeline layer reads city metadata and spatial parameters from `config/cities.yaml` and `config/settings.yaml` so additional Indian cities can be onboarded through configuration rather than code rewrites.

## 2. Planned End-to-End Data Flow

```text
+-------------------------------------------------------------------------+
| 1. DATA SOURCES                                                         |
|  - NASA Landsat (Thermal & Surface Reflectance)                         |
|  - MODIS (Land Surface Temperature & NDVI/EVI Vegetation)               |
|  - ERA5 (Meteorological & Climate Reanalysis)                           |
|  - WorldPop (Gridded Population Estimates)                              |
|  - OpenStreetMap (Buildings, Roads, Land Use, Green Spaces)             |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 2. DATA INGESTION (ingestion/ - Phase 2 Implemented)                    |
|  - Config-driven adapters: Landsat, MODIS, ERA5, WorldPop, OpenStreetMap|
|  - Prerequisite checks (verified bbox + .env credentials)               |
|  - Streaming HTTP downloader with retry/backoff, HTML-rejection,        |
|    SHA-256 checksums, format validation, and duplicate prevention       |
|  - Local raw staging in data/raw/<source>/ & JSON metadata inventory    |
|    in data/raw/metadata/ (HDFS upload ready once HDFS service starts)   |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 3. DISTRIBUTED STORAGE: HADOOP HDFS (Phase 3 Implemented)               |
|  - Base path: /user/urban_heat_intelligence/                            |
|  - Zones: raw/ | staging/ | cleaned/ | processed/ | metadata/ | logs/   |
|  - Hosted in Ubuntu WSL2 (Hadoop 3.3.6, hdfs://localhost:9000, Java 8)  |
|  - Managed via processing/hdfs_client.py (non-destructive, dupe-safe)   |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 4. BIG DATA PROCESSING: APACHE SPARK / PYSPARK (processing/ - Phase 3)  |
|  - Standalone Spark 3.5.10 + isolated Python 3.12 / PySpark 3.5.10 venv |
|  - Local execution mode (local[*]) on single-machine WSL2 environment   |
|  - Spark readers/writers (CSV, JSON, Parquet), technical data-quality   |
|    validation, lineage tagging, and pandas vs. PySpark benchmarking     |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 5. GEOSPATIAL & SPATIAL ANALYTICS (geospatial/ & analytics/ - Phase 4)  |
|  - Real-data activation gate (verified city boundary + validated inputs)|
|  - Separate Landsat (30m) & MODIS (1000m) LST, SR-only NDVI, OSM        |
|    land-use metrics, temporal comparisons, and Getis-Ord Gi* hotspots   |
|  - Strictly separates ERA5 2m air temp from satellite LST               |
|  - Deferred to later phases: Heat Inequality Index & Cooling Priority   |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 6. INEQUALITY, COOLING PRIORITY & FASTAPI SERVING (Phases 5 & 6)        |
|  - WorldPop population extraction (geospatial/population.py)            |
|  - Population-weighted LST exposure & HII v1.0 (analytics/exposure.py,  |
|    analytics/inequality.py) with strict incomplete-zone exclusion       |
|  - Cooling Priority Score (CPS v1.0) & preliminary intervention         |
|    planning (analytics/cooling_priority.py, cooling_recommendations.py) |
|  - Read-only /api/analytics/* and /api/cooling/* returning explicit     |
|    blocked/unavailable payloads until real datasets are processed       |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 7. INTERACTIVE DASHBOARD: REACT + VITE + LEAFLET + PLOTLY (Phase 7)     |
|  - Dark GIS shell (frontend/src/) consuming 13 FastAPI endpoints        |
|  - Overview, Heat Map (Leaflet), Vegetation, Population Exposure, HII,  |
|    Cooling Priority (filters/pagination), Temporal, Data Sources,       |
|    System Status, and Settings                                          |
|  - Honest empty/blocked states when verified real datasets are absent   |
+-------------------------------------------------------------------------+
```

## 3. Environment Topology (Windows 11 + Ubuntu WSL2)

- **Windows 11 Host**: Python application development, VS Code editing, FastAPI service development, pytest execution, and future React/Vite frontend development.
- **Ubuntu WSL2**: Distributed Big Data runtime hosting **Hadoop 3.3.6 HDFS** (`/home/mahi/hadoop`, `hdfs://localhost:9000`, OpenJDK 8) and the future **Apache Spark + PySpark + Sedona** execution environment.

## 4. Configuration & Security Principles

- **Central Configuration**: `config/settings.yaml` stores environment, HDFS, Spark, logging, path, and backend settings; `config/cities.yaml` stores extensible per-city metadata with explicit placeholders until verified official boundaries are ingested.
- **Secret Isolation**: `.env` holds local overrides and future API credentials and is excluded from Git via `.gitignore`; only `.env.example` is tracked.
- **Log Redaction**: `config/logging_config.py` applies a `SensitiveDataFilter` to prevent accidental leakage of tokens, passwords, or API keys in `logs/`.
