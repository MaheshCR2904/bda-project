"""Spatial grid tessellation, zonal integration, and Apache Sedona readiness."""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from typing import Any

import pandas as pd

from geospatial.crs import reproject_geodataframe, validate_crs_string
from geospatial.gates import GeospatialDependencyError


def check_sedona_availability() -> dict[str, Any]:
    """Report whether Apache Sedona Python bindings are installed in active Python."""
    installed = importlib.util.find_spec("sedona") is not None
    return {
        "sedona_installed": installed,
        "fallback_engine": "geopandas_shapely",
        "note": (
            "Apache Sedona available for distributed Spark spatial joins."
            if installed
            else "Apache Sedona not installed; using GeoPandas/Shapely spatial integration."
        ),
    }


def create_metric_grid(
    boundary_gdf: Any,
    metric_crs: str,
    cell_size_meters: float = 500.0,
    zone_id_prefix: str = "cell",
) -> Any:
    """Create a metric square analysis grid clipped to verified boundary polygons."""
    if cell_size_meters <= 0:
        raise ValueError("cell_size_meters must be positive.")
    try:
        gpd = importlib.import_module("geopandas")
        shapely_box = importlib.import_module("shapely.geometry").box
    except ImportError as exc:
        raise GeospatialDependencyError(
            "geopandas and shapely are required to create spatial grids."
        ) from exc

    target_crs = validate_crs_string(metric_crs)
    boundary_m = reproject_geodataframe(boundary_gdf, target_crs)
    union_geom = boundary_m.geometry.union_all() if hasattr(boundary_m.geometry, "union_all") else boundary_m.geometry.unary_union
    minx, miny, maxx, maxy = union_geom.bounds

    min_cell_area = (cell_size_meters ** 2) * 0.01
    cells: list[dict[str, Any]] = []
    idx = 0
    x = minx
    while x < maxx:
        y = miny
        while y < maxy:
            poly = shapely_box(x, y, x + cell_size_meters, y + cell_size_meters)
            if poly.intersects(union_geom):
                clipped = poly.intersection(union_geom)
                if not clipped.is_empty and clipped.area >= min_cell_area:
                    idx += 1
                    centroid = clipped.centroid
                    cells.append(
                        {
                            "zone_id": f"{zone_id_prefix}_{idx:05d}",
                            "centroid_x_m": float(centroid.x),
                            "centroid_y_m": float(centroid.y),
                            "cell_area_m2": float(clipped.area),
                            "geometry": clipped,
                        }
                    )
            y += cell_size_meters
        x += cell_size_meters

    return gpd.GeoDataFrame(cells, geometry="geometry", crs=target_crs)


def integrate_spatial_layers(
    zones_gdf: Any,
    landsat_stats: list[dict[str, Any]] | None = None,
    modis_stats: list[dict[str, Any]] | None = None,
    ndvi_stats: list[dict[str, Any]] | None = None,
    land_use_stats: list[dict[str, Any]] | None = None,
    population_stats: list[dict[str, Any]] | None = None,
    era5_air_temp_c: float | None = None,
    zone_id_col: str = "zone_id",
) -> Any:
    """Join multi-source zonal summaries onto spatial zones while keeping resolutions distinct.

    - Landsat LST remains in `landsat_lst_*` columns (30m thermal product).
    - MODIS LST remains in `modis_lst_*` columns (1000m product).
    - ERA5 air temperature (if provided) is stored strictly as `era5_air_temp_c`
      and never merged into LST columns.
    """
    merged = zones_gdf.copy()
    for records in (landsat_stats, modis_stats, ndvi_stats, land_use_stats, population_stats):
        if records:
            df_part = pd.DataFrame(records)
            if zone_id_col in df_part.columns:
                # Drop overlapping non-key columns before merging cleanly.
                overlap = [
                    c for c in df_part.columns if c != zone_id_col and c in merged.columns
                ]
                if overlap:
                    df_part = df_part.drop(columns=overlap)
                merged = merged.merge(df_part, on=zone_id_col, how="left")

    if era5_air_temp_c is not None:
        merged["era5_air_temp_c"] = float(era5_air_temp_c)

    return merged


def export_integrated_layer(
    integrated_gdf: Any,
    output_dir: str | Path,
    layer_name: str,
    storage_crs: str = "EPSG:4326",
) -> dict[str, str]:
    """Export an integrated GeoDataFrame to GeoJSON (EPSG:4326) and tabular Parquet."""
    out_base = Path(output_dir)
    out_base.mkdir(parents=True, exist_ok=True)

    gdf_4326 = reproject_geodataframe(integrated_gdf, storage_crs)
    geojson_path = out_base / f"{layer_name}.geojson"
    gdf_4326.to_file(geojson_path, driver="GeoJSON")

    parquet_path = out_base / f"{layer_name}.parquet"
    df_tabular = pd.DataFrame(gdf_4326.drop(columns=["geometry"]))
    if importlib.util.find_spec("pyarrow") or importlib.util.find_spec("fastparquet"):
        df_tabular.to_parquet(parquet_path, index=False)
        tabular_key, tabular_path = "parquet", str(parquet_path)
    else:
        csv_path = out_base / f"{layer_name}.csv"
        df_tabular.to_csv(csv_path, index=False)
        tabular_key, tabular_path = "csv", str(csv_path)

    return {
        "geojson": str(geojson_path),
        tabular_key: tabular_path,
    }
