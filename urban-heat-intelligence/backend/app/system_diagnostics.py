"""Bounded runtime, dependency, HDFS, Spark, and data availability diagnostics."""

from __future__ import annotations

import importlib
import os
import platform
import sys
import threading
import time
from typing import Any

from backend.app.geo_boundary import get_boundary_summary
from config.loader import get_hdfs_settings, get_spark_settings, resolve_project_path
from geospatial.gates import are_core_geospatial_libs_available, get_geospatial_dependency_status
from ingestion.manager import IngestionManager
from ingestion.reporting import build_ingestion_report
from processing.hdfs_client import HDFSClient
from processing.spark_session import is_pyspark_available

_INFRA_LOCK = threading.Lock()
_INFRA_CACHE: dict[str, Any] = {}
DEFAULT_INFRA_CACHE_TTL_SECONDS = 15.0


def _is_wsl_environment() -> bool:
    if os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop"):
        return True
    rel = platform.release().lower()
    return "microsoft" in rel or "wsl" in rel


def _probe_hdfs_and_spark(*, force_refresh: bool = False) -> tuple[dict[str, Any], dict[str, Any]]:
    now = time.monotonic()
    with _INFRA_LOCK:
        cached = _INFRA_CACHE.get("infra")
        if (
            not force_refresh
            and cached is not None
            and (now - cached["checked_at"]) <= DEFAULT_INFRA_CACHE_TTL_SECONDS
        ):
            return cached["hdfs"], cached["spark"]

    hdfs_cfg = dict(get_hdfs_settings())
    # Keep UI diagnostics non-blocking with a bounded command timeout.
    hdfs_cfg["command_timeout_seconds"] = min(int(hdfs_cfg.get("command_timeout_seconds", 30)), 5)
    hdfs_client = HDFSClient(hdfs_config=hdfs_cfg)
    tcp_reachable = hdfs_client.is_namenode_reachable(timeout_seconds=1.0)
    if not hdfs_client.config.get("enabled", True):
        hdfs_status = {
            "status": "unavailable",
            "namenode_reachable": False,
            "hdfs_cli_found": bool(hdfs_client.resolve_hdfs_executable()),
            "default_fs": hdfs_client.default_fs,
            "message": "HDFS is disabled in configuration.",
        }
    elif not tcp_reachable:
        hdfs_status = {
            "status": "unavailable",
            "namenode_reachable": False,
            "hdfs_cli_found": bool(hdfs_client.resolve_hdfs_executable()),
            "default_fs": hdfs_client.default_fs,
            "message": (
                f"NameNode TCP {hdfs_client.namenode_host}:{hdfs_client.namenode_port} is not reachable "
                "(HDFS daemon stopped or running inside WSL2 while API is on Windows)."
            ),
        }
    else:
        conn = hdfs_client.check_connection()
        hdfs_status = {
            "status": conn.status,
            "namenode_reachable": True,
            "hdfs_cli_found": bool(conn.details.get("hdfs_cli_found", True)),
            "default_fs": hdfs_client.default_fs,
            "message": conn.message,
        }

    pyspark_ok = is_pyspark_available()
    pyspark_version: str | None = None
    if pyspark_ok:
        try:
            pyspark_mod = importlib.import_module("pyspark")
            pyspark_version = getattr(pyspark_mod, "__version__", None)
        except Exception:
            pyspark_version = None

    spark_cfg = get_spark_settings()
    spark_home = os.getenv("SPARK_HOME", "").strip() or None
    spark_status = {
        "status": "available" if pyspark_ok else "unavailable",
        "pyspark_available": pyspark_ok,
        "pyspark_version": pyspark_version,
        "spark_home": spark_home,
        "master": spark_cfg.get("master", "local[*]"),
        "expected_wsl_venv": spark_cfg.get("wsl_venv_python", "/home/mahi/.venvs/spark-py312/bin/python"),
        "message": (
            f"PySpark {pyspark_version or ''} available in active runtime."
            if pyspark_ok
            else "PySpark is unavailable in active Python runtime; run inside WSL2 spark-py312."
        ),
    }

    with _INFRA_LOCK:
        _INFRA_CACHE["infra"] = {
            "checked_at": time.monotonic(),
            "hdfs": hdfs_status,
            "spark": spark_status,
        }

    return hdfs_status, spark_status


