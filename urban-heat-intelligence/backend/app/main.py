"""Minimal Phase 1 FastAPI application for Urban Heat Intelligence."""

from __future__ import annotations

import platform
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from analytics.phase5_pipeline import load_persisted_phase5_results
from analytics.phase6_pipeline import load_persisted_cooling_priority_results
from backend.app.auth.routes import admin_router, analyst_router, auth_router
from backend.app.auth.security import AuthTokenService
from backend.app.db.mongo import MongoManager
from backend.app.geo_boundary import (
    BoundaryLoadError,
    load_city_boundary,
)
from backend.app.system_diagnostics import _is_wsl_environment, collect_system_status
from config.loader import (
    DEFAULT_CITIES_PATH,
    DEFAULT_SETTINGS_PATH,
    ConfigurationError,
    get_cities,
    get_city_config,
    get_settings,
    resolve_project_path,
)
from config.logging_config import setup_logging
from geospatial.gates import check_real_data_activation, verify_dataset_integrity
from ingestion.manager import IngestionManager
from ingestion.reporting import build_ingestion_report


def _load_runtime_config() -> tuple[dict[str, Any], str]:
    """Load configuration safely and return (settings, status_label)."""
    try:
        settings = get_settings()
        get_cities()
        return settings, "loaded"
    except ConfigurationError as exc:
        fallback_settings: dict[str, Any] = {
            "project": {
                "name": "Urban Heat Intelligence & Environmental Inequality Analytics",
                "short_name": "urban-heat-intelligence",
                "version": "0.1.0",
                "phase": "Phase 1 - Project Foundation & Development Environment Setup",
            },
            "application": {
                "environment": "development",
                "default_city": "bengaluru",
                "default_country": "India",
            },
            "backend": {
                "cors_origins": ["http://localhost:5173", "http://127.0.0.1:5173"],
            },
        }
        return fallback_settings, f"error: {exc}"


