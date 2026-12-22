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
| 2. DATA INGESTION (ingestion/)                                          |
|  - API/batch downloaders with credential-safe .env config               |
|  - Checksum & metadata validation                                       |
|  - Local staging in data/raw/ & upload to HDFS raw zone                 |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 3. DISTRIBUTED STORAGE: HADOOP HDFS                                     |
|  - Base path: /user/urban_heat_intelligence/<city_id>/                  |
|  - Zones: raw/ -> cleaned/ -> processed/                                |
|  - Configured on Ubuntu WSL2 (Hadoop 3.3.6, hdfs://localhost:9000)      |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 4. BIG DATA PROCESSING: APACHE SPARK / PYSPARK (processing/)            |
|  - Distributed ETL, cloud/quality filtering, unit normalization         |
|  - Spark SQL aggregations & Parquet partitioning                        |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 5. GEOSPATIAL & INEQUALITY ANALYTICS (geospatial/ & analytics/)         |
|  - Apache Sedona, GeoPandas, Rasterio, Shapely                          |
|  - Ward/grid zonal statistics, UHI anomalies, exposure & equity metrics |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 6. API SERVING: FASTAPI (backend/app/)                                  |
|  - Config-driven REST endpoints with restricted CORS                    |
|  - Health checks, city registry, spatial & inequality JSON/GeoJSON APIs |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| 7. INTERACTIVE DASHBOARD: REACT + VITE + LEAFLET + PLOTLY (frontend/)   |
|  - City selector, heat island maps, ward inequality charts              |
+-------------------------------------------------------------------------+
```

## 3. Environment Topology (Windows 11 + Ubuntu WSL2)

- **Windows 11 Host**: Python application development, VS Code editing, FastAPI service development, pytest execution, and future React/Vite frontend development.
- **Ubuntu WSL2**: Distributed Big Data runtime hosting **Hadoop 3.3.6 HDFS** (`/home/mahi/hadoop`, `hdfs://localhost:9000`, OpenJDK 8) and the future **Apache Spark + PySpark + Sedona** execution environment.

## 4. Configuration & Security Principles

- **Central Configuration**: `config/settings.yaml` stores environment, HDFS, Spark, logging, path, and backend settings; `config/cities.yaml` stores extensible per-city metadata with explicit placeholders until verified official boundaries are ingested.
- **Secret Isolation**: `.env` holds local overrides and future API credentials and is excluded from Git via `.gitignore`; only `.env.example` is tracked.
- **Log Redaction**: `config/logging_config.py` applies a `SensitiveDataFilter` to prevent accidental leakage of tokens, passwords, or API keys in `logs/`.
