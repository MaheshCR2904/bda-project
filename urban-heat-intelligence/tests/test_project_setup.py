"""Foundational Phase 1 tests for Urban Heat Intelligence."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from backend.app.main import create_app
from config.loader import (
    PROJECT_ROOT,
    ConfigurationError,
    get_cities,
    get_city_config,
    get_settings,
    resolve_project_path,
    validate_cors_origins,
)
from config.logging_config import setup_logging
from scripts import environment_check


def test_required_project_directories_exist() -> None:
    """Verify that the Phase 1 project directory hierarchy exists."""
    expected_dirs = [
        "data",
        "data/raw",
        "data/cleaned",
        "data/processed",
        "data/external",
        "ingestion",
        "processing",
        "geospatial",
        "analytics",
        "backend",
        "backend/app",
        "frontend",
        "notebooks",
        "config",
        "logs",
        "tests",
        "docs",
        "scripts",
    ]
    for rel_path in expected_dirs:
        target = PROJECT_ROOT / rel_path
        assert target.is_dir(), f"Expected directory missing: {target}"


def test_settings_configuration_loads_cleanly() -> None:
    """Verify settings.yaml loads with required sections and expected defaults."""
    settings = get_settings()
    assert settings["project"]["short_name"] == "urban-heat-intelligence"
    assert settings["application"]["default_city"] == "bengaluru"
    assert settings["application"]["default_country"] == "India"
    assert settings["hdfs"]["namenode_port"] == 9000
    assert settings["spark"]["app_name"] == "UrbanHeatIntelligence"
    assert isinstance(settings["backend"]["cors_origins"], list)
    assert "*" not in settings["backend"]["cors_origins"]


def test_cities_configuration_has_validated_bengaluru_boundary() -> None:
    """Verify cities.yaml configures Bengaluru with the validated 2025 GBA ward boundary."""
    cities = get_cities()
    assert cities["default_city"] == "bengaluru"

    bengaluru = get_city_config("bengaluru")
    assert bengaluru["name"] == "Bengaluru"
    assert bengaluru["state"] == "Karnataka"
    assert bengaluru["country"] == "India"

    geo = bengaluru["geography"]
    assert geo["crs"] == "EPSG:4326"
    assert geo["utm_zone_crs"] == "EPSG:32643"

    bbox = geo["bounding_box"]
    assert "PLACEHOLDER" not in bbox["status"]
    assert bbox["min_lon"] == pytest.approx(77.4598797303818)
    assert bbox["min_lat"] == pytest.approx(12.8334905180039)
    assert bbox["max_lon"] == pytest.approx(77.7840638685349)
    assert bbox["max_lat"] == pytest.approx(13.1426195873817)
    assert bbox["min_lon"] < bbox["max_lon"]
    assert bbox["min_lat"] < bbox["max_lat"]

    centroid = geo["centroid"]
    assert "PLACEHOLDER" not in centroid["status"]
    assert centroid["lon"] == pytest.approx(77.60298712021545)
    assert centroid["lat"] == pytest.approx(12.976321804198292)

    boundary_rel = geo["administrative_boundary_source"]
    assert boundary_rel == "data/external/greater_bengaluru_wards_2025_validated.geojson"
    assert resolve_project_path(boundary_rel).is_file()
    note = str(geo.get("boundary_authority_note", "")).lower()
    assert "proposed 2025 greater bengaluru authority" in note
    assert "pending" in note


def test_production_rejects_wildcard_cors() -> None:
    """Verify production environment rejects wildcard CORS origins."""
    with pytest.raises(ConfigurationError):
        validate_cors_origins(["*"], "production")


def test_env_overrides_are_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify safe environment variable overrides work without modifying YAML files."""
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("BACKEND_PORT", "9005")
    settings = get_settings()
    assert settings["application"]["environment"] == "staging"
    assert settings["backend"]["port"] == 9005


def test_logging_redacts_sensitive_tokens(tmp_path: Path) -> None:
    """Verify logging writes to logs directory and redacts secret-like patterns."""
    log_file = tmp_path / "test_redaction.log"
    logger = setup_logging("urban_heat_intelligence.test_redact", log_file=log_file)
    logger.info("Connecting with token=super_secret_token_123 and password=my_pass")
    for handler in logger.handlers:
        handler.flush()

    content = log_file.read_text(encoding="utf-8")
    assert "super_secret_token_123" not in content
    assert "my_pass" not in content
    assert "[REDACTED]" in content


async def _asgi_get(path: str) -> httpx.Response:
    """Send an ASGI GET request without relying on Starlette TestClient/httpx version coupling."""
    application = create_app()
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.get(path)


def test_backend_root_endpoint() -> None:
    """Verify GET / returns project name and welcome message."""
    response = asyncio.run(_asgi_get("/"))
    assert response.status_code == 200
    payload = response.json()
    assert "Urban Heat Intelligence" in payload["project_name"]
    assert payload["default_city"] == "bengaluru"
    assert "message" in payload


def test_backend_health_endpoint() -> None:
    """Verify GET /api/health returns runtime health and configuration status."""
    response = asyncio.run(_asgi_get("/api/health"))
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["configuration_status"] == "loaded"
    assert payload["environment"] == "development"
    assert payload["python_version"]
    assert payload["config_files_present"]["settings"] is True
    assert payload["config_files_present"]["cities"] is True


def test_environment_check_handles_missing_commands_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify environment_check does not crash when Hadoop/Spark/Java are absent."""
    monkeypatch.setattr(environment_check.shutil, "which", lambda _cmd: None)
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.delenv("HADOOP_HOME", raising=False)
    monkeypatch.delenv("SPARK_HOME", raising=False)
    monkeypatch.setattr(environment_check, "_is_tcp_port_open", lambda *_a, **_kw: False)

    results = environment_check.run_all_checks()
    assert len(results) >= 8
    report = environment_check.format_report(results)
    assert "Environment Validation Report" in report


def test_resolve_project_path_remaps_cross_os_project_paths() -> None:
    """Verify cross-OS absolute paths under urban-heat-intelligence resolve to active PROJECT_ROOT."""
    win_style = (
        "D:\\SEM3\\bda project\\urban-heat-intelligence\\data\\external\\"
        "greater_bengaluru_wards_2025_validated.geojson"
    )
    posix_style = (
        "/mnt/d/SEM3/bda project/urban-heat-intelligence/data/external/"
        "greater_bengaluru_wards_2025_validated.geojson"
    )
    expected = (PROJECT_ROOT / "data/external/greater_bengaluru_wards_2025_validated.geojson").resolve()
    assert resolve_project_path(win_style).resolve() == expected
    assert resolve_project_path(posix_style).resolve() == expected
    assert expected.is_file()
