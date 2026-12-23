# Geospatial Module (Phase 4)

Geospatial processing, satellite LST/NDVI preparation, urban land-use extraction, and real-data activation gating.

## 1. Scientific & Engineering Guardrails

- **Real-Data Activation Gate (`gates.py`)**: Production execution checks that `config/cities.yaml` contains a verified non-placeholder bounding box & boundary file, Phase 2 `MetadataStore` holds validated SHA-256-verified datasets, and required libraries (`shapely`, `pyproj`, `geopandas`, `rasterio`) are installed. Otherwise it returns `status="blocked"` or `"unavailable"`.
- **Sensor & Resolution Separation (`lst_processor.py`)**:
  - **Landsat Collection 2 L2SP** (`30m` grid / `100m` thermal resampled): `DN * 0.00341802 + 149.0 - 273.15`
  - **MODIS MOD11A2 v061** (`1000m` grid): `DN * 0.02 - 273.15`
  - **ERA5 `2m_temperature`** (`~27.8 km`): kept strictly as `air_temperature_2m`, never merged into LST columns.
- **NDVI Guard (`ndvi_processor.py`)**: Computes `(NIR - Red) / (NIR + Red)` **only** from calibrated `surface_reflectance` inputs, masking zero denominators and bounding results to `[-1.0, 1.0]`.

## 2. Module Layout

- `gates.py` — Real-data activation gates & dependency inspection
- `crs.py` — CRS validation, UTM derivation (from verified coordinates only), and GeoDataFrame reprojection
- `raster_ops.py` — GeoTIFF metadata inspection, geometry clipping, and zonal statistics via `rasterio`
- `lst_processor.py` — Separate Landsat & MODIS LST conversion and ERA5 air-temperature summarization
- `ndvi_processor.py` — Surface-reflectance-gated NDVI calculation
- `land_use.py` — Overpass OSM feature classification and metric zone coverage ratios
- `spatial_integration.py` — Metric spatial grid tessellation, layer integration, and Sedona readiness check
- `hdfs_sync.py` — Activation-gated export of verified Phase 4 outputs to HDFS `/user/urban_heat_intelligence/processed/`
