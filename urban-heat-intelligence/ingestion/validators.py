"""File integrity, format plausibility, and filename safety validators."""

from __future__ import annotations

import csv
import functools
import hashlib
import importlib
import importlib.util
import json
import math
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_HTML_MARKERS = (b"<!doctype html", b"<html", b"<head>", b"<title>", b"<body")
_TIFF_MAGICS = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
_NETCDF_MAGICS = (b"CDF\x01", b"CDF\x02", b"\x89HDF\r\n\x1a\n")


@dataclass
class ValidationResult:
    """Outcome of validating a downloaded file."""

    is_valid: bool
    status: str  # "validated" | "failed"
    reason: str
    details: dict[str, Any] = field(default_factory=dict)


def sanitize_filename(raw_name: str) -> str:
    """Convert an arbitrary filename into a safe basename with no path traversal."""
    base = Path(raw_name).name.replace("..", "_")
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        return "downloaded_dataset.dat"
    return cleaned[:180]


def compute_sha256(file_path: Path, chunk_size: int = 65536) -> str:
    """Compute SHA-256 hex digest using streaming reads."""
    digest = hashlib.sha256()
    with Path(file_path).open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def is_html_error_payload(file_path: Path, sniff_bytes: int = 1024) -> bool:
    """Detect HTML error/login pages masquerading as dataset files."""
    with Path(file_path).open("rb") as handle:
        head = handle.read(sniff_bytes).lstrip().lower()
    return any(head.startswith(marker) or marker in head[:256] for marker in _HTML_MARKERS)


def validate_file_size(
    file_path: Path,
    expected_content_length: int | None = None,
    max_file_size_bytes: int | None = None,
) -> ValidationResult:
    """Verify file exists, is non-empty, matches Content-Length, and respects max limit."""
    path = Path(file_path)
    if not path.is_file():
        return ValidationResult(False, "failed", f"File does not exist: {path}")

    size = path.stat().st_size
    if size <= 0:
        return ValidationResult(False, "failed", "Downloaded file is empty (0 bytes).")

    if max_file_size_bytes is not None and size > max_file_size_bytes:
        return ValidationResult(
            False,
            "failed",
            f"File size ({size} bytes) exceeds maximum allowed ({max_file_size_bytes} bytes).",
        )

    if expected_content_length is not None and expected_content_length > 0:
        if size != expected_content_length:
            return ValidationResult(
                False,
                "failed",
                f"Downloaded size ({size} bytes) does not match Content-Length ({expected_content_length} bytes).",
            )

    return ValidationResult(True, "validated", "File size verified.", {"file_size_bytes": size})


