"""Separate Landsat (30m) and MODIS (1000m) LST preparation and ERA5 air context."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import numpy as np

from config.loader import get_geospatial_settings
from geospatial.gates import GeospatialDependencyError

LANDSAT_LST_SCHEMA: dict[str, Any] = {
    "sensor_family": "landsat_c2l2",
    "native_resolution_m": 30,
    "thermal_band_native_m": 100,
    "temperature_domain": "land_surface_temperature",
    "unit": "celsius",
    "fields": ["zone_id", "landsat_lst_mean_c", "landsat_lst_min_c", "landsat_lst_max_c", "landsat_valid_fraction", "observation_date"],
}

MODIS_LST_SCHEMA: dict[str, Any] = {
    "sensor_family": "modis_mod11a2",
    "native_resolution_m": 1000,
    "temperature_domain": "land_surface_temperature",
    "unit": "celsius",
    "fields": ["zone_id", "modis_lst_mean_c", "modis_lst_min_c", "modis_lst_max_c", "modis_valid_fraction", "observation_date"],
}

ERA5_AIR_TEMP_SCHEMA: dict[str, Any] = {
    "sensor_family": "era5_single_levels",
    "native_resolution_m": 27800,
    "temperature_domain": "air_temperature_2m",
    "unit": "celsius",
    "fields": ["observation_date", "era5_air_temp_mean_c", "era5_air_temp_min_c", "era5_air_temp_max_c"],
}


def convert_landsat_dn_to_celsius(
    dn_array: np.ndarray,
    qa_valid_mask: np.ndarray | None = None,
    scale_factor: float = 0.00341802,
    offset_kelvin: float = 149.0,
    valid_dn_min: int = 1,
    valid_dn_max: int = 65535,
) -> np.ndarray:
    """Convert Landsat Collection 2 Level-2 thermal DN to Land Surface Temperature (deg C).

    Official USGS Collection 2 Level-2 ST scaling:
        LST_Kelvin = DN * 0.00341802 + 149.0
        LST_Celsius = LST_Kelvin - 273.15
    """
    arr = np.asarray(dn_array, dtype=np.float64)
    valid = np.isfinite(arr) & (arr >= valid_dn_min) & (arr <= valid_dn_max)
    if qa_valid_mask is not None:
        valid &= np.asarray(qa_valid_mask, dtype=bool)

    out = np.full(arr.shape, np.nan, dtype=np.float64)
    out[valid] = (arr[valid] * scale_factor + offset_kelvin) - 273.15
    return out


def convert_modis_dn_to_celsius(
    dn_array: np.ndarray,
    qa_valid_mask: np.ndarray | None = None,
    scale_factor: float = 0.02,
    valid_dn_min: int = 7500,
    valid_dn_max: int = 65535,
) -> np.ndarray:
    """Convert MODIS MOD11A2 LST DN (1 km grid) to Land Surface Temperature (deg C).

    Official NASA LP DAAC MOD11A2 v061 scaling:
        LST_Kelvin = DN * 0.02
        LST_Celsius = LST_Kelvin - 273.15
    """
    arr = np.asarray(dn_array, dtype=np.float64)
    valid = np.isfinite(arr) & (arr >= valid_dn_min) & (arr <= valid_dn_max)
    if qa_valid_mask is not None:
        valid &= np.asarray(qa_valid_mask, dtype=bool)

    out = np.full(arr.shape, np.nan, dtype=np.float64)
    out[valid] = (arr[valid] * scale_factor) - 273.15
    return out


def _process_lst_raster(
    input_raster: Path,
    output_raster: Path,
    converter_fn: Any,
    sensor_schema: dict[str, Any],
    qa_valid_mask: np.ndarray | None = None,
    band_index: int = 1,
    **converter_kwargs: Any,
) -> dict[str, Any]:
    try:
        rasterio = importlib.import_module("rasterio")
    except ImportError as exc:
        raise GeospatialDependencyError(
            "rasterio is required for GeoTIFF LST preparation."
        ) from exc

    src_path = Path(input_raster)
    dest_path = Path(output_raster)
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    with rasterio.open(src_path) as src:
        raw_dn = src.read(band_index).astype(np.float64)
        if src.nodata is not None:
            raw_dn = np.where(raw_dn == float(src.nodata), np.nan, raw_dn)
        celsius = converter_fn(raw_dn, qa_valid_mask=qa_valid_mask, **converter_kwargs)

        meta = src.meta.copy()
        meta.update({"dtype": "float32", "count": 1, "nodata": -9999.0})
        write_arr = np.where(np.isnan(celsius), -9999.0, celsius).astype(np.float32)
        with rasterio.open(dest_path, "w", **meta) as dst:
            dst.write(write_arr, 1)

    valid_vals = celsius[np.isfinite(celsius)]
    return {
        "sensor_family": sensor_schema["sensor_family"],
        "native_resolution_m": sensor_schema["native_resolution_m"],
        "temperature_domain": sensor_schema["temperature_domain"],
        "unit": "celsius",
        "input_raster": str(src_path),
        "output_raster": str(dest_path),
        "valid_pixel_count": int(valid_vals.size),
        "total_pixel_count": int(celsius.size),
        "mean_lst_c": float(np.mean(valid_vals)) if valid_vals.size > 0 else None,
        "min_lst_c": float(np.min(valid_vals)) if valid_vals.size > 0 else None,
        "max_lst_c": float(np.max(valid_vals)) if valid_vals.size > 0 else None,
    }


def prepare_landsat_lst_raster(
    input_raster: str | Path,
    output_raster: str | Path,
    qa_valid_mask: np.ndarray | None = None,
    band_index: int = 1,
) -> dict[str, Any]:
    """Prepare a Landsat Collection 2 Level-2 thermal raster in degrees Celsius (30m)."""
    cfg = get_geospatial_settings().get("landsat_lst", {})
    return _process_lst_raster(
        input_raster=Path(input_raster),
        output_raster=Path(output_raster),
        converter_fn=convert_landsat_dn_to_celsius,
        sensor_schema=LANDSAT_LST_SCHEMA,
        qa_valid_mask=qa_valid_mask,
        band_index=band_index,
        scale_factor=float(cfg.get("scale_factor", 0.00341802)),
        offset_kelvin=float(cfg.get("offset_kelvin", 149.0)),
        valid_dn_min=int(cfg.get("valid_dn_min", 1)),
        valid_dn_max=int(cfg.get("valid_dn_max", 65535)),
    )


def prepare_modis_lst_raster(
    input_raster: str | Path,
    output_raster: str | Path,
    qa_valid_mask: np.ndarray | None = None,
    band_index: int = 1,
) -> dict[str, Any]:
    """Prepare a MODIS MOD11A2 LST raster in degrees Celsius (1000m, kept separate from Landsat)."""
    cfg = get_geospatial_settings().get("modis_lst", {})
    return _process_lst_raster(
        input_raster=Path(input_raster),
        output_raster=Path(output_raster),
        converter_fn=convert_modis_dn_to_celsius,
        sensor_schema=MODIS_LST_SCHEMA,
        qa_valid_mask=qa_valid_mask,
        band_index=band_index,
        scale_factor=float(cfg.get("scale_factor", 0.02)),
        valid_dn_min=int(cfg.get("valid_dn_min", 7500)),
        valid_dn_max=int(cfg.get("valid_dn_max", 65535)),
    )


def summarize_era5_air_temperature(
    air_temp_kelvin: np.ndarray,
    observation_date: str | None = None,
) -> dict[str, Any]:
    """Summarize ERA5 2m air temperature in Celsius, strictly separated from satellite LST."""
    arr = np.asarray(air_temp_kelvin, dtype=np.float64)
    valid = arr[np.isfinite(arr)]
    celsius = valid - 273.15
    return {
        "sensor_family": ERA5_AIR_TEMP_SCHEMA["sensor_family"],
        "native_resolution_m": ERA5_AIR_TEMP_SCHEMA["native_resolution_m"],
        "temperature_domain": "air_temperature_2m",
        "is_land_surface_temperature": False,
        "observation_date": observation_date,
        "unit": "celsius",
        "sample_count": int(celsius.size),
        "era5_air_temp_mean_c": float(np.mean(celsius)) if celsius.size > 0 else None,
        "era5_air_temp_min_c": float(np.min(celsius)) if celsius.size > 0 else None,
        "era5_air_temp_max_c": float(np.max(celsius)) if celsius.size > 0 else None,
    }
