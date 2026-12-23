"""Coordinate Reference System (CRS) validation and reprojection utilities."""

from __future__ import annotations

import importlib
import math
from typing import Any

from geospatial.gates import GeospatialDependencyError


def _require_pyproj() -> Any:
    try:
        return importlib.import_module("pyproj")
    except ImportError as exc:
        raise GeospatialDependencyError(
            "pyproj is required for CRS validation and coordinate transforms."
        ) from exc


def validate_crs_string(crs_value: str) -> str:
    """Validate a CRS string using pyproj and return normalized authority/WKT string."""
    if not crs_value or "PLACEHOLDER" in crs_value.upper():
        raise ValueError(f"CRS value is missing or unverified placeholder: '{crs_value}'")
    pyproj = _require_pyproj()
    crs = pyproj.CRS.from_user_input(crs_value)
    auth = crs.to_authority()
    return f"{auth[0]}:{auth[1]}" if auth else crs.to_string()


def derive_utm_crs_from_lon_lat(lon: float, lat: float) -> str:
    """Compute the standard WGS84 UTM EPSG code from verified longitude/latitude."""
    if not (-180.0 <= lon <= 180.0) or not (-80.0 <= lat <= 84.0):
        raise ValueError(f"Coordinates out of UTM bounds: lon={lon}, lat={lat}")
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    epsg_prefix = 32600 if lat >= 0 else 32700
    return f"EPSG:{epsg_prefix + zone}"


def resolve_city_metric_crs(city_config: dict[str, Any]) -> str:
    """Resolve a verified metric CRS from city configuration without inventing coordinates."""
    geo = city_config.get("geography", {})
    utm_val = str(geo.get("utm_zone_crs", "")).strip()
    if utm_val and "PLACEHOLDER" not in utm_val.upper():
        return validate_crs_string(utm_val)

    bbox = geo.get("bounding_box", {})
    coords = (
        bbox.get("min_lon"),
        bbox.get("min_lat"),
        bbox.get("max_lon"),
        bbox.get("max_lat"),
    )
    if any(v is None for v in coords):
        raise ValueError(
            "Cannot determine metric UTM CRS: both utm_zone_crs and bounding_box are unverified placeholders."
        )
    center_lon = (float(bbox["min_lon"]) + float(bbox["max_lon"])) / 2.0
    center_lat = (float(bbox["min_lat"]) + float(bbox["max_lat"])) / 2.0
    return derive_utm_crs_from_lon_lat(center_lon, center_lat)


def reproject_geodataframe(gdf: Any, target_crs: str) -> Any:
    """Reproject a GeoDataFrame to `target_crs`, validating CRS presence first."""
    if getattr(gdf, "crs", None) is None:
        raise ValueError("Input GeoDataFrame has no CRS defined; cannot reproject safely.")
    normalized = validate_crs_string(target_crs)
    if str(gdf.crs) == normalized:
        return gdf.copy()
    return gdf.to_crs(normalized)
