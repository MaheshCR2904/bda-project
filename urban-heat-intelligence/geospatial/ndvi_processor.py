"""NDVI computation strictly gated to calibrated Red & NIR Surface Reflectance bands."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import numpy as np

from config.loader import get_geospatial_settings
from geospatial.gates import GeospatialDependencyError


class NDVIValidationError(ValueError):
    """Raised when NDVI inputs violate surface-reflectance or shape requirements."""


def compute_ndvi_from_surface_reflectance(
    red_band: np.ndarray,
    nir_band: np.ndarray,
    band_product_type: str = "surface_reflectance",
    is_scaled_reflectance: bool = True,
    reflectance_scale: float = 0.0000275,
    reflectance_offset: float = -0.2,
    valid_mask: np.ndarray | None = None,
) -> np.ndarray:
    """Compute NDVI = (NIR - Red) / (NIR + Red) from calibrated Surface Reflectance bands only.

    Rejects raw uncalibrated DN or non-surface-reflectance inputs when `band_product_type`
    is not `"surface_reflectance"`. Masks zero denominators and out-of-range artifacts.
    """
    if band_product_type.strip().lower() != "surface_reflectance":
        raise NDVIValidationError(
            f"NDVI requires calibrated 'surface_reflectance' bands; received '{band_product_type}'."
        )

    red = np.asarray(red_band, dtype=np.float64)
    nir = np.asarray(nir_band, dtype=np.float64)
    if red.shape != nir.shape:
        raise NDVIValidationError(
            f"Red band shape {red.shape} does not match NIR band shape {nir.shape}."
        )

    if not is_scaled_reflectance:
        red = red * reflectance_scale + reflectance_offset
        nir = nir * reflectance_scale + reflectance_offset

    valid = np.isfinite(red) & np.isfinite(nir)
    # Physical surface reflectance lies in [0, 1] (allow minor atmospheric overcorrection tolerance >= 0).
    valid &= (red >= 0.0) & (red <= 1.0) & (nir >= 0.0) & (nir <= 1.0)
    if valid_mask is not None:
        valid &= np.asarray(valid_mask, dtype=bool)

    denom = nir + red
    valid &= np.abs(denom) > 1e-12

    ndvi = np.full(red.shape, np.nan, dtype=np.float64)
    ndvi[valid] = np.clip((nir[valid] - red[valid]) / denom[valid], -1.0, 1.0)
    return ndvi


def process_ndvi_geotiff(
    red_raster: str | Path,
    nir_raster: str | Path,
    output_raster: str | Path,
    band_product_type: str = "surface_reflectance",
    is_scaled_reflectance: bool = True,
    red_band_index: int = 1,
    nir_band_index: int = 1,
) -> dict[str, Any]:
    """Compute NDVI from Red and NIR Surface Reflectance GeoTIFFs and write float32 GeoTIFF."""
    if band_product_type.strip().lower() != "surface_reflectance":
        raise NDVIValidationError(
            f"NDVI requires calibrated 'surface_reflectance' bands; received '{band_product_type}'."
        )

    try:
        rasterio = importlib.import_module("rasterio")
    except ImportError as exc:
        raise GeospatialDependencyError(
            "rasterio is required for NDVI GeoTIFF processing."
        ) from exc

    cfg = get_geospatial_settings().get("ndvi", {})
    scale = float(cfg.get("reflectance_scale", 0.0000275))
    offset = float(cfg.get("reflectance_offset", -0.2))

    red_path = Path(red_raster)
    nir_path = Path(nir_raster)
    out_path = Path(output_raster)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with rasterio.open(red_path) as red_src, rasterio.open(nir_path) as nir_src:
        if red_src.shape != nir_src.shape:
            raise NDVIValidationError(
                f"Raster dimensions mismatch: Red {red_src.shape} vs NIR {nir_src.shape}."
            )
        if red_src.crs != nir_src.crs:
            raise NDVIValidationError(
                f"Raster CRS mismatch: Red {red_src.crs} vs NIR {nir_src.crs}."
            )

        red_arr = red_src.read(red_band_index).astype(np.float64)
        nir_arr = nir_src.read(nir_band_index).astype(np.float64)
        if red_src.nodata is not None:
            red_arr = np.where(red_arr == float(red_src.nodata), np.nan, red_arr)
        if nir_src.nodata is not None:
            nir_arr = np.where(nir_arr == float(nir_src.nodata), np.nan, nir_arr)

        ndvi = compute_ndvi_from_surface_reflectance(
            red_band=red_arr,
            nir_band=nir_arr,
            band_product_type=band_product_type,
            is_scaled_reflectance=is_scaled_reflectance,
            reflectance_scale=scale,
            reflectance_offset=offset,
        )

        meta = red_src.meta.copy()
        meta.update({"dtype": "float32", "count": 1, "nodata": -9999.0})
        write_arr = np.where(np.isnan(ndvi), -9999.0, ndvi).astype(np.float32)
        with rasterio.open(out_path, "w", **meta) as dst:
            dst.write(write_arr, 1)

    valid_vals = ndvi[np.isfinite(ndvi)]
    return {
        "product": "ndvi",
        "band_product_type": band_product_type,
        "output_raster": str(out_path),
        "valid_pixel_count": int(valid_vals.size),
        "total_pixel_count": int(ndvi.size),
        "mean_ndvi": float(np.mean(valid_vals)) if valid_vals.size > 0 else None,
        "min_ndvi": float(np.min(valid_vals)) if valid_vals.size > 0 else None,
        "max_ndvi": float(np.max(valid_vals)) if valid_vals.size > 0 else None,
    }
