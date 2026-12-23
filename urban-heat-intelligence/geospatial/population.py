"""WorldPop gridded population extraction and completeness checks (Phase 5)."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from geospatial.gates import GeospatialDependencyError


def extract_worldpop_zone_population(
    population_raster: str | Path,
    zones_gdf: Any,
    zone_id_col: str = "zone_id",
    area_col: str = "cell_area_m2",
) -> list[dict[str, Any]]:
    """Aggregate WorldPop population counts per zone polygon.

    Strictly distinguishes missing/non-overlapping raster pixels (`None`) from
    verified zero-count pixels (`0.0`). Never imputes missing population as zero.
    """
    try:
        rasterio = importlib.import_module("rasterio")
        mask_mod = importlib.import_module("rasterio.mask")
    except ImportError as exc:
        raise GeospatialDependencyError(
            "rasterio is required to extract WorldPop zonal population counts."
        ) from exc

    raster_path = Path(population_raster)
    if not raster_path.is_file():
        raise FileNotFoundError(f"WorldPop raster not found: {raster_path}")

    results: list[dict[str, Any]] = []
    with rasterio.open(raster_path) as src:
        if src.crs is None:
            raise ValueError(f"WorldPop raster '{raster_path}' has no CRS defined.")
        aligned = (
            zones_gdf.to_crs(src.crs)
            if str(zones_gdf.crs) != str(src.crs)
            else zones_gdf
        )
        nodata_val = src.nodata

        for idx, row in aligned.iterrows():
            zone_id = row[zone_id_col] if zone_id_col in aligned.columns else str(idx)
            geom = row.geometry
            area_m2 = (
                float(row[area_col])
                if area_col in aligned.columns and pd.notna(row[area_col])
                else None
            )

            if geom is None or geom.is_empty:
                results.append(
                    {
                        zone_id_col: zone_id,
                        "population_sum": None,
                        "population_density_per_km2": None,
                        "pop_valid_pixels": 0,
                        "pop_total_pixels": 0,
                        "pop_valid_fraction": 0.0,
                    }
                )
                continue

            try:
                masked, _ = mask_mod.mask(
                    src,
                    [geom.__geo_interface__],
                    crop=True,
                    indexes=1,
                    filled=False,
                )
            except ValueError:
                results.append(
                    {
                        zone_id_col: zone_id,
                        "population_sum": None,
                        "population_density_per_km2": None,
                        "pop_valid_pixels": 0,
                        "pop_total_pixels": 0,
                        "pop_valid_fraction": 0.0,
                    }
                )
                continue

            if np.ma.isMaskedArray(masked):
                in_geom_mask = ~np.ma.getmaskarray(masked)
                raw_vals = np.asarray(masked.data, dtype=np.float64)
            else:
                raw_vals = np.asarray(masked, dtype=np.float64)
                in_geom_mask = np.ones_like(raw_vals, dtype=bool)

            total_in_geom = int(np.sum(in_geom_mask))
            valid_mask = in_geom_mask & np.isfinite(raw_vals) & (raw_vals >= 0.0)
            if nodata_val is not None:
                valid_mask &= raw_vals != float(nodata_val)

            vals = raw_vals[valid_mask]
            valid_cnt = int(vals.size)

            if valid_cnt == 0:
                pop_sum: float | None = None
                pop_density: float | None = None
            else:
                pop_sum = float(np.sum(vals))
                pop_density = (
                    float(pop_sum / (area_m2 / 1_000_000.0))
                    if area_m2 is not None and area_m2 > 0.0
                    else None
                )

            results.append(
                {
                    zone_id_col: zone_id,
                    "population_sum": pop_sum,
                    "population_density_per_km2": pop_density,
                    "pop_valid_pixels": valid_cnt,
                    "pop_total_pixels": total_in_geom,
                    "pop_valid_fraction": (
                        float(valid_cnt / total_in_geom) if total_in_geom > 0 else 0.0
                    ),
                }
            )

    return results


def summarize_population_completeness(
    df: pd.DataFrame,
    pop_col: str = "population_sum",
) -> dict[str, Any]:
    """Report population data completeness without imputing missing entries."""
    total = int(len(df))
    if total == 0 or pop_col not in df.columns:
        return {
            "total_zones": total,
            "valid_population_zones": 0,
            "missing_population_zones": total,
            "completeness_ratio": 0.0,
            "total_population": None,
        }

    series = pd.to_numeric(df[pop_col], errors="coerce")
    valid = series[series.notna() & np.isfinite(series) & (series >= 0.0)]
    valid_count = int(len(valid))
    return {
        "total_zones": total,
        "valid_population_zones": valid_count,
        "missing_population_zones": total - valid_count,
        "completeness_ratio": float(valid_count / total) if total > 0 else 0.0,
        "total_population": float(valid.sum()) if valid_count > 0 else None,
    }
