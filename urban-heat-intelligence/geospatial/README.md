# Geospatial Module

Planned for **Phase 4: Geospatial Analytics & Spatial Joins**.

## Responsibilities
- Handle raster reprojection, clipping to verified municipal/ward boundaries, and zonal statistics using `rasterio`, `geopandas`, and `shapely`.
- Execute distributed spatial indexing, grid tessellation, and spatial joins using Apache Sedona on top of Apache Spark.
- Maintain strict Coordinate Reference System (CRS) consistency (`EPSG:4326` storage and verified local UTM CRS for metric area/distance operations).
