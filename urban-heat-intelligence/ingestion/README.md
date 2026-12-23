# Ingestion Module (Phase 2)

Modular, configuration-driven multi-source data acquisition pipeline for **Urban Heat Intelligence & Environmental Inequality Analytics**.

## 1. Architecture

```text
config/settings.yaml + config/cities.yaml + .env
                    │
                    ▼
           IngestionManager (manager.py)
            ├── SourceRegistry (registry.py)
            │    ├── landsat.py        (USGS Landsat Collection 2 L2SP STAC/M2M)
            │    ├── modis.py          (NASA MODIS MOD11A2 v061 via Earthdata CMR)
            │    ├── era5.py           (Copernicus CDS API ERA5 Single Levels)
            │    ├── worldpop.py       (WorldPop 100m UN-Adjusted India Grid)
            │    └── openstreetmap.py  (OSM Overpass API Vector Extract)
            ├── StreamDownloader (downloader.py) + Validators (validators.py)
            ├── MetadataStore (metadata.py) + DatasetMetadata (schemas/)
            └── Reporting (reporting.py) -> data/raw/metadata/ingestion_report.json
```

## 2. Supported Sources & Scientific Distinctions

| Source | Official Product / API | Spatial / Temporal Resolution | Auth Required | Key Limitations & Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Landsat** | USGS Landsat Collection 2 Level-2 (`landsat-c2l2-st`) via LandsatLook STAC & EROS M2M | 30m multispectral / 100m thermal resampled to 30m; 16-day (8-day combined L8/L9) | Yes (`USGS_EROS_USERNAME`, `USGS_EROS_TOKEN`) | Bounded STAC search (`max_items`, cloud-cover filter) prevents pulling entire archive. |
| **MODIS** | NASA `MOD11A2` Collection `061` via Earthdata CMR | 1000m (1 km Sinusoidal grid); 8-day composite | Yes (`NASA_EARTHDATA_TOKEN`) | **Not equivalent to Landsat 30m resolution**; cloud-gap sensitive; requires Sinusoidal reprojection in Phase 4. |
| **ERA5** | Copernicus CDS `reanalysis-era5-single-levels` | 0.25° (~27.8 km); hourly | Yes (`CDS_API_KEY`) | **`2m_temperature` is modeled 2m air temperature, NOT satellite Land Surface Temperature (LST).** |
| **WorldPop** | WorldPop UN-Adjusted Population Count (`wpgpunadj`, ISO3: `IND`) | 100m (3 arc-seconds); annual (2000–2020) | No | Top-down census disaggregation model; national India file requires Phase 4 city clipping and `max_file_size_bytes` guard. |
| **OpenStreetMap** | Overpass API (`buildings`, `roads`, `landuse`, `green_spaces`, `water_bodies`) | Vector; live snapshot | No | Crowdsourced coverage varies across wards; subject to Overpass rate limits and timeouts. |

## 3. Land Surface Temperature (LST) vs. Air Temperature

- **Land Surface Temperature (Landsat / MODIS)**: Radiometric skin temperature of the Earth's surface (rooftops, asphalt, soil, tree canopy) observed from orbit. Exhibits sharp spatial variation across urban materials.
- **Near-Surface Air Temperature (ERA5 `2m_temperature`)**: Modeled atmospheric temperature at 2 meters above ground on a ~27.8 km reanalysis grid. Provides background meteorological context rather than intra-urban surface heat hotspots.

## 4. CLI Commands

Run from `urban-heat-intelligence/`:

```powershell
python -m ingestion --list-sources
python -m ingestion --source openstreetmap --dry-run
python -m ingestion --source worldpop --dry-run
python -m ingestion --source landsat --dry-run
python -m ingestion --all --dry-run
python -m ingestion --source worldpop
python -m ingestion --all
python -m ingestion --report
```

## 5. Storage & Metadata Format

- Raw downloads are streamed via `.part` temporary files into `data/raw/<source>/` only after passing size, HTML-rejection, and format plausibility checks (`json`, `csv`, `zip`, `netcdf`, `geotiff`).
- Reproducible SHA-256 checksums and provenance metadata are stored as JSON in `data/raw/metadata/<source>_<city>_<dataset>.metadata.json`.
- Duplicate validated files are automatically skipped (`download_status="skipped"`).
- When required credentials or verified city bounding boxes (`config/cities.yaml`) are absent, adapters record `download_status="unavailable"` with clear blockers instead of fabricating data.

## 6. Extending Sources & Cities

- **Add a new city**: Copy the city block in `config/cities.yaml` with verified `min_lon`, `min_lat`, `max_lon`, `max_lat`, and `country_code`, then run `python -m ingestion --all --city <city_id>`.
- **Add a new source**: Subclass `BaseSourceAdapter` in `ingestion/sources/<new_source>.py`, implement `check_prerequisites`, `build_plan`, and `_execute_download`, register it in `SourceRegistry`, and add its configuration block under `ingestion.sources` in `config/settings.yaml`.
