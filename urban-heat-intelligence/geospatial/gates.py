"""Real-data activation gates and geospatial dependency checks for Phase 4."""

from __future__ import annotations

import importlib.util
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
) -> ActivationGateResult:
    """Verify all preconditions before executing real environmental analysis.

    Returns `status="blocked"` or `"unavailable"` whenever verified city
    boundaries, validated Phase 2 datasets, or required libraries are missing.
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
                if rec.sha256_checksum and rec.local_file_path:
                    if compute_sha256(resolve_project_path(rec.local_file_path)) == rec.sha256_checksum:
                        checksum_ok = True
                        break
                elif rec.local_file_path:
                    checksum_ok = True
                    break

            if checksum_ok:
                validated_sources.append(src)
            else:
                blockers.append(
                    f"Validated dataset for '{src}' failed SHA-256 integrity re-verification."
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
