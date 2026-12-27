"""Real-data activation gates and geospatial dependency checks for Phase 4."""

from __future__ import annotations

import importlib.util
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from config.loader import (
    get_analytics_settings,
    get_city_config,
    get_ingestion_settings,
    resolve_project_path,
)
from ingestion.base import extract_verified_bbox
from ingestion.metadata import MetadataStore
from ingestion.validators import compute_sha256

DEFAULT_CHECKSUM_CACHE_TTL_SECONDS = 300.0
_CACHE_LOCK = threading.Lock()
_HASH_LOCKS: dict[str, threading.Lock] = {}
# Keyed by (resolved_path_str, expected_sha256) -> cached validation payload.
_CHECKSUM_CACHE: dict[tuple[str, str], dict[str, Any]] = {}


def invalidate_checksum_cache(file_path: Path | None = None) -> None:
    """Clear cached SHA-256 verification results globally or for a single file."""
    with _CACHE_LOCK:
        if file_path is None:
            _CHECKSUM_CACHE.clear()
            return
        resolved = str(resolve_project_path(file_path).resolve())
        for key in [k for k in _CHECKSUM_CACHE if k[0] == resolved]:
            _CHECKSUM_CACHE.pop(key, None)


def _get_file_lock(resolved_path: str) -> threading.Lock:
    with _CACHE_LOCK:
        lock = _HASH_LOCKS.get(resolved_path)
        if lock is None:
            lock = threading.Lock()
            _HASH_LOCKS[resolved_path] = lock
        return lock


