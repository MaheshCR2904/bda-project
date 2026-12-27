# Urban Heat Intelligence & Environmental Inequality Analytics Using Big Data

A modular Big Data and geospatial analytics platform for studying urban heat island (UHI) patterns and environmental inequality, built for **Bengaluru, Karnataka, India** and architected to support additional Indian cities through configuration.

> **Current Stage:** Phase 7 — Interactive Frontend Dashboard (React + Vite + Leaflet + Plotly, real-data gated; multi-city onboarding & final evaluation remain in Phase 8).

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
| **Frontend Dashboard** | React 18, Vite 6, TypeScript, Tailwind CSS, Leaflet, Plotly.js, Axios *(Phase 7)* |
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
│   ├── raw/                  # Staged raw downloads per source (excluded from Git)
│   │   ├── landsat/
│   │   ├── modis/
│   │   ├── era5/
│   │   ├── worldpop/
│   │   ├── openstreetmap/
│   │   └── metadata/         # Reproducible JSON metadata & ingestion_report.json
│   ├── cleaned/              # Standardized intermediate data
│   ├── processed/            # Curated analytical outputs
│   └── external/             # Reference boundaries and external lookups
├── ingestion/                # Phase 2 multi-source ingestion CLI & adapters
├── processing/               # Phase 3 HDFS client, Spark I/O, quality, pipeline, benchmark
├── geospatial/               # Phase 4 CRS, LST, NDVI, land-use, spatial integration, HDFS sync
├── analytics/                # Phase 4 temporal comparisons, Gi* hotspots, gated orchestrator
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   └── main.py           # FastAPI application (Phase 1 foundation)
│   └── README.md
├── frontend/                 # Phase 7 React + Vite + Leaflet + Plotly dashboard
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

## 10. Backend Startup Instructions (Intended WSL2 Python 3.12 Runtime)

Start the FastAPI backend inside Ubuntu WSL2 using `/home/mahi/.venvs/spark-py312` so geospatial (`shapely`, `pyproj`, `geopandas`, `rasterio`) and `pyspark` packages are active:

```bash
source /home/mahi/.venvs/spark-py312/bin/activate
cd "/mnt/d/SEM3/bda project/urban-heat-intelligence"
python -c "import sys; print(sys.executable, sys.version)"
python run.py
```

Or run:

```bash
bash scripts/start_backend_wsl.sh
```

Health check URL: `http://127.0.0.1:8000/api/health`
Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

**Troubleshooting:**
- If System Status reports missing geospatial packages (`shapely`, `pyproj`, `geopandas`, `rasterio`), confirm you did not launch `python run.py` from Windows Python `3.14`; stop any Windows server holding port `8000` and start via `scripts/start_backend_wsl.sh`.
- If `scripts/start_backend_wsl.sh` reports HDFS unavailable, start Hadoop daemons in WSL2 with `start-dfs.sh && hdfs dfsadmin -safemode wait`.

## 11. API Endpoint Documentation

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Returns project name, version, phase, default city, and welcome message. |
| `GET` | `/api/health` | Returns service status, Python version/executable, WSL flag, configuration status, active environment, and UTC timestamp. |
| `GET` | `/api/geo/boundary` | Validated city ward boundary GeoJSON (`EPSG:4326`), feature count, provenance, and authority/licence caveat. |
| `GET` | `/api/system/status` | Bounded backend runtime, geospatial dependencies, HDFS/Spark/MongoDB probes, boundary summary, and standardized layer availability. |
| `POST` | `/api/auth/register` | Public user registration (Argon2id password hash, assigns `standard_user`). |
| `POST` | `/api/auth/login` | Credential verification issuing access JWT + HttpOnly refresh cookie. |
| `POST` | `/api/auth/refresh` | CSRF-protected refresh token rotation with reuse detection. |
| `POST` | `/api/auth/logout` | Session family revocation and cookie clearing. |
| `GET`/`PATCH` | `/api/auth/me` | View profile and update permitted profile attributes (read-only email/role). |
| `POST` | `/api/auth/change-password` | Change password cleanly and revoke active refresh sessions. |
| `GET`/`PATCH` | `/api/admin/*` | Admin-only user management (`users`, `role`, `status`) and `audit-logs` inspection. |
| `GET` | `/api/ingestion/sources` | Read-only list of configured ingestion sources, product info, and readiness/blockers (no secrets exposed). |
| `GET` | `/api/ingestion/datasets` | Read-only list of recorded dataset metadata entries (supports `?source=` and `?city=` filters). |
| `GET` | `/api/ingestion/report` | Read-only aggregated ingestion status summary (`downloaded`, `validated`, `failed`, `skipped`, `unavailable`). |
| `GET` | `/api/ingestion/verify` | Explicit dataset SHA-256 verification (`?force_rehash=true`) separate from fast dashboard reads. |
| `GET` | `/api/analytics/status` | Real-data activation gate status, blockers, and Phase 5 output availability. |
| `GET` | `/api/analytics/exposure` | Persisted real population heat exposure report, or explicit `blocked`/`unavailable` payload without fabricated values. |
| `GET` | `/api/analytics/inequality` | Persisted real Heat Inequality Index (HII v1.0) report, methodology, and exclusions, or explicit `blocked`/`unavailable` payload. |
| `GET` | `/api/cooling/status` | Phase 6 real-data activation gate status and persisted output availability. |
| `GET` | `/api/cooling/priority` | Paginated ranked Cooling Priority zones (`CPS v1.0`), or explicit `blocked`/`unavailable` payload. |
| `GET` | `/api/cooling/priority/summary` | CPS summary, completeness, sensitivity analysis, and provenance metadata. |
| `GET` | `/api/cooling/recommendations` | Preliminary cooling intervention suggestions (requires local feasibility verification). |
| `GET` | `/api/cooling/zones/{zone_id}` | Zone-level CPS score, rank, and preliminary recommendations (`404` for unknown zones when results exist). |