def build_layer_availability(
    *,
    boundary_summary: dict[str, Any],
    sources_info: list[dict[str, Any]],
    validated_sources: set[str],
    phase5_persisted: dict[str, Any],
    phase6_persisted: dict[str, Any],
    core_geo_ready: bool,
) -> list[dict[str, Any]]:
    """Build standardized layer availability items explaining exact blockers."""
    source_map = {s["source_name"]: s for s in sources_info}

    def _source_blocker(src_name: str, fallback: str) -> tuple[str, str]:
        info = source_map.get(src_name, {})
        if not info.get("credentials_configured", True) and info.get("requires_auth", False):
            return "credentials", "; ".join(info.get("blockers", [])) or fallback
        return "data", "; ".join(info.get("blockers", [])) or fallback

    layers: list[dict[str, Any]] = []

    layers.append(
        {
            "layer_id": "ward_boundaries",
            "label": "Greater Bengaluru Ward Boundaries (2025 Proposed)",
            "resolution": "Vector Polygons (369 wards)",
            "domain": "Administrative Boundary",
            "status": "available" if boundary_summary.get("available") else "unavailable",
            "blocker_category": "none" if boundary_summary.get("available") else "configuration",
            "reason": (
                f"{boundary_summary.get('feature_count', 0)} validated ward geometries in EPSG:4326 (authority/licence verification pending)."
                if boundary_summary.get("available")
                else boundary_summary.get("error", "Boundary GeoJSON unavailable.")
            ),
            "required_action": (
                "None (boundary active)."
                if boundary_summary.get("available")
                else "Configure valid administrative_boundary_source in config/cities.yaml."
            ),
        }
    )

    # Landsat LST
    if "landsat" in validated_sources and phase5_persisted.get("inequality_available"):
        ls_status, ls_cat, ls_reason, ls_action = (
            "available",
            "none",
            "Calibrated Landsat 30m zonal LST active.",
            "None.",
        )
    elif "landsat" in validated_sources:
        ls_status, ls_cat, ls_reason, ls_action = (
            "blocked",
            "processing",
            "Landsat metadata present, but thermal GeoTIFF processing (Phase 4) has not produced zonal outputs yet.",
            "Verify Landsat C2 L2 raster assets and run Phase 4 geospatial pipeline in WSL2.",
        )
    else:
        ls_cat, ls_reason = _source_blocker(
            "landsat", "Landsat thermal GeoTIFF raster has not been acquired."
        )
        ls_status = "unavailable"
        ls_action = "Configure USGS EROS credentials in .env, acquire Landsat C2 L2 raster assets, and run Phase 4."
    layers.append(
        {
            "layer_id": "landsat_lst",
            "label": "Landsat LST",
            "resolution": "30m (100m thermal)",
            "domain": "Satellite LST",
            "status": ls_status,
            "blocker_category": ls_cat,
            "reason": ls_reason,
            "required_action": ls_action,
        }
    )

    # MODIS LST
    if "modis" in validated_sources and phase5_persisted.get("inequality_available"):
        md_status, md_cat, md_reason, md_action = (
            "available",
            "none",
            "MODIS MOD11A2 1000m 8-day LST composite active.",
            "None.",
        )
    elif "modis" in validated_sources:
        md_status, md_cat, md_reason, md_action = (
            "blocked",
            "processing",
            "MODIS catalog metadata present, but 1km MOD11A2 raster zonal processing is not completed.",
            "Acquire MODIS MOD11A2 tiles and run Phase 4 geospatial pipeline.",
        )
    else:
        md_cat, md_reason = _source_blocker(
            "modis", "Validated MODIS MOD11A2 raster is not available."
        )
        md_status = "unavailable"
        md_action = "Configure NASA_EARTHDATA_TOKEN in .env, acquire MOD11A2 tiles, and run Phase 4."
    layers.append(
        {
            "layer_id": "modis_lst",
            "label": "MODIS LST",
            "resolution": "1000m (8-day)",
            "domain": "Satellite LST (Separate)",
            "status": md_status,
            "blocker_category": md_cat,
            "reason": md_reason,
            "required_action": md_action,
        }
    )

    # NDVI Vegetation
    if phase5_persisted.get("inequality_available") and "landsat" in validated_sources:
        nd_status, nd_cat, nd_reason, nd_action = (
            "available",
            "none",
            "Surface-reflectance NDVI active.",
            "None.",
        )
    else:
        nd_cat, nd_reason = (
            ("data" if "landsat" not in validated_sources else "processing"),
            "Validated Red/NIR surface reflectance rasters or processed Phase 4 NDVI outputs unavailable.",
        )
        nd_status = "unavailable"
        nd_action = "Acquire Landsat C2 L2 surface reflectance bands (SR_B4, SR_B5) and run Phase 4."
    layers.append(
        {
            "layer_id": "ndvi",
            "label": "NDVI Vegetation",
            "resolution": "30m SR bands",
            "domain": "Surface Reflectance",
            "status": nd_status,
            "blocker_category": nd_cat,
            "reason": nd_reason,
            "required_action": nd_action,
        }
    )

    # OSM Urban Form layers (Built-up, Green Spaces, Water Bodies)
    osm_raw_ready = "openstreetmap" in validated_sources
    for lid, label in (
        ("built_up", "Built-up Areas"),
        ("green_spaces", "Green Spaces"),
        ("water_bodies", "Water Bodies"),
    ):
        if phase5_persisted.get("inequality_available") and osm_raw_ready:
            st, cat, rsn, act = "available", "none", f"OSM {label} zonal ratio active.", "None."
        elif osm_raw_ready:
            st, cat, rsn, act = (
                "partial",
                "processing",
                f"Raw OpenStreetMap extract validated (1,026,630 elements), but ward-level {label.lower()} aggregation has not been persisted yet.",
                "Run Phase 4 land-use zonal aggregation in WSL2 spark-py312.",
            )
        else:
            st, cat, rsn, act = (
                "unavailable",
                "data",
                "Validated OpenStreetMap urban extract unavailable.",
                "Run python -m ingestion --source openstreetmap.",
            )
        layers.append(
            {
                "layer_id": lid,
                "label": label,
                "resolution": "OSM Vector",
                "domain": "Urban Form",
                "status": st,
                "blocker_category": cat,
                "reason": rsn,
                "required_action": act,
            }
        )

    # Population Exposure
    wp_ready = "worldpop" in validated_sources
    if phase5_persisted.get("exposure_available"):
        pe_st, pe_cat, pe_rsn, pe_act = "available", "none", "Phase 5 population exposure active.", "None."
    elif wp_ready:
        pe_st, pe_cat, pe_rsn, pe_act = (
            "blocked",
            "processing" if core_geo_ready else "dependency",
            "WorldPop 2020 raster is validated & clipped, but Population Exposure also requires validated satellite LST and Phase 4/5 outputs.",
            "Acquire Landsat/MODIS LST and run Phases 4–5 in WSL2.",
        )
    else:
        pe_st, pe_cat, pe_rsn, pe_act = (
            "unavailable",
            "data",
            "Validated WorldPop population raster unavailable.",
            "Run python -m ingestion --source worldpop.",
        )
    layers.append(
        {
            "layer_id": "pop_exposure",
            "label": "Population Exposure",
            "resolution": "100m WorldPop",
            "domain": "Demographic",
            "status": pe_st,
            "blocker_category": pe_cat,
            "reason": pe_rsn,
            "required_action": pe_act,
        }
    )

    # HII
    layers.append(
        {
            "layer_id": "hii",
            "label": "Heat Inequality Index",
            "resolution": "Phase 5 Grid",
            "domain": "Composite HII v1.0",
            "status": "available" if phase5_persisted.get("inequality_available") else "blocked",
            "blocker_category": "none" if phase5_persisted.get("inequality_available") else "processing",
            "reason": (
                "HII v1.0 persisted report active."
                if phase5_persisted.get("inequality_available")
                else "Required thermal (Landsat LST), NDVI, WorldPop, and OSM inputs are incomplete."
            ),
            "required_action": (
                "None."
                if phase5_persisted.get("inequality_available")
                else "Complete Landsat/MODIS acquisition and run Phase 4 & Phase 5."
            ),
        }
    )

    # CPS
    layers.append(
        {
            "layer_id": "cps",
            "label": "Cooling Priority",
            "resolution": "Phase 6 Grid",
            "domain": "Composite CPS v1.0",
            "status": "available" if phase6_persisted.get("priority_available") else "blocked",
            "blocker_category": "none" if phase6_persisted.get("priority_available") else "processing",
            "reason": (
                "CPS v1.0 rankings persisted."
                if phase6_persisted.get("priority_available")
                else "Required Phase 5 HII & exposure indicators are incomplete."
            ),
            "required_action": (
                "None."
                if phase6_persisted.get("priority_available")
                else "Complete Phase 5 before running Phase 6."
            ),
        }
    )

    return layers


