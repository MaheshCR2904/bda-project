# Urban Heat Intelligence & Environmental Inequality Analytics Using Big Data

A modular Big Data and geospatial analytics platform for studying urban heat island (UHI) patterns and environmental inequality, built for **Bengaluru, Karnataka, India** and architected to support additional Indian cities through configuration.

> **Current Stage:** Phase 1 — Project Foundation & Development Environment Setup.

---

## 1. Project Introduction

Rapid urbanization alters land surface characteristics, reduces urban vegetation, and intensifies localized heat stress. This MCA individual project integrates multi-source satellite, climate, demographic, and urban-form datasets on a distributed Hadoop/Spark stack to examine how heat exposure varies across urban populations and neighborhoods.

## 2. Project Objectives

- Integrate heterogeneous Earth observation and socio-spatial datasets:
  - **NASA Landsat** thermal and surface reflectance imagery
  - **MODIS** land-surface temperature (LST) and vegetation indices
  - **ERA5** climate and weather reanalysis data
  - **WorldPop** gridded population estimates
  - **OpenStreetMap (OSM)** geographical and land-use features
- Store large multi-temporal datasets in **Hadoop HDFS**.
- Process and aggregate datasets at scale using **Apache Spark**, **PySpark**, and **Spark SQL**.
- Conduct spatial joins and raster analytics with **Apache Sedona**, **GeoPandas**, and **Rasterio**.
- Serve curated insights via **FastAPI** and visualize them in a **React + Vite + Leaflet + Plotly** dashboard.

## 3. Technology Stack

| Layer | Planned Technologies |
| :--- | :--- |
| **Language & Runtime** | Python 3.11–3.14, OpenJDK 8 / 11 / 17 |
| **Distributed Storage** | Hadoop HDFS (Hadoop 3.3.6 in Ubuntu WSL2) |
| **Big Data Processing** | Apache Spark, PySpark, Spark SQL |
| **Geospatial Analytics** | Apache Sedona, GeoPandas, Rasterio, Shapely |
| **Backend API** | FastAPI, Uvicorn, Pydantic, PyYAML, python-dotenv |
| **Frontend Dashboard** | React, Vite, Leaflet, Plotly *(Phase 6)* |
| **Testing & Quality** | pytest, httpx (`TestClient`) |

## 4. System Architecture Overview

Planned end-to-end pipeline:

```text
Data Sources -> Data Ingestion -> Hadoop HDFS -> Apache Spark -> Geospatial Analytics -> FastAPI -> React Dashboard
```

See [docs/architecture.md](docs/architecture.md) for detailed component responsibilities and environment topology.

## 5. Folder Structure

```text
urban-heat-intelligence/
├── data/
│   ├── raw/                  # Staged raw downloads (excluded from Git)
│   ├── cleaned/              # Standardized intermediate data
│   ├── processed/            # Curated analytical outputs
│   └── external/             # Reference boundaries and external lookups
├── ingestion/                # Phase 2 data acquisition connectors
├── processing/               # Phase 3 Spark / PySpark ETL jobs
├── geospatial/               # Phase 4 Sedona, GeoPandas, Rasterio logic
├── analytics/                # Phase 4 UHI and inequality metrics
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   └── main.py           # FastAPI application (Phase 1 foundation)
│   └── README.md
├── frontend/                 # Phase 6 React + Vite + Leaflet + Plotly UI
├── notebooks/                # Exploratory analysis notebooks
├── config/
│   ├── __init__.py
│   ├── loader.py             # Central YAML + .env configuration loader
│   ├── logging_config.py     # Reusable secret-safe logging setup
│   ├── settings.yaml         # Global application, HDFS, Spark, API settings
│   └── cities.yaml           # Extensible city registry (Bengaluru initial)
├── logs/                     # Rotating application & validation logs
├── tests/
│   ├── __init__.py
│   └── test_project_setup.py # Phase 1 foundation tests
├── docs/
│   ├── architecture.md
│   └── development_roadmap.md
├── scripts/
│   └── environment_check.py  # Non-destructive environment validator
├── .env.example              # Safe template for environment overrides
├── .gitignore
├── requirements.txt          # Phase 1 Python dependencies
├── README.md
└── run.py                    # FastAPI server entrypoint
```

