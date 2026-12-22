"""Minimal Phase 1 FastAPI application for Urban Heat Intelligence."""

from __future__ import annotations

import platform
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config.loader import (
    DEFAULT_CITIES_PATH,
    DEFAULT_SETTINGS_PATH,
    ConfigurationError,
    get_cities,
    get_settings,
)
from config.logging_config import setup_logging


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


def create_app(custom_settings: dict[str, Any] | None = None) -> FastAPI:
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
        yield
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

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["Accept", "Content-Type"],
    )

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
            "configuration_status": config_status,
            "default_city": app_cfg.get("default_city", "bengaluru"),
            "config_files_present": {
                "settings": DEFAULT_SETTINGS_PATH.exists(),
                "cities": DEFAULT_CITIES_PATH.exists(),
            },
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }

    return application


app = create_app()