def validate_json_file(file_path: Path) -> ValidationResult:
    """Verify file is valid non-HTML JSON."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of JSON.")
    try:
        parsed = json.loads(Path(file_path).read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return ValidationResult(False, "failed", f"Invalid JSON content: {exc}")

    if not isinstance(parsed, (dict, list)):
        return ValidationResult(False, "failed", "JSON root must be an object or array.")
    return ValidationResult(True, "validated", "Valid JSON payload.")


def classify_osm_tags(tags: Any) -> str:
    """Classify an OSM tag mapping into canonical urban land-cover categories."""
    if not isinstance(tags, dict):
        return "other"
    building = str(tags.get("building", "")).strip().lower()
    if building and building != "no":
        return "building"
    if str(tags.get("natural", "")).strip().lower() == "water" or tags.get("waterway"):
        return "water"
    if (
        str(tags.get("leisure", "")).strip().lower()
        in {"park", "garden", "recreation_ground"}
        or str(tags.get("natural", "")).strip().lower() == "wood"
    ):
        return "green_space"
    landuse = str(tags.get("landuse", "")).strip().lower()
    if landuse in {"forest", "grass", "meadow", "orchard"}:
        return "green_space"
    if landuse in {"residential", "commercial", "industrial", "retail"}:
        return f"landuse_{landuse}"
    if tags.get("highway"):
        return "road"
    return "other"


def _is_valid_lon_lat(lon: Any, lat: Any) -> bool:
    if isinstance(lon, bool) or isinstance(lat, bool):
        return False
    try:
        lon_f = float(lon)
        lat_f = float(lat)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(lon_f) and math.isfinite(lat_f)):
        return False
    return -180.0 <= lon_f <= 180.0 and -90.0 <= lat_f <= 90.0


def _extract_coord_sequence(raw_geom: Any) -> tuple[list[tuple[float, float]] | None, str | None]:
    """Validate and extract an Overpass `geometry` coordinate sequence."""
    if not isinstance(raw_geom, list) or len(raw_geom) < 2:
        return None, "missing_or_short_geometry"
    coords: list[tuple[float, float]] = []
    for pt in raw_geom:
        if not isinstance(pt, dict) or "lon" not in pt or "lat" not in pt:
            return None, "malformed_coordinate_entry"
        if not _is_valid_lon_lat(pt["lon"], pt["lat"]):
            return None, "non_finite_or_out_of_range_coordinates"
        coords.append((float(pt["lon"]), float(pt["lat"])))
    return coords, None


@functools.lru_cache(maxsize=1)
def _get_shapely_geom_helpers() -> tuple[Any, Any, Any] | None:
    if (
        importlib.util.find_spec("shapely") is not None
        and importlib.util.find_spec("shapely.geometry") is not None
        and importlib.util.find_spec("shapely.ops") is not None
    ):
        geom_mod = importlib.import_module("shapely.geometry")
        ops_mod = importlib.import_module("shapely.ops")
        return geom_mod.Polygon, geom_mod.LineString, ops_mod
    return None


def _is_closed_ring_valid(coords: list[tuple[float, float]]) -> bool:
    """Check whether coordinates form a closed ring with >=3 distinct vertices."""
    if len(coords) < 4 or coords[0] != coords[-1]:
        return False
    distinct = set(coords[:-1])
    if len(distinct) < 3:
        return False
    helpers = _get_shapely_geom_helpers()
    if helpers is not None:
        polygon_cls, _, _ = helpers
        poly = polygon_cls(coords)
        return bool(not poly.is_empty and poly.is_valid and poly.area > 0.0)
    return True


def _are_segments_stitchable_to_ring(segments: list[list[tuple[float, float]]]) -> bool:
    """Verify whether open way segments can connect end-to-end into closed ring(s)."""
    if not segments:
        return False
    helpers = _get_shapely_geom_helpers()
    if helpers is not None:
        _, linestring_cls, ops = helpers
        lines = [linestring_cls(seg) for seg in segments if len(seg) >= 2]
        if not lines:
            return False
        polys = list(ops.polygonize(ops.unary_union(lines)))
        return any((not p.is_empty and p.is_valid and p.area > 0.0) for p in polys)

    endpoint_degree: dict[tuple[float, float], int] = {}
    for seg in segments:
        if len(seg) < 2:
            return False
        endpoint_degree[seg[0]] = endpoint_degree.get(seg[0], 0) + 1
        endpoint_degree[seg[-1]] = endpoint_degree.get(seg[-1], 0) + 1
    return bool(endpoint_degree) and all(deg >= 2 and deg % 2 == 0 for deg in endpoint_degree.values())


def _validate_osm_overpass_stream_header_and_elements(
    snapshot_timestamp: str | None,
    elements_iter: Any,
) -> ValidationResult:
    """Validate an iterable of OSM Overpass element dicts without loading all into RAM at once."""
    element_counts = {"total": 0, "node": 0, "way": 0, "relation": 0}
    geometry_counts = {
        "building_polygons": 0,
        "green_space_polygons": 0,
        "water_polygons": 0,
        "landuse_polygons": 0,
        "complete_polygons": 0,
        "road_lines": 0,
        "waterway_lines": 0,
        "point_nodes": 0,
        "center_only_elements": 0,
    }
    skipped_reasons: dict[str, int] = {}
    seen_ids: set[tuple[str, int]] = set()
    duplicate_ids: list[str] = []

    def _record_skip(reason: str) -> None:
        skipped_reasons[reason] = skipped_reasons.get(reason, 0) + 1

    for idx, elem in enumerate(elements_iter):
        element_counts["total"] += 1
        if not isinstance(elem, dict):
            return ValidationResult(
                False, "failed", f"Malformed OSM element at index {idx}: expected object."
            )
        elem_type = elem.get("type")
        elem_id = elem.get("id")
        if elem_type not in {"node", "way", "relation"}:
            return ValidationResult(
                False,
                "failed",
                f"Malformed OSM element at index {idx}: invalid type {elem_type!r}.",
            )
        if isinstance(elem_id, bool) or not isinstance(elem_id, int) or elem_id <= 0:
            return ValidationResult(
                False,
                "failed",
                f"Malformed OSM element at index {idx}: invalid integer id {elem_id!r}.",
            )
        tags = elem.get("tags", {})
        if tags is None:
            tags = {}
        if not isinstance(tags, dict):
            return ValidationResult(
                False,
                "failed",
                f"Malformed OSM element ({elem_type}/{elem_id}): 'tags' must be an object.",
            )

        key = (elem_type, elem_id)
        if key in seen_ids:
            duplicate_ids.append(f"{elem_type}:{elem_id}")
        else:
            seen_ids.add(key)

        element_counts[elem_type] += 1
        category = classify_osm_tags(tags)

        if elem_type == "node":
            if "lon" in elem and "lat" in elem and _is_valid_lon_lat(elem["lon"], elem["lat"]):
                geometry_counts["point_nodes"] += 1
            else:
                _record_skip("invalid_or_missing_node_coordinates")
            continue

        if elem_type == "way":
            raw_geom = elem.get("geometry")
            if raw_geom is None and isinstance(elem.get("center"), dict):
                geometry_counts["center_only_elements"] += 1
                _record_skip("center_only_way_without_geometry")
                continue
            coords, err = _extract_coord_sequence(raw_geom)
            if err or coords is None:
                _record_skip(err or "invalid_way_geometry")
                continue

            is_closed = len(coords) >= 4 and coords[0] == coords[-1]
            if category in {"building", "green_space"} or category.startswith("landuse_"):
                if not is_closed:
                    _record_skip("unclosed_polygon_way")
                    continue
                if not _is_closed_ring_valid(coords):
                    _record_skip("invalid_polygon_ring")
                    continue
                geometry_counts["complete_polygons"] += 1
                if category == "building":
                    geometry_counts["building_polygons"] += 1
                elif category == "green_space":
                    geometry_counts["green_space_polygons"] += 1
                else:
                    geometry_counts["landuse_polygons"] += 1
            elif category == "water":
                if is_closed and str(tags.get("natural", "")).lower() == "water":
                    if _is_closed_ring_valid(coords):
                        geometry_counts["complete_polygons"] += 1
                        geometry_counts["water_polygons"] += 1
                    else:
                        _record_skip("invalid_water_polygon_ring")
                elif is_closed and _is_closed_ring_valid(coords):
                    geometry_counts["complete_polygons"] += 1
                    geometry_counts["water_polygons"] += 1
                elif tags.get("waterway"):
                    if len(set(coords)) >= 2:
                        geometry_counts["waterway_lines"] += 1
                    else:
                        _record_skip("degenerate_waterway_line")
                else:
                    _record_skip("unclosed_water_polygon_way")
            elif category == "road":
                if len(set(coords)) >= 2:
                    geometry_counts["road_lines"] += 1
                else:
                    _record_skip("degenerate_road_line")
            else:
                if is_closed and _is_closed_ring_valid(coords):
                    geometry_counts["complete_polygons"] += 1
            continue

        members = elem.get("members")
        if not isinstance(members, list) or len(members) == 0:
            if isinstance(elem.get("center"), dict):
                geometry_counts["center_only_elements"] += 1
                _record_skip("center_only_relation_without_members")
            else:
                _record_skip("relation_missing_members")
            continue

        closed_outer = 0
        open_outer_segs: list[list[tuple[float, float]]] = []
        outer_missing_geom = 0
        outer_seen = 0
        inner_invalid = 0
        for member in members:
            if not isinstance(member, dict):
                inner_invalid += 1
                continue
            role = str(member.get("role", "")).strip().lower()
            if role == "inner":
                m_coords, m_err = _extract_coord_sequence(member.get("geometry"))
                if m_err or m_coords is None:
                    inner_invalid += 1
                continue
            if role != "outer":
                continue
            outer_seen += 1
            m_coords, m_err = _extract_coord_sequence(member.get("geometry"))
            if m_err or m_coords is None:
                outer_missing_geom += 1
                continue
            if len(m_coords) >= 4 and m_coords[0] == m_coords[-1]:
                if _is_closed_ring_valid(m_coords):
                    closed_outer += 1
                else:
                    _record_skip("invalid_relation_outer_ring")
            else:
                open_outer_segs.append(m_coords)

        if outer_seen == 0:
            _record_skip("relation_missing_outer_members")
            continue
        if inner_invalid > 0:
            _record_skip("relation_invalid_inner_member_geometry")
            continue

        stitched_outer = _are_segments_stitchable_to_ring(open_outer_segs)
        if outer_missing_geom > 0:
            _record_skip("relation_outer_member_missing_geometry")
            continue
        if closed_outer == 0 and not stitched_outer:
            _record_skip("relation_unreconstructable_multipolygon")
            continue
        if open_outer_segs and not stitched_outer:
            _record_skip("relation_unclosed_outer_segments")
            continue

        geometry_counts["complete_polygons"] += 1
        if category == "building":
            geometry_counts["building_polygons"] += 1
        elif category == "green_space":
            geometry_counts["green_space_polygons"] += 1
        elif category == "water":
            geometry_counts["water_polygons"] += 1
        elif category.startswith("landuse_"):
            geometry_counts["landuse_polygons"] += 1

    if element_counts["total"] == 0:
        return ValidationResult(
            False, "failed", "OSM Overpass response contains an empty 'elements' array."
        )

    limitations: list[str] = []
    if snapshot_timestamp is None:
        limitations.append("osm3s.timestamp_osm_base not supplied; exact snapshot time unknown.")
    if geometry_counts["road_lines"] == 0:
        limitations.append("No valid road LineString geometries present; road length metrics unavailable.")
    if geometry_counts["green_space_polygons"] == 0:
        limitations.append("No valid green-space polygon geometries present; green-space coverage unavailable.")
    if geometry_counts["water_polygons"] == 0:
        limitations.append("No valid water polygon geometries present; water coverage unavailable.")

    details: dict[str, Any] = {
        "snapshot_timestamp": snapshot_timestamp,
        "element_counts": element_counts,
        "geometry_counts": geometry_counts,
        "skipped_elements": {
            "total": sum(skipped_reasons.values()),
            "reasons": skipped_reasons,
        },
        "duplicate_element_ids": duplicate_ids,
        "validation_limitations": limitations,
    }

    if duplicate_ids:
        return ValidationResult(
            False,
            "failed",
            f"Duplicate OSM element IDs detected ({len(duplicate_ids)}): {', '.join(duplicate_ids[:5])}.",
            details,
        )

    if geometry_counts["complete_polygons"] == 0:
        if geometry_counts["center_only_elements"] > 0:
            reason = (
                "OSM Overpass response contains only center points without full polygon "
                "geometries; re-query using 'out geom;'."
            )
        elif element_counts["node"] > 0 and element_counts["way"] == 0 and element_counts["relation"] == 0:
            reason = (
                "OSM Overpass response contains only node/point elements and no polygon "
                "geometries for urban land-use analysis."
            )
        else:
            reason = (
                "OSM Overpass response contains no valid complete polygon geometries for "
                "analytical land-use features."
            )
        return ValidationResult(False, "failed", reason, details)

    return ValidationResult(
        True,
        "validated",
        "OSM Overpass payload passed domain geometry and integrity validation.",
        details,
    )


def validate_osm_overpass_payload(payload: Any) -> ValidationResult:
    """Run OSM-domain integrity, geometry, duplicate, and timestamp validation."""
    if not isinstance(payload, dict):
        return ValidationResult(False, "failed", "OSM Overpass payload must be a JSON object.")

    remark = payload.get("remark")
    if isinstance(remark, str) and any(
        err_kw in remark.lower()
        for err_kw in ("runtime error", "timed out", "out of memory", "error:")
    ):
        return ValidationResult(
            False,
            "failed",
            f"OSM Overpass response reported server remark error (possible truncation): {remark}",
        )

    if "elements" not in payload or not isinstance(payload["elements"], list):
        return ValidationResult(
            False, "failed", "OSM Overpass payload must contain an 'elements' array."
        )

    elements: list[Any] = payload["elements"]
    if len(elements) == 0:
        return ValidationResult(
            False, "failed", "OSM Overpass response contains an empty 'elements' array."
        )

    snapshot_timestamp: str | None = None
    osm3s = payload.get("osm3s")
    if osm3s is not None:
        if not isinstance(osm3s, dict):
            return ValidationResult(False, "failed", "OSM 'osm3s' header must be an object.")
        raw_ts = osm3s.get("timestamp_osm_base")
        if raw_ts is not None:
            if not isinstance(raw_ts, str) or not raw_ts.strip():
                return ValidationResult(
                    False, "failed", "OSM 'osm3s.timestamp_osm_base' must be a non-empty string."
                )
            ts_str = raw_ts.strip()
            try:
                datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            except ValueError as exc:
                return ValidationResult(
                    False,
                    "failed",
                    f"Invalid ISO-8601 osm3s.timestamp_osm_base '{ts_str}': {exc}",
                )
            snapshot_timestamp = ts_str

    return _validate_osm_overpass_stream_header_and_elements(
        snapshot_timestamp=snapshot_timestamp,
        elements_iter=elements,
    )


def validate_osm_overpass_file(file_path: Path) -> ValidationResult:
    """Validate an Overpass JSON file against OSM domain integrity and geometry rules.

    Supports streaming line-by-line element parsing for line-delimited merged
    Overpass extracts (O(1) element memory) and standard JSON fallback.
    """
    path = Path(file_path)
    if is_html_error_payload(path):
        return ValidationResult(False, "failed", "Received HTML payload instead of OSM JSON.")

    try:
        with path.open("r", encoding="utf-8") as fh:
            first_line = fh.readline()
            if first_line.rstrip().endswith('"elements": ['):
                header_obj = json.loads(first_line.rstrip()[:-1] + "[]}")
                remark = header_obj.get("remark")
                if isinstance(remark, str) and any(
                    err_kw in remark.lower()
                    for err_kw in ("runtime error", "timed out", "out of memory", "error:")
                ):
                    return ValidationResult(
                        False,
                        "failed",
                        f"OSM Overpass response reported server remark error: {remark}",
                    )
                snapshot_timestamp: str | None = None
                osm3s = header_obj.get("osm3s")
                if isinstance(osm3s, dict) and isinstance(osm3s.get("timestamp_osm_base"), str):
                    snapshot_timestamp = osm3s["timestamp_osm_base"].strip()
                    datetime.fromisoformat(snapshot_timestamp.replace("Z", "+00:00"))

                def _iter_lines() -> Any:
                    for raw_line in fh:
                        stripped = raw_line.strip()
                        if not stripped or stripped == "]}" or stripped == "] }":
                            break
                        if stripped.endswith(","):
                            stripped = stripped[:-1]
                        yield json.loads(stripped)

                return _validate_osm_overpass_stream_header_and_elements(
                    snapshot_timestamp=snapshot_timestamp,
                    elements_iter=_iter_lines(),
                )

        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return ValidationResult(False, "failed", f"Invalid JSON content: {exc}")
    return validate_osm_overpass_payload(parsed)


def validate_csv_file(file_path: Path) -> ValidationResult:
    """Verify file is readable non-HTML CSV with at least one row."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of CSV.")
    try:
        with Path(file_path).open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle)
            rows = []
            for idx, row in enumerate(reader):
                rows.append(row)
                if idx >= 4:
                    break
    except (UnicodeDecodeError, csv.Error) as exc:
        return ValidationResult(False, "failed", f"Invalid CSV content: {exc}")

    if not rows or all(not any(cell.strip() for cell in row) for row in rows):
        return ValidationResult(False, "failed", "CSV file contains no readable rows.")
    return ValidationResult(True, "validated", "Valid CSV structure.")


