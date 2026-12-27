"""Read-only city boundary loader with structural validation and safe caching."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from config.loader import ConfigurationError, get_city_config, resolve_project_path

_BOUNDARY_LOCK = threading.Lock()
_BOUNDARY_CACHE: dict[str, dict[str, Any]] = {}


class BoundaryLoadError(RuntimeError):
    """Raised when a configured city boundary cannot be loaded or validated."""

    def __init__(self, message: str, status_code: int = 404) -> None:
        super().__init__(message)
        self.status_code = status_code


def invalidate_boundary_cache(city_id: str | None = None) -> None:
    """Clear cached parsed GeoJSON boundaries globally or for one city."""
    with _BOUNDARY_LOCK:
        if city_id is None:
            _BOUNDARY_CACHE.clear()
        else:
            _BOUNDARY_CACHE.pop(city_id.strip().lower(), None)


def _extract_geometry_types(features: list[dict[str, Any]]) -> list[str]:
    geom_types: set[str] = set()
    for feat in features:
        if not isinstance(feat, dict):
            continue
        geom = feat.get("geometry")
        if isinstance(geom, dict) and geom.get("type"):
            geom_types.add(str(geom["type"]))
    return sorted(geom_types)


def _validate_geojson_epsg4326(geojson: Any) -> tuple[bool, str | None]:
    """Validate minimal FeatureCollection structure and WGS84 coordinate bounds."""
    if not isinstance(geojson, dict) or geojson.get("type") != "FeatureCollection":
        return False, "Boundary file is not a valid GeoJSON FeatureCollection."
    features = geojson.get("features")
    if not isinstance(features, list) or len(features) == 0:
        return False, "Boundary GeoJSON FeatureCollection contains no features."

    crs_meta = geojson.get("crs")
    if isinstance(crs_meta, dict):
        crs_name = str(crs_meta.get("properties", {}).get("name", "")).upper()
        if crs_name and "4326" not in crs_name and "CRS84" not in crs_name:
            return False, f"Boundary CRS '{crs_name}' is not EPSG:4326."

    # Sample first coordinate found to confirm geographic lon/lat degrees for web mapping.
    def _first_pair(coords: Any) -> tuple[float, float] | None:
        if (
            isinstance(coords, (list, tuple))
            and len(coords) >= 2
            and isinstance(coords[0], (int, float))
            and isinstance(coords[1], (int, float))
        ):
            return float(coords[0]), float(coords[1])
        if isinstance(coords, (list, tuple)):
            for item in coords:
                found = _first_pair(item)
                if found is not None:
                    return found
        return None

    for feat in features:
        if not isinstance(feat, dict) or not isinstance(feat.get("geometry"), dict):
            return False, "Boundary GeoJSON contains a feature with missing geometry."
        pair = _first_pair(feat["geometry"].get("coordinates"))
        if pair is None:
            return False, "Boundary GeoJSON contains empty coordinates."
        lon, lat = pair
        if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            return (
                False,
                f"Boundary coordinates ({lon}, {lat}) appear projected rather than EPSG:4326.",
            )
        break

    return True, None


def _build_limitations(geo_cfg: dict[str, Any]) -> list[str]:
    limitations: list[str] = []
    note = str(geo_cfg.get("boundary_authority_note", "")).strip()
    if note:
        limitations.append(note)
    else:
        limitations.append(
            "Verify independent source authority and licensing before citing boundary outputs as official municipal records."
        )
    limitations.append(
        "Boundary display alone confirms geometry availability; analytical layers require validated Phase 2-6 datasets."
    )
    return limitations


def _load_provenance_metadata(geo_cfg: dict[str, Any]) -> dict[str, Any]:
    meta_rel = str(geo_cfg.get("boundary_metadata_file", "")).strip()
    file_meta: dict[str, Any] = {}
    if meta_rel:
        meta_path = resolve_project_path(meta_rel)
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    file_meta = loaded
            except Exception:
                file_meta = {}

    return {
        "dataset_name": geo_cfg.get("boundary_dataset_name") or file_meta.get("dataset"),
        "boundary_vintage": geo_cfg.get("boundary_vintage") or file_meta.get("administrative_vintage"),
        "source_file": geo_cfg.get("original_source_file") or file_meta.get("source_file"),
        "validated_file": geo_cfg.get("administrative_boundary_source"),
        "source_sha256": geo_cfg.get("original_source_sha256") or file_meta.get("source_sha256"),
        "validated_file_sha256": (
            geo_cfg.get("validated_file_sha256") or file_meta.get("validated_file_sha256")
        ),
        "source_url": file_meta.get("source_url"),
        "licence": file_meta.get("licence", "Pending independent verification"),
        "repair_method": file_meta.get("repair_method"),
        "validation_date": file_meta.get("validation_date"),
    }


def load_city_boundary(city_id: str | None = None) -> dict[str, Any]:
    """Load, validate, and cache a city's configured GeoJSON boundary in EPSG:4326."""
    try:
        city_cfg = get_city_config(city_id=city_id)
    except ConfigurationError as exc:
        raise BoundaryLoadError(str(exc), status_code=404) from exc

    resolved_city = str(city_cfg.get("id", city_id or "unknown")).lower()
    geo_cfg = city_cfg.get("geography", {}) if isinstance(city_cfg.get("geography"), dict) else {}
    source_rel = str(geo_cfg.get("administrative_boundary_source", "")).strip()

    if not source_rel or "PLACEHOLDER" in source_rel.upper():
        raise BoundaryLoadError(
            f"City '{resolved_city}' has no configured boundary file (still a placeholder).",
            status_code=422,
        )

    boundary_path = resolve_project_path(source_rel)
    if not boundary_path.is_file():
        raise BoundaryLoadError(
            f"Configured boundary GeoJSON file does not exist: {source_rel}",
            status_code=404,
        )

    stat = boundary_path.stat()
    resolved_str = str(boundary_path.resolve())

    with _BOUNDARY_LOCK:
        cached = _BOUNDARY_CACHE.get(resolved_city)
        if (
            cached is not None
            and cached["path"] == resolved_str
            and cached["size"] == stat.st_size
            and cached["mtime_ns"] == stat.st_mtime_ns
        ):
            return {**cached["payload"], "cache_hit": True}

    try:
        geojson = json.loads(boundary_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise BoundaryLoadError(
            f"Failed to parse boundary GeoJSON '{source_rel}': {exc}",
            status_code=422,
        ) from exc

    valid_geo, err_msg = _validate_geojson_epsg4326(geojson)
    if not valid_geo:
        raise BoundaryLoadError(err_msg or "Invalid boundary GeoJSON.", status_code=422)

    features = geojson["features"]
    geom_types = _extract_geometry_types(features)
    ward_id_field = str(geo_cfg.get("ward_id_field", "ward_key"))
    bbox = geo_cfg.get("bounding_box", {})
    centroid = geo_cfg.get("centroid", {})

    payload: dict[str, Any] = {
        "city": resolved_city,
        "boundary_id": f"{resolved_city}_{boundary_path.stem}",
        "dataset_name": str(
            geo_cfg.get("boundary_dataset_name", f"{resolved_city} ward boundary")
        ),
        "geometry_type": ", ".join(geom_types) if geom_types else "Polygon",
        "crs": "EPSG:4326",
        "analysis_crs": str(geo_cfg.get("utm_zone_crs", "EPSG:32643")),
        "feature_count": len(features),
        "ward_id_field": ward_id_field,
        "bounding_box": bbox,
        "centroid": centroid,
        "validation_status": str(
            bbox.get("status", "VALIDATED_GEOMETRY_PENDING_LICENCE_VERIFICATION")
        ).lower(),
        "provenance": _load_provenance_metadata(geo_cfg),
        "limitations": _build_limitations(geo_cfg),
        "geojson": geojson,
        "loaded_at_monotonic": time.monotonic(),
    }
    # Remove internal timing helper before caching response dict.
    payload.pop("loaded_at_monotonic", None)

    with _BOUNDARY_LOCK:
        _BOUNDARY_CACHE[resolved_city] = {
            "path": resolved_str,
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "payload": payload,
        }

    return {**payload, "cache_hit": False}


def get_boundary_summary(city_id: str | None = None) -> dict[str, Any]:
    """Return boundary metadata summary without returning the full GeoJSON payload."""
    try:
        loaded = load_city_boundary(city_id=city_id)
    except BoundaryLoadError as exc:
        return {
            "available": False,
            "status": "unavailable" if exc.status_code == 404 else "blocked",
            "city": (city_id or "unknown").lower(),
            "error": str(exc),
            "feature_count": 0,
            "crs": None,
            "limitations": [],
        }

    return {
        "available": True,
        "status": "available",
        "city": loaded["city"],
        "boundary_id": loaded["boundary_id"],
        "dataset_name": loaded["dataset_name"],
        "geometry_type": loaded["geometry_type"],
        "crs": loaded["crs"],
        "analysis_crs": loaded["analysis_crs"],
        "feature_count": loaded["feature_count"],
        "ward_id_field": loaded["ward_id_field"],
        "validation_status": loaded["validation_status"],
        "bounding_box": loaded["bounding_box"],
        "centroid": loaded["centroid"],
        "provenance": loaded["provenance"],
        "limitations": loaded["limitations"],
    }
