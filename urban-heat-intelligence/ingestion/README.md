# Ingestion Module

Planned for **Phase 2: Data Ingestion & HDFS Storage**.

## Responsibilities
- Acquire multi-source urban heat and environmental inequality datasets for configured cities (starting with Bengaluru, Karnataka, India):
  - NASA Landsat thermal / surface reflectance imagery
  - MODIS Land Surface Temperature (LST) and vegetation indices (NDVI/EVI)
  - ERA5 climate and meteorological reanalysis variables
  - WorldPop gridded population estimates
  - OpenStreetMap (OSM) urban fabric, road, building, and green-space extracts
- Store raw payloads under `data/raw/` locally during staging and publish partitioned raw datasets to Hadoop HDFS (`/user/urban_heat_intelligence/<city>/raw/`).
- Validate checksums, schemas, and metadata without hardcoding credentials.