def validate_zip_file(file_path: Path) -> ValidationResult:
    """Verify ZIP archive integrity and non-empty contents."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of ZIP archive.")
    path = Path(file_path)
    if not zipfile.is_zipfile(path):
        return ValidationResult(False, "failed", "File is not a valid ZIP archive.")
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            if not names:
                return ValidationResult(False, "failed", "ZIP archive contains no files.")
            bad_member = zf.testzip()
            if bad_member is not None:
                return ValidationResult(
                    False, "failed", f"Corrupt member in ZIP archive: {bad_member}"
                )
    except zipfile.BadZipFile as exc:
        return ValidationResult(False, "failed", f"Corrupt ZIP archive: {exc}")

    return ValidationResult(
        True,
        "validated",
        "ZIP archive integrity verified.",
        {"member_count": len(names)},
    )


def validate_geotiff_file(file_path: Path) -> ValidationResult:
    """Validate GeoTIFF using rasterio when installed; otherwise verify TIFF magic bytes."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of GeoTIFF.")

    with Path(file_path).open("rb") as handle:
        magic = handle.read(4)
    if magic not in _TIFF_MAGICS:
        return ValidationResult(False, "failed", "File does not start with a valid TIFF magic header.")

    if importlib.util.find_spec("rasterio") is None:
        return ValidationResult(
            True,
            "validated",
            "TIFF header verified (full GeoTIFF band/CRS check skipped because rasterio is not installed).",
            {"rasterio_installed": False},
        )

    rasterio = importlib.import_module("rasterio")
    try:
        with rasterio.open(file_path) as dataset:
            if dataset.count < 1 or dataset.width <= 0 or dataset.height <= 0:
                return ValidationResult(False, "failed", "GeoTIFF has empty raster dimensions.")
            return ValidationResult(
                True,
                "validated",
                "GeoTIFF validated with rasterio.",
                {
                    "rasterio_installed": True,
                    "bands": dataset.count,
                    "width": dataset.width,
                    "height": dataset.height,
                    "crs": str(dataset.crs) if dataset.crs else None,
                },
            )
    except Exception as exc:
        return ValidationResult(False, "failed", f"GeoTIFF validation via rasterio failed: {exc}")