def verify_record_checksum(
    record: Any,
    *,
    force_rehash: bool = False,
    cache_ttl_seconds: float = DEFAULT_CHECKSUM_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    """Verify file integrity against recorded SHA-256 using size/mtime TTL caching.

    Limitation: when `force_rehash=False`, matching `(file_size, mtime_ns)` within
    `cache_ttl_seconds` reuses the prior digest verification instead of reading
    multi-gigabyte raw files on every request. Pass `force_rehash=True` for an
    unconditional full-file SHA-256 recomputation.
    """
    local_path_raw = getattr(record, "local_file_path", None)
    expected_sha = getattr(record, "sha256_checksum", None)
    expected_size = getattr(record, "file_size_bytes", None)
    if not local_path_raw:
        return {
            "verified": False,
            "cache_hit": False,
            "rehashed": False,
            "file_size_bytes": None,
            "expected_sha256": expected_sha,
            "computed_sha256": None,
            "reason": "Metadata record has no local_file_path.",
        }

    target = resolve_project_path(local_path_raw)
    if not target.is_file():
        return {
            "verified": False,
            "cache_hit": False,
            "rehashed": False,
            "file_size_bytes": None,
            "expected_sha256": expected_sha,
            "computed_sha256": None,
            "reason": f"Local file missing: {target}",
        }

    stat = target.stat()
    if expected_size is not None and stat.st_size != int(expected_size):
        return {
            "verified": False,
            "cache_hit": False,
            "rehashed": False,
            "file_size_bytes": stat.st_size,
            "expected_sha256": expected_sha,
            "computed_sha256": None,
            "reason": f"File size mismatch: expected {expected_size} B, found {stat.st_size} B.",
        }

    if not expected_sha:
        return {
            "verified": True,
            "cache_hit": False,
            "rehashed": False,
            "file_size_bytes": stat.st_size,
            "expected_sha256": None,
            "computed_sha256": None,
            "reason": "No recorded sha256_checksum; file existence and size verified.",
        }

    resolved_key = str(target.resolve())
    cache_key = (resolved_key, str(expected_sha))
    now = time.monotonic()

    if not force_rehash:
        with _CACHE_LOCK:
            cached = _CHECKSUM_CACHE.get(cache_key)
            if (
                cached is not None
                and cached["size"] == stat.st_size
                and cached["mtime_ns"] == stat.st_mtime_ns
                and (now - cached["checked_at"]) <= cache_ttl_seconds
            ):
                return {
                    "verified": bool(cached["verified"]),
                    "cache_hit": True,
                    "rehashed": False,
                    "file_size_bytes": stat.st_size,
                    "expected_sha256": expected_sha,
                    "computed_sha256": cached["computed_sha256"],
                    "reason": cached["reason"],
                }

    file_lock = _get_file_lock(resolved_key)
    with file_lock:
        now = time.monotonic()
        if not force_rehash:
            with _CACHE_LOCK:
                cached = _CHECKSUM_CACHE.get(cache_key)
                if (
                    cached is not None
                    and cached["size"] == stat.st_size
                    and cached["mtime_ns"] == stat.st_mtime_ns
                    and (now - cached["checked_at"]) <= cache_ttl_seconds
                ):
                    return {
                        "verified": bool(cached["verified"]),
                        "cache_hit": True,
                        "rehashed": False,
                        "file_size_bytes": stat.st_size,
                        "expected_sha256": expected_sha,
                        "computed_sha256": cached["computed_sha256"],
                        "reason": cached["reason"],
                    }

        computed = compute_sha256(target)
        verified = computed == expected_sha
        reason = None if verified else "SHA-256 digest mismatch against metadata record."
        with _CACHE_LOCK:
            _CHECKSUM_CACHE[cache_key] = {
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
                "checked_at": time.monotonic(),
                "verified": verified,
                "computed_sha256": computed,
                "reason": reason,
            }
        return {
            "verified": verified,
            "cache_hit": False,
            "rehashed": True,
            "file_size_bytes": stat.st_size,
            "expected_sha256": expected_sha,
            "computed_sha256": computed,
            "reason": reason,
        }


def verify_dataset_integrity(
    city_id: str | None = None,
    metadata_store: MetadataStore | None = None,
    force_rehash: bool = True,
) -> dict[str, Any]:
    """Explicitly run integrity checks over recorded datasets for a city."""
    ingestion_cfg = get_ingestion_settings()
    city_cfg = get_city_config(city_id=city_id)
    resolved_city = str(city_cfg.get("id", city_id or "unknown")).lower()
    store = metadata_store or MetadataStore(
        resolve_project_path(ingestion_cfg.get("metadata_dir", "data/raw/metadata"))
    )
    records = store.list_all(city=resolved_city)
    results: list[dict[str, Any]] = []
    all_valid = True
    for rec in records:
        if rec.validation_status != "validated" or rec.download_status not in {"downloaded", "skipped"}:
            results.append(
                {
                    "dataset_name": rec.dataset_name,
                    "dataset_source": rec.dataset_source,
                    "validation_status": rec.validation_status,
                    "verified": False,
                    "cache_hit": False,
                    "rehashed": False,
                    "reason": f"Dataset not in validated state (dl={rec.download_status}, val={rec.validation_status}).",
                }
            )
            all_valid = False
            continue
        check = verify_record_checksum(rec, force_rehash=force_rehash)
        if not check["verified"]:
            all_valid = False
        results.append(
            {
                "dataset_name": rec.dataset_name,
                "dataset_source": rec.dataset_source,
                "validation_status": rec.validation_status,
                **check,
            }
        )
    return {
        "city": resolved_city,
        "force_rehash": force_rehash,
        "total_datasets": len(results),
        "all_verified": all_valid and len(results) > 0,
        "datasets": results,
    }


class GeospatialDependencyError(RuntimeError):
    """Raised when required geospatial Python libraries are unavailable."""


@dataclass
class ActivationGateResult:
    """Result of checking whether real environmental analysis may execute."""

    status: str  # "ready" | "blocked" | "unavailable"
    ready: bool
    city_id: str
    blockers: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    validated_sources: list[str] = field(default_factory=list)
    dependency_status: dict[str, bool] = field(default_factory=dict)


def get_geospatial_dependency_status() -> dict[str, bool]:
    """Inspect availability of Phase 4 geospatial and analytical packages."""
    packages = ("shapely", "pyproj", "geopandas", "rasterio", "scipy", "sedona")
    return {pkg: importlib.util.find_spec(pkg) is not None for pkg in packages}


def are_core_geospatial_libs_available(deps: dict[str, bool] | None = None) -> bool:
    """Return True when shapely, pyproj, geopandas, and rasterio are all installed."""
    status = deps or get_geospatial_dependency_status()
    return all(status.get(pkg, False) for pkg in ("shapely", "pyproj", "geopandas", "rasterio"))


def _is_verified_boundary_source(city_config: dict[str, Any]) -> tuple[bool, str | None]:
    geo = city_config.get("geography", {})
    source = str(geo.get("administrative_boundary_source", "")).strip()
    if not source or "PLACEHOLDER" in source.upper():
        return (
            False,
            "Administrative boundary source is still a placeholder in config/cities.yaml.",
        )
    candidate = resolve_project_path(source)
    if not candidate.exists():
        return (
            False,
            f"Configured administrative boundary file does not exist: {candidate}",
        )
    return True, None


def check_real_data_activation(
    city_id: str | None = None,
    required_sources: Sequence[str] = ("landsat", "modis", "openstreetmap"),
    metadata_store: MetadataStore | None = None,
    city_config: dict[str, Any] | None = None,
    require_geospatial_libs: bool = True,
    verify_checksums: bool = True,
    force_rehash: bool = False,
) -> ActivationGateResult:
    """Verify all preconditions before executing real environmental analysis.

    Returns `status="blocked"` or `"unavailable"` whenever verified city
    boundaries, validated Phase 2 datasets, or required libraries are missing.
    When `verify_checksums=True`, SHA-256 verification uses the size/mtime TTL
    cache unless `force_rehash=True`; dashboard read endpoints can pass
    `verify_checksums=False` to check validated metadata and file sizes cleanly
    without reading multi-gigabyte raw files on every HTTP request.
    """
    analytics_cfg = get_analytics_settings()
    ingestion_cfg = get_ingestion_settings()

    city_cfg = city_config or get_city_config(city_id=city_id)
    resolved_city = str(city_cfg.get("id", city_id or "unknown")).lower()

    deps = get_geospatial_dependency_status()
    blockers: list[str] = []
    recommendations: list[str] = []
    validated_sources: list[str] = []

    if analytics_cfg.get("require_verified_city_boundary", True):
        if extract_verified_bbox(city_cfg) is None:
            blockers.append(
                f"City '{resolved_city}' lacks a verified geographic bounding_box in config/cities.yaml."
            )
            recommendations.append(
                "Supply authoritative min_lon, min_lat, max_lon, max_lat in config/cities.yaml."
            )

        boundary_ok, boundary_err = _is_verified_boundary_source(city_cfg)
        if not boundary_ok and boundary_err:
            blockers.append(boundary_err)
            recommendations.append(
                "Provide a verified municipal/ward boundary file under data/external/ and set administrative_boundary_source."
            )

    if analytics_cfg.get("require_validated_metadata", True):
        store = metadata_store or MetadataStore(
            resolve_project_path(ingestion_cfg.get("metadata_dir", "data/raw/metadata"))
        )
        all_records = store.list_all(city=resolved_city)
        for src in required_sources:
            src_records = [
                r
                for r in all_records
                if r.dataset_source == src
                and r.validation_status == "validated"
                and r.download_status in {"downloaded", "skipped"}
                and r.local_file_path
                and resolve_project_path(r.local_file_path).is_file()
            ]
            if not src_records:
                blockers.append(
                    f"No validated Phase 2 dataset found for source '{src}' and city '{resolved_city}'."
                )
                recommendations.append(
                    f"Run Phase 2 ingestion and validation for '{src}' before activating Phase 4 analysis."
                )
                continue

            checksum_ok = False
            for rec in src_records:
                if verify_checksums:
                    check = verify_record_checksum(rec, force_rehash=force_rehash)
                    if check["verified"]:
                        checksum_ok = True
                        break
                elif rec.local_file_path:
                    target = resolve_project_path(rec.local_file_path)
                    if target.is_file():
                        st = target.stat()
                        size_matches = (
                            rec.file_size_bytes is None or st.st_size == int(rec.file_size_bytes)
                        )
                        # Respect any previously recorded checksum failure in cache cleanly.
                        cached_failed = False
                        if rec.sha256_checksum:
                            with _CACHE_LOCK:
                                cached = _CHECKSUM_CACHE.get(
                                    (str(target.resolve()), str(rec.sha256_checksum))
                                )
                                if (
                                    cached is not None
                                    and cached["size"] == st.st_size
                                    and cached["mtime_ns"] == st.st_mtime_ns
                                    and not cached["verified"]
                                ):
                                    cached_failed = True
                        if size_matches and not cached_failed:
                            checksum_ok = True
                            break

            if checksum_ok:
                validated_sources.append(src)
            else:
                blockers.append(
                    f"Validated dataset for '{src}' failed integrity verification."
                )

    libs_ok = are_core_geospatial_libs_available(deps)
    if require_geospatial_libs and not libs_ok:
        missing = [
            pkg
            for pkg in ("shapely", "pyproj", "geopandas", "rasterio")
            if not deps.get(pkg, False)
        ]
        blockers.append(
            f"Required geospatial libraries unavailable in current Python environment: {', '.join(missing)}."
        )
        recommendations.append(
            "Execute Phase 4 geospatial workloads in the Ubuntu WSL2 Python 3.12 environment (/home/mahi/.venvs/spark-py312)."
        )

    if blockers:
        status = "unavailable" if (require_geospatial_libs and not libs_ok and len(blockers) == 1) else "blocked"
        return ActivationGateResult(
            status=status,
            ready=False,
            city_id=resolved_city,
            blockers=blockers,
            recommendations=recommendations,
            validated_sources=validated_sources,
            dependency_status=deps,
        )

    return ActivationGateResult(
        status="ready",
        ready=True,
        city_id=resolved_city,
        blockers=[],
        recommendations=[],
        validated_sources=validated_sources,
        dependency_status=deps,
    )