## 12. Multi-Source Data Ingestion CLI (Phase 2)

See [ingestion/README.md](ingestion/README.md) for full details on official products, credentials, spatial/temporal resolution differences (Landsat 30m vs. MODIS 1km), and the physical distinction between satellite Land Surface Temperature (LST) and ERA5 `2m_temperature` (air temperature).

```powershell
python -m ingestion --list-sources
python -m ingestion --source openstreetmap --dry-run
python -m ingestion --all --dry-run
python -m ingestion --report
```

## 13. Distributed Storage & Spark Processing (Phase 3)

See [processing/README.md](processing/README.md) for the Hadoop/Java/Spark/Python compatibility matrix, HDFS zone layout (`/user/urban_heat_intelligence/{raw,staging,cleaned,processed,metadata,logs}`), data-quality framework, and benchmark harness.

```powershell
# Windows host diagnostics (unit checks & config validation)
python scripts/hdfs_check.py
python scripts/spark_check.py
python scripts/distributed_environment_check.py
```

```bash
# Ubuntu WSL2 execution (Spark 3.5.10 + Python 3.12 venv + Hadoop 3.3.6)
source ~/.bashrc
source /home/mahi/.venvs/spark-py312/bin/activate
cd "/mnt/d/SEM3/bda project/urban-heat-intelligence"
start-dfs.sh
hdfs dfsadmin -safemode wait
python scripts/distributed_environment_check.py
python -m pytest -v
```

## 14. Geospatial & Spatial Analytics Infrastructure (Phase 4)

See [geospatial/README.md](geospatial/README.md) and [analytics/README.md](analytics/README.md) for the real-data activation gate, Landsat 30m vs. MODIS 1000m LST separation, SR-only NDVI rules, ERA5 2m air-temperature isolation, and Getis-Ord $G_i^*$ hotspot detection.

```powershell
# Windows host geospatial & gate diagnostics
python scripts/geospatial_check.py
```

```bash
# Ubuntu WSL2 geospatial & full Phase 1-4 verification
source ~/.bashrc
source /home/mahi/.venvs/spark-py312/bin/activate
cd "/mnt/d/SEM3/bda project/urban-heat-intelligence"
python scripts/geospatial_check.py
python -m pytest -v
```

## 15. Environmental Exposure, Heat Inequality & Cooling Priority (Phases 5 & 6)

See [analytics/README.md](analytics/README.md) for the HII v1.0 and CPS v1.0 formulas, normalization, weights, priority thresholds (`>=80` Very High, `60–79.99` High, `40–59.99` Medium, `<40` Low), missing-data exclusion rules, sensitivity analysis, preliminary intervention recommendation rules, and explicit non-official-standard disclaimers.

## 16. Interactive Frontend Dashboard (Phase 7)

See [frontend/README.md](frontend/README.md) for component architecture, Axios integration, Leaflet/Plotly rules, and honest empty/blocked-state behaviour.

```bash
# Terminal 1 (WSL2 Ubuntu — FastAPI backend with geospatial & Spark support)
bash scripts/start_backend_wsl.sh
```

```powershell
# Terminal 2 (Windows — React + Vite frontend)
cd "D:\SEM3\bda project\urban-heat-intelligence\frontend"
npm install
npm run dev
```

Frontend unit tests and production build:

```powershell
cd frontend
npm test
npm run build
```

## 17. Testing

Run the foundational backend test suite without requiring a running Hadoop cluster or external datasets:

```powershell
pytest -v
```

## 18. Development Roadmap

See [docs/development_roadmap.md](docs/development_roadmap.md) for the complete multi-phase implementation plan.