def create_app(
    custom_settings: dict[str, Any] | None = None,
    mongo_manager: MongoManager | None = None,
    token_service: AuthTokenService | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    if custom_settings is not None:
        settings = custom_settings
        config_status = "loaded"
    else:
        settings, config_status = _load_runtime_config()

    logger = setup_logging("urban_heat_intelligence.backend")
    project_cfg = settings.get("project", {})
    app_cfg = settings.get("application", {})
    backend_cfg = settings.get("backend", {})

    environment = str(app_cfg.get("environment", "development"))
    cors_origins = list(backend_cfg.get("cors_origins", []))
    if environment.lower() == "production" and "*" in cors_origins:
        raise ConfigurationError(
            "Wildcard CORS origin '*' is forbidden in production."
        )

    db_manager = mongo_manager or MongoManager(mongodb_settings=settings.get("mongodb", {}))
    jwt_service = token_service or AuthTokenService(
        auth_settings=settings.get("auth", {}),
        environment=environment,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        logger.info(
            "Starting FastAPI backend | project=%s | env=%s | default_city=%s | config=%s",
            project_cfg.get("short_name", "urban-heat-intelligence"),
            environment,
            app_cfg.get("default_city", "bengaluru"),
            config_status,
        )
        if config_status != "loaded":
            logger.error("Configuration load issue detected: %s", config_status)
        if db_manager.is_configured and not db_manager.is_connected:
            await db_manager.connect()
        yield
        if mongo_manager is None:
            await db_manager.close()
        logger.info("Shutting down FastAPI backend.")

    application = FastAPI(
        title=str(
            project_cfg.get(
                "name", "Urban Heat Intelligence & Environmental Inequality Analytics"
            )
        ),
        version=str(project_cfg.get("version", "0.1.0")),
        description=(
            "Phase 1 foundational API for Urban Heat Intelligence & Environmental "
            "Inequality Analytics."
        ),
        lifespan=lifespan,
    )
    application.state.mongo_manager = db_manager
    application.state.token_service = jwt_service

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Authorization", "Content-Type", "X-CSRF-Token"],
    )
    application.add_middleware(GZipMiddleware, minimum_size=1024)

    application.include_router(auth_router)
    application.include_router(admin_router)
    application.include_router(analyst_router)

    @application.get("/", tags=["General"])
    def read_root() -> dict[str, Any]:
        """Return project identity and Phase 1 welcome payload."""
        return {
            "project_name": project_cfg.get(
                "name", "Urban Heat Intelligence & Environmental Inequality Analytics"
            ),
            "short_name": project_cfg.get("short_name", "urban-heat-intelligence"),
            "version": project_cfg.get("version", "0.1.0"),
            "phase": project_cfg.get("phase", "Phase 1"),
            "default_city": app_cfg.get("default_city", "bengaluru"),
            "message": (
                "Welcome to the Urban Heat Intelligence API. "
                "Phase 1 foundation is active."
            ),
        }

    @application.get("/api/health", tags=["Health"])
    def health_check() -> dict[str, Any]:
        """Return service health, Python runtime, and configuration status."""
        status = "ok" if config_status == "loaded" else "degraded"
        return {
            "status": status,
            "project": project_cfg.get(
                "name", "Urban Heat Intelligence & Environmental Inequality Analytics"
            ),
            "environment": environment,
            "python_version": platform.python_version(),
            "python_executable": sys.executable,
            "is_wsl": _is_wsl_environment(),
            "configuration_status": config_status,
            "default_city": app_cfg.get("default_city", "bengaluru"),
            "config_files_present": {
                "settings": DEFAULT_SETTINGS_PATH.exists(),
                "cities": DEFAULT_CITIES_PATH.exists(),
            },
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }

    @application.get("/api/geo/boundary", tags=["Geospatial"])
    def get_city_boundary(
        city: str | None = Query(default=None, description="City ID (defaults to configured city).")
    ) -> dict[str, Any]:
        """Return the validated city boundary GeoJSON (EPSG:4326) with provenance & caveats."""
        target_city = (city or str(app_cfg.get("default_city", "bengaluru"))).strip().lower()
        try:
            return load_city_boundary(city_id=target_city)
        except BoundaryLoadError as exc:
            logger.warning("Boundary request blocked for '%s': %s", target_city, exc)
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @application.get("/api/system/status", tags=["System"])
    async def get_system_status(
        city: str | None = Query(default=None, description="Optional city ID."),
        refresh: bool = Query(default=False, description="Force refresh of HDFS/Spark/MongoDB checks."),
    ) -> dict[str, Any]:
        """Return runtime interpreter, geospatial deps, HDFS, Spark, MongoDB, boundary, and layer readiness."""
        target_city = (city or str(app_cfg.get("default_city", "bengaluru"))).strip().lower()
        try:
            get_city_config(city_id=target_city)
        except ConfigurationError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if refresh and db_manager.is_configured:
            await db_manager.ping()
        processed_rel = settings.get("paths", {}).get("processed_dir", "data/processed")
        persisted_p5 = load_persisted_phase5_results(
            city_id=target_city,
            processed_dir=resolve_project_path(processed_rel),
        )
        persisted_p6 = load_persisted_cooling_priority_results(
            city_id=target_city,
            processed_dir=resolve_project_path(processed_rel),
        )
        return collect_system_status(
            city_id=target_city,
            settings=settings,
            environment=environment,
            phase5_persisted=persisted_p5,
            phase6_persisted=persisted_p6,
            force_refresh=refresh,
            mongodb_status=db_manager.status_summary(),
        )

    @application.get("/api/ingestion/sources", tags=["Ingestion"])
    def list_ingestion_sources(
        city: str | None = Query(default=None, description="Optional city ID filter.")
    ) -> dict[str, Any]:
        """Return read-only source adapter definitions and prerequisite readiness."""
        manager = IngestionManager(settings=settings, logger=logger)
        target_city = city or app_cfg.get("default_city", "bengaluru")
        try:
            sources = manager.list_available_sources(city_id=target_city)
        except ConfigurationError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "city": target_city,
            "sources": sources,
        }

    @application.get("/api/ingestion/datasets", tags=["Ingestion"])
    def list_ingested_datasets(
        source: str | None = Query(default=None, description="Optional source name filter."),
        city: str | None = Query(default=None, description="Optional city ID filter."),
    ) -> dict[str, Any]:
        """Return read-only recorded dataset metadata entries."""
        manager = IngestionManager(settings=settings, logger=logger)
        records = manager.metadata_store.list_all(source=source, city=city)
        return {
            "count": len(records),
            "filters": {"source": source, "city": city},
            "datasets": [rec.model_dump() for rec in records],
        }

    @application.get("/api/ingestion/report", tags=["Ingestion"])
    def get_ingestion_report(
        city: str | None = Query(default=None, description="Optional city ID filter.")
    ) -> dict[str, Any]:
        """Return read-only aggregated dataset ingestion inventory report."""
        manager = IngestionManager(settings=settings, logger=logger)
        records = manager.metadata_store.list_all(city=city)
        return build_ingestion_report(records=records, city_filter=city)

    @application.get("/api/ingestion/verify", tags=["Ingestion"])
    def verify_ingested_datasets(
        city: str | None = Query(default=None, description="Optional city ID."),
        force_rehash: bool = Query(
            default=True,
            description="Force full SHA-256 recomputation rather than reusing size/mtime cache.",
        ),
    ) -> dict[str, Any]:
        """Explicitly run dataset file integrity & SHA-256 verification."""
        target_city = (city or str(app_cfg.get("default_city", "bengaluru"))).strip().lower()
        try:
            get_city_config(city_id=target_city)
        except ConfigurationError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        manager = IngestionManager(settings=settings, logger=logger)
        return verify_dataset_integrity(
            city_id=target_city,
            metadata_store=manager.metadata_store,
            force_rehash=force_rehash,
        )

    def _resolve_analytics_context(city: str | None) -> tuple[str, Any, dict[str, Any]]:
        target_city = (city or str(app_cfg.get("default_city", "bengaluru"))).strip().lower()
        try:
            city_cfg = get_city_config(city_id=target_city)
        except ConfigurationError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        manager = IngestionManager(settings=settings, logger=logger)
        # Dashboard read endpoints inspect metadata & file stat cleanly instead of
        # re-hashing ~2.1 GB raw files on every HTTP request.
        gate = check_real_data_activation(
            city_id=target_city,
            required_sources=("landsat", "modis", "worldpop", "openstreetmap"),
            metadata_store=manager.metadata_store,
            city_config=city_cfg,
            require_geospatial_libs=True,
            verify_checksums=False,
        )
        processed_rel = settings.get("paths", {}).get("processed_dir", "data/processed")
        persisted = load_persisted_phase5_results(
            city_id=target_city,
            processed_dir=resolve_project_path(processed_rel),
        )
        return target_city, gate, persisted

    @application.get("/api/analytics/status", tags=["Analytics"])
    def get_analytics_status(
        city: str | None = Query(default=None, description="Optional city ID.")
    ) -> dict[str, Any]:
        """Return real-data activation gate status and Phase 5 output availability."""
        target_city, gate, persisted = _resolve_analytics_context(city)
        return {
            "city": target_city,
            "status": gate.status,
            "ready": gate.ready,
            "blockers": gate.blockers,
            "recommendations": gate.recommendations,
            "validated_sources": gate.validated_sources,
            "dependency_status": gate.dependency_status,
            "exposure_available": persisted["exposure_available"],
            "inequality_available": persisted["inequality_available"],
        }

    @application.get("/api/analytics/exposure", tags=["Analytics"])
    def get_population_exposure(
        city: str | None = Query(default=None, description="Optional city ID.")
    ) -> dict[str, Any]:
        """Return persisted real population exposure results or explicit blocked/unavailable status."""
        target_city, gate, persisted = _resolve_analytics_context(city)
        if not gate.ready:
            return {
                "city": target_city,
                "status": gate.status,
                "results_available": False,
                "blockers": gate.blockers,
                "recommendations": gate.recommendations,
                "report": None,
            }
        if not persisted["exposure_available"]:
            return {
                "city": target_city,
                "status": "unavailable",
                "results_available": False,
                "blockers": [
                    f"Population exposure report has not been generated yet for '{target_city}'."
                ],
                "recommendations": [
                    "Run Phase 5 analytics pipeline on validated Phase 4 outputs."
                ],
                "report": None,
            }
        return {
            "city": target_city,
            "status": persisted["exposure_report"].get("status", "completed"),
            "results_available": True,
            "report": persisted["exposure_report"],
        }

    @application.get("/api/analytics/inequality", tags=["Analytics"])
    def get_heat_inequality_index(
        city: str | None = Query(default=None, description="Optional city ID.")
    ) -> dict[str, Any]:
        """Return persisted real Heat Inequality Index results or explicit blocked/unavailable status."""
        target_city, gate, persisted = _resolve_analytics_context(city)
        if not gate.ready:
            return {
                "city": target_city,
                "status": gate.status,
                "results_available": False,
                "blockers": gate.blockers,
                "recommendations": gate.recommendations,
                "report": None,
            }
        if not persisted["inequality_available"]:
            return {
                "city": target_city,
                "status": "unavailable",
                "results_available": False,
                "blockers": [
                    f"Heat Inequality Index report has not been generated yet for '{target_city}'."
                ],
                "recommendations": [
                    "Run Phase 5 analytics pipeline on validated Phase 4 outputs."
                ],
                "report": None,
            }
        return {
            "city": target_city,
            "status": persisted["inequality_report"].get("status", "completed"),
            "results_available": True,
            "report": persisted["inequality_report"],
        }

    def _resolve_cooling_context(
        city: str | None,
    ) -> tuple[str, Any, dict[str, Any], dict[str, Any], list[str], list[str]]:
        target_city, gate, phase5_persisted = _resolve_analytics_context(city)
        processed_rel = settings.get("paths", {}).get("processed_dir", "data/processed")
        cooling_persisted = load_persisted_cooling_priority_results(
            city_id=target_city,
            processed_dir=resolve_project_path(processed_rel),
        )
        blockers = list(gate.blockers)
        recommendations = list(gate.recommendations)
        if not phase5_persisted["exposure_available"] or not phase5_persisted["inequality_available"]:
            blockers.append(
                f"Real Phase 5 analytical outputs are unavailable for '{target_city}'."
            )
            recommendations.append(
                "Run Phase 5 exposure & Heat Inequality Index analytics before Phase 6."
            )
        return target_city, gate, phase5_persisted, cooling_persisted, blockers, recommendations

    def _cooling_unavailable_response(
        target_city: str,
        status: str,
        blockers: list[str],
        recommendations: list[str],
    ) -> dict[str, Any]:
        return {
            "city": target_city,
            "status": status,
            "results_available": False,
            "results": [],
            "report": None,
            "blockers": blockers,
            "recommendations": recommendations,
        }

    @application.get("/api/cooling/status", tags=["Cooling Priority"])
    def get_cooling_status(
        city: str | None = Query(default=None, description="Optional city ID.")
    ) -> dict[str, Any]:
        """Return Phase 6 real-data activation gate and persisted output status."""
        target_city, gate, phase5_persisted, cooling_persisted, blockers, recs = (
            _resolve_cooling_context(city)
        )
        ready = (
            gate.ready
            and phase5_persisted["exposure_available"]
            and phase5_persisted["inequality_available"]
        )
        status = "ready" if ready else (gate.status if not gate.ready else "blocked")
        return {
            "city": target_city,
            "status": status,
            "ready": ready,
            "blockers": blockers,
            "recommendations": recs,
            "validated_sources": gate.validated_sources,
            "dependency_status": gate.dependency_status,
            "priority_available": cooling_persisted["priority_available"],
            "recommendations_available": cooling_persisted["recommendations_available"],
        }

    @application.get("/api/cooling/priority", tags=["Cooling Priority"])
    def get_cooling_priority(
        city: str | None = Query(default=None, description="Optional city ID."),
        category: str | None = Query(default=None, description="Optional priority category filter."),
        zone_id: str | None = Query(default=None, description="Optional zone identifier substring filter."),
        limit: int = Query(default=100, ge=1, le=1000, description="Maximum zones returned."),
        offset: int = Query(default=0, ge=0, description="Pagination offset."),
    ) -> dict[str, Any]:
        """Return ranked Cooling Priority zones or explicit blocked/unavailable status."""
        target_city, gate, _, cooling_persisted, blockers, recs = _resolve_cooling_context(city)
        if not gate.ready:
            return _cooling_unavailable_response(target_city, gate.status, blockers, recs)
        if not cooling_persisted["priority_available"]:
            return _cooling_unavailable_response(
                target_city,
                "unavailable" if not blockers else "blocked",
                blockers or [f"Cooling Priority report not yet generated for '{target_city}'."],
                recs or ["Run Phase 6 cooling priority pipeline on validated Phase 5 outputs."],
            )

        report = cooling_persisted["priority_report"]
        zones = list(report.get("ranked_zones", []))
        if category:
            zones = [
                z
                for z in zones
                if str(z.get("priority_category", "")).lower() == category.strip().lower()
            ]
        if zone_id and zone_id.strip():
            needle = zone_id.strip().lower()
            zones = [
                z for z in zones if needle in str(z.get("zone_id", "")).lower()
            ]
        sliced = zones[offset : offset + limit]
        return {
            "city": target_city,
            "status": report.get("status", "completed"),
            "results_available": True,
            "total_matching": len(zones),
            "limit": limit,
            "offset": offset,
            "results": sliced,
            "completeness": report.get("completeness"),
            "methodology": report.get("methodology"),
        }

    @application.get("/api/cooling/priority/summary", tags=["Cooling Priority"])
    def get_cooling_priority_summary(
        city: str | None = Query(default=None, description="Optional city ID.")
    ) -> dict[str, Any]:
        """Return Cooling Priority summary, completeness, and sensitivity metadata."""
        target_city, gate, _, cooling_persisted, blockers, recs = _resolve_cooling_context(city)
        if not gate.ready:
            return _cooling_unavailable_response(target_city, gate.status, blockers, recs)
        if not cooling_persisted["priority_available"]:
            return _cooling_unavailable_response(
                target_city,
                "unavailable" if not blockers else "blocked",
                blockers or [f"Cooling Priority report not yet generated for '{target_city}'."],
                recs or ["Run Phase 6 cooling priority pipeline on validated Phase 5 outputs."],
            )

        report = cooling_persisted["priority_report"]
        return {
            "city": target_city,
            "status": report.get("status", "completed"),
            "results_available": True,
            "summary": report.get("summary"),
            "completeness": report.get("completeness"),
            "sensitivity_analysis": report.get("sensitivity_analysis"),
            "provenance": report.get("provenance"),
            "excluded_zones_count": len(report.get("excluded_zones_detail", [])),
        }

    @application.get("/api/cooling/recommendations", tags=["Cooling Priority"])
    def get_cooling_recommendations(
        city: str | None = Query(default=None, description="Optional city ID."),
        zone_id: str | None = Query(default=None, description="Optional zone identifier filter."),
        intervention_type: str | None = Query(
            default=None, description="Optional intervention type filter."
        ),
        limit: int = Query(default=100, ge=1, le=1000, description="Maximum items returned."),
    ) -> dict[str, Any]:
        """Return preliminary cooling intervention recommendations or blocked/unavailable status."""
        target_city, gate, _, cooling_persisted, blockers, recs = _resolve_cooling_context(city)
        if not gate.ready:
            return _cooling_unavailable_response(target_city, gate.status, blockers, recs)
        if not cooling_persisted["recommendations_available"]:
            return _cooling_unavailable_response(
                target_city,
                "unavailable" if not blockers else "blocked",
                blockers
                or [f"Cooling recommendations report not yet generated for '{target_city}'."],
                recs or ["Run Phase 6 cooling priority pipeline on validated Phase 5 outputs."],
            )

        rec_report = cooling_persisted["recommendations_report"]
        items = list(rec_report.get("recommendations", []))
        if zone_id:
            items = [item for item in items if str(item.get("zone_id")) == zone_id.strip()]
        if intervention_type:
            items = [
                item
                for item in items
                if str(item.get("intervention_type", "")).lower()
                == intervention_type.strip().lower()
            ]
        return {
            "city": target_city,
            "status": rec_report.get("status", "completed"),
            "results_available": True,
            "methodology_note": rec_report.get("methodology_note"),
            "total_matching": len(items),
            "results": items[:limit],
        }

    @application.get("/api/cooling/zones/{zone_id}", tags=["Cooling Priority"])
    def get_cooling_zone_detail(
        zone_id: str,
        city: str | None = Query(default=None, description="Optional city ID."),
    ) -> dict[str, Any]:
        """Return cooling priority detail and suggestions for a single spatial zone."""
        clean_zone_id = zone_id.strip()
        if not clean_zone_id:
            raise HTTPException(status_code=400, detail="zone_id cannot be blank.")

        target_city, gate, _, cooling_persisted, blockers, recs = _resolve_cooling_context(city)
        if not gate.ready:
            resp = _cooling_unavailable_response(target_city, gate.status, blockers, recs)
            resp["zone_id"] = clean_zone_id
            return resp
        if not cooling_persisted["priority_available"]:
            resp = _cooling_unavailable_response(
                target_city,
                "unavailable" if not blockers else "blocked",
                blockers or [f"Cooling Priority report not yet generated for '{target_city}'."],
                recs or ["Run Phase 6 cooling priority pipeline on validated Phase 5 outputs."],
            )
            resp["zone_id"] = clean_zone_id
            return resp

        report = cooling_persisted["priority_report"]
        ranked = report.get("ranked_zones", [])
        excluded = report.get("excluded_zones_detail", [])
        zone_record = next(
            (z for z in ranked if str(z.get("zone_id")) == clean_zone_id),
            None,
        ) or next(
            (z for z in excluded if str(z.get("zone_id")) == clean_zone_id),
            None,
        )
        if zone_record is None:
            raise HTTPException(
                status_code=404,
                detail=f"Zone '{clean_zone_id}' not found in Cooling Priority report for '{target_city}'.",
            )

        rec_report = cooling_persisted.get("recommendations_report") or {}
        zone_recs = [
            item
            for item in rec_report.get("recommendations", [])
            if str(item.get("zone_id")) == clean_zone_id
        ]
        return {
            "city": target_city,
            "zone_id": clean_zone_id,
            "status": zone_record.get("status", "computed"),
            "results_available": True,
            "zone": zone_record,
            "recommendations": zone_recs,
        }

    return application


app = create_app()