def collect_system_status(
    *,
    city_id: str | None = None,
    settings: dict[str, Any],
    environment: str,
    phase5_persisted: dict[str, Any],
    phase6_persisted: dict[str, Any],
    force_refresh: bool = False,
    mongodb_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble full runtime, dependency, HDFS, Spark, boundary, and layer readiness."""
    deps = get_geospatial_dependency_status()
    core_geo_ready = are_core_geospatial_libs_available(deps)
    is_wsl = _is_wsl_environment()
    hdfs_status, spark_status = _probe_hdfs_and_spark(force_refresh=force_refresh)

    manager = IngestionManager(settings=settings)
    sources_info = manager.list_available_sources(city_id=city_id)
    records = manager.metadata_store.list_all(city=city_id)
    inv_report = build_ingestion_report(records=records, city_filter=city_id)
    validated_sources = {
        r.dataset_source
        for r in records
        if r.validation_status == "validated"
        and r.download_status in {"downloaded", "skipped"}
        and r.local_file_path
        and resolve_project_path(r.local_file_path).is_file()
    }

    boundary_summary = get_boundary_summary(city_id=city_id)
    layers = build_layer_availability(
        boundary_summary=boundary_summary,
        sources_info=sources_info,
        validated_sources=validated_sources,
        phase5_persisted=phase5_persisted,
        phase6_persisted=phase6_persisted,
        core_geo_ready=core_geo_ready,
    )

    return {
        "city": boundary_summary.get("city", (city_id or "bengaluru").lower()),
        "backend": {
            "status": "ok",
            "environment": environment,
            "python_executable": sys.executable,
            "python_version": platform.python_version(),
            "platform_system": platform.system(),
            "platform_release": platform.release(),
            "is_wsl": is_wsl,
            "expected_wsl_venv": spark_status["expected_wsl_venv"],
            "runtime_matches_intended_wsl": is_wsl and "spark-py312" in sys.executable,
        },
        "geospatial": {
            "core_libs_ready": core_geo_ready,
            "dependencies": deps,
        },
        "infrastructure": {
            "hdfs": hdfs_status,
            "spark": spark_status,
            "mongodb": mongodb_status
            or {
                "configured": False,
                "status": "not_configured",
                "database_name": settings.get("mongodb", {}).get(
                    "database_name", "urban_heat_intelligence"
                ),
                "error_category": "not_configured",
                "indexes_ready": False,
                "message": "MongoDB status not initialized.",
            },
        },
        "boundary": boundary_summary,
        "dataset_registry": {
            "total_records": inv_report["total_records"],
            "download_status_counts": inv_report["download_status_counts"],
            "validation_status_counts": inv_report["validation_status_counts"],
            "validated_sources": sorted(validated_sources),
            "sources": sources_info,
        },
        "layer_availability": layers,
    }