def validate_netcdf_file(file_path: Path) -> ValidationResult:
    """Validate NetCDF classic or NetCDF4/HDF5 magic bytes and reject HTML."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of NetCDF.")
    with Path(file_path).open("rb") as handle:
        magic = handle.read(8)
    if not any(magic.startswith(sig) for sig in _NETCDF_MAGICS):
        return ValidationResult(
            False, "failed", "File does not match NetCDF/HDF5 binary signature."
        )
    return ValidationResult(True, "validated", "NetCDF binary signature verified.")


def validate_downloaded_file(
    file_path: Path,
    expected_format: str,
    expected_content_length: int | None = None,
    max_file_size_bytes: int | None = None,
) -> ValidationResult:
    """Run size, HTML-rejection, and format plausibility checks on a downloaded file."""
    size_check = validate_file_size(
        file_path=file_path,
        expected_content_length=expected_content_length,
        max_file_size_bytes=max_file_size_bytes,
    )
    if not size_check.is_valid:
        return size_check

    fmt = expected_format.strip().lower()
    if fmt in {"osm_json", "overpass_json"}:
        fmt_check = validate_osm_overpass_file(file_path)
    elif fmt in {"json", "geojson"}:
        fmt_check = validate_json_file(file_path)
    elif fmt == "csv":
        fmt_check = validate_csv_file(file_path)
    elif fmt == "zip":
        fmt_check = validate_zip_file(file_path)
    elif fmt in {"tif", "tiff", "geotiff"}:
        fmt_check = validate_geotiff_file(file_path)
    elif fmt in {"nc", "netcdf", "hdf", "hdf5"}:
        fmt_check = validate_netcdf_file(file_path)
    else:
        if is_html_error_payload(file_path):
            return ValidationResult(
                False, "failed", f"Received HTML error page instead of {expected_format}."
            )
        fmt_check = ValidationResult(True, "validated", f"Non-HTML binary/text check passed for {fmt}.")

    if not fmt_check.is_valid:
        return fmt_check

    merged_details = {**size_check.details, **fmt_check.details}
    return ValidationResult(True, "validated", fmt_check.reason, merged_details)