## 6. Prerequisites & Inspected Environment Status

Environment inspection conducted during Phase 1 revealed:

- **Windows 11 Host**:
  - Python `3.14.3` and `pip` available.
  - OpenJDK `25.0.3` (`JAVA_HOME` configured) and Git `2.55.0`.
  - Hadoop and Spark are not installed natively on Windows (Big Data services reside in WSL2).
- **Ubuntu WSL2 (`/home/mahi`)**:
  - **Hadoop `3.3.6`** is installed at `/home/mahi/hadoop` (`HADOOP_HOME=$HOME/hadoop` in `~/.bashrc`) with `fs.defaultFS=hdfs://localhost:9000`. HDFS daemons are currently stopped.
  - **OpenJDK `1.8.0_504`** (`JAVA_HOME=/usr/lib/jvm/java-8-openjdk-amd64` in `~/.bashrc`).
  - **Python `3.14.4`** is installed, but `pip` / `venv` (`python3-pip`, `python3-venv`) are not yet installed in Ubuntu.
  - **Apache Spark / PySpark** is **not yet installed** as a standalone Spark distribution in Ubuntu WSL2 (required before Phase 3).

## 7. Ubuntu / WSL2 Setup Recommendations (For Upcoming Phases)

Without overwriting your working Hadoop `3.3.6` installation in `/home/mahi/hadoop`:

1. **Install Python packaging tools inside Ubuntu WSL2**:
   ```bash
   sudo apt update && sudo apt install -y python3-pip python3-venv
   ```
2. **Start and verify HDFS when needed (Phase 2+)**:
   ```bash
   start-dfs.sh
   jps
   hdfs dfs -ls /
   ```
3. **Install standalone Apache Spark (before Phase 3)**:
   - Download Apache Spark `3.5.x` (prebuilt for Hadoop 3) to e.g. `/opt/spark` or `~/spark` and export `SPARK_HOME` in `~/.bashrc`.
   - Use a Python `3.11` or `3.12` virtual environment in WSL2 for `pyspark>=3.5.0,<4.0.0` and `rasterio`/`geopandas` compatibility.

## 8. Python Virtual Environment Setup (Windows / Phase 1)

From inside `urban-heat-intelligence/`:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

On Ubuntu WSL2 (after installing `python3-venv`):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## 9. Environment Validation

Run the non-destructive validation script from `urban-heat-intelligence/`:

```powershell
python scripts/environment_check.py
```

- Logs are written to `logs/environment_check.log`.
- Reports `PASS`, `WARNING`, or `FAIL` for Python, Java, `JAVA_HOME`, `HADOOP_HOME`, `SPARK_HOME`, Hadoop CLI/version, HDFS CLI/connectivity, Spark, and PySpark.
- Run inside Ubuntu WSL2 as well (`python3 scripts/environment_check.py`) to inspect the WSL2 Hadoop/HDFS stack directly.

## 10. Backend Startup Instructions

Start the FastAPI backend from `urban-heat-intelligence/`:

```powershell
python run.py
```

Or directly via Uvicorn:

```powershell
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs`.

## 11. API Endpoint Documentation (Phase 1)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Returns project name, version, phase, default city, and welcome message. |
| `GET` | `/api/health` | Returns service status, Python version, configuration status, active environment, and UTC timestamp. |

## 12. Testing

Run the foundational test suite without requiring a running Hadoop cluster or external datasets:

```powershell
pytest -v
```

## 13. Development Roadmap

See [docs/development_roadmap.md](docs/development_roadmap.md) for the complete multi-phase implementation plan.
