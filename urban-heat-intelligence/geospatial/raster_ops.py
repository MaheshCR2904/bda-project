"""Raster metadata inspection, clipping, and zonal statistics via Rasterio."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import numpy as np

from geospatial.gates import GeospatialDependencyError


def _require_rasterio() -> tuple[Any, Any]:
    try:
        rasterio = importlib.import_module("rasterio")
        mask_mod = importlib.import_module("rasterio.mask")
        return rasterio, mask_mod
    except ImportError as exc:
        raise GeospatialDependencyError(
            "rasterio is required for raster operations. Run inside WSL2 spark-py312."
        ) from exc


def inspect_raster_metadata(raster_path: str | Path) -> dict[str, Any]:
    """Read technical raster metadata without modifying the input GeoTIFF."""
    rasterio, _ = _require_rasterio()
    path = Path(raster_path)
    if not path.is_file():
        raise FileNotFoundError(f"Raster file not found: {path}")

    with rasterio.open(path) as src:
        return {
            "path": str(path),
            "driver": src.driver,
            "crs": str(src.crs) if src.crs else None,
            "width": int(src.width),
            "height": int(src.height),
            "count": int(src.count),
            "dtypes": list(src.dtypes),
            "nodata": src.nodata,
            "resolution": [float(src.res[0]), float(src.res[1])],
            "bounds": [float(v) for v in src.bounds],
        }


def clip_raster_to_geometry(
    raster_path: str | Path,
    zones_gdf: Any,
    output_path: str | Path | None = None,
    band_index: int = 1,
    preserve_source_nodata: bool = False,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Clip a raster band to a GeoDataFrame geometry footprint (reprojecting zones if needed)."""
    rasterio, mask_mod = _require_rasterio()
    path = Path(raster_path)
    with rasterio.open(path) as src:
        if src.crs is None:
            raise ValueError(f"Raster '{path}' has no CRS defined.")
        aligned_zones = zones_gdf.to_crs(src.crs) if str(zones_gdf.crs) != str(src.crs) else zones_gdf
        geoms = [geom.__geo_interface__ for geom in aligned_zones.geometry if geom is not None and not geom.is_empty]
        if not geoms:
            raise ValueError("No valid geometries supplied for raster clipping.")

        out_image, out_transform = mask_mod.mask(
            src,
            geoms,
            crop=True,
            indexes=band_index,
            filled=False,
        )
        out_meta = src.meta.copy()
        out_meta.update(
            {
                "height": out_image.shape[0] if out_image.ndim == 2 else out_image.shape[1],
                "width": out_image.shape[1] if out_image.ndim == 2 else out_image.shape[2],
                "count": 1,
                "transform": out_transform,
            }
        )

        arr = np.ma.filled(out_image.astype(np.float64), np.nan)
        if src.nodata is not None:
            arr = np.where(arr == float(src.nodata), np.nan, arr)

        if output_path is not None:
            dest = Path(output_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            write_meta = out_meta.copy()
            if preserve_source_nodata and src.nodata is not None:
                target_dtype = src.dtypes[band_index - 1]
                target_nodata = src.nodata
            else:
                target_dtype = "float32"
                target_nodata = -9999.0
            write_meta.update({"dtype": target_dtype, "nodata": target_nodata})
            out_arr = np.where(np.isnan(arr), target_nodata, arr).astype(target_dtype)
            with rasterio.open(dest, "w", **write_meta) as dst:
                dst.write(out_arr, 1)

        return arr, out_meta


def compute_raster_zonal_stats(
    raster_path: str | Path,
    zones_gdf: Any,
    zone_id_col: str = "zone_id",
    value_prefix: str = "val",
    band_index: int = 1,
    valid_min: float | None = None,
    valid_max: float | None = None,
) -> list[dict[str, Any]]:
    """Compute per-zone descriptive statistics over a GeoTIFF band."""
    rasterio, mask_mod = _require_rasterio()
    path = Path(raster_path)
    results: list[dict[str, Any]] = []

    with rasterio.open(path) as src:
        if src.crs is None:
            raise ValueError(f"Raster '{path}' has no CRS defined.")
        aligned = zones_gdf.to_crs(src.crs) if str(zones_gdf.crs) != str(src.crs) else zones_gdf
        nodata_val = src.nodata

        for idx, row in aligned.iterrows():
            zone_id = row[zone_id_col] if zone_id_col in aligned.columns else str(idx)
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            try:
                masked, _ = mask_mod.mask(
                    src,
                    [geom.__geo_interface__],
                    crop=True,
                    indexes=band_index,
                    filled=False,
                )
            except ValueError:
                # Zone polygon does not overlap raster extent.
                results.append(
                    {
                        zone_id_col: zone_id,
                        f"{value_prefix}_mean": None,
                        f"{value_prefix}_min": None,
                        f"{value_prefix}_max": None,
                        f"{value_prefix}_std": None,
                        f"{value_prefix}_median": None,
                        f"{value_prefix}_valid_pixels": 0,
                        f"{value_prefix}_total_pixels": 0,
                        f"{value_prefix}_valid_fraction": 0.0,
                    }
                )
                continue

            if np.ma.isMaskedArray(masked):
                valid_mask = ~np.ma.getmaskarray(masked)
                raw_vals = np.asarray(masked.data, dtype=np.float64)
            else:
                raw_vals = np.asarray(masked, dtype=np.float64)
                valid_mask = np.ones_like(raw_vals, dtype=bool)

            total_in_geom = int(np.sum(valid_mask))
            if nodata_val is not None:
                valid_mask &= raw_vals != float(nodata_val)
            valid_mask &= np.isfinite(raw_vals)
            if valid_min is not None:
                valid_mask &= raw_vals >= valid_min
            if valid_max is not None:
                valid_mask &= raw_vals <= valid_max

            vals = raw_vals[valid_mask]
            valid_cnt = int(vals.size)
            results.append(
                {
                    zone_id_col: zone_id,
                    f"{value_prefix}_mean": float(np.mean(vals)) if valid_cnt > 0 else None,
                    f"{value_prefix}_min": float(np.min(vals)) if valid_cnt > 0 else None,
                    f"{value_prefix}_max": float(np.max(vals)) if valid_cnt > 0 else None,
                    f"{value_prefix}_std": float(np.std(vals)) if valid_cnt > 0 else None,
                    f"{value_prefix}_median": float(np.median(vals)) if valid_cnt > 0 else None,
                    f"{value_prefix}_valid_pixels": valid_cnt,
                    f"{value_prefix}_total_pixels": total_in_geom,
                    f"{value_prefix}_valid_fraction": (
                        float(valid_cnt / total_in_geom) if total_in_geom > 0 else 0.0
                    ),
                }
            )

    return results
