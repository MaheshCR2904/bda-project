"""Central YAML and environment configuration loader."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS_PATH: Path = PROJECT_ROOT / "config" / "settings.yaml"
DEFAULT_CITIES_PATH: Path = PROJECT_ROOT / "config" / "cities.yaml"

_REQUIRED_SETTINGS_SECTIONS = (
    "project",
    "application",
    "hdfs",
    "spark",
    "logging",
    "paths",
    "backend",
)


class ConfigurationError(RuntimeError):
    """Raised when configuration files are missing, malformed, or invalid."""


def resolve_project_path(path_value: str | Path) -> Path:
    """Resolve relative or cross-OS (Windows/WSL2) paths safely against PROJECT_ROOT."""
    raw = str(path_value).strip()
    candidate = Path(raw)
    if candidate.is_absolute() and candidate.exists():
        return candidate

    normalized = raw.replace("\\", "/")
    marker = f"/{PROJECT_ROOT.name}/"
    idx = normalized.lower().find(marker.lower())
    if idx != -1:
        rel_part = normalized[idx + len(marker) :]
        rel_resolved = (PROJECT_ROOT / rel_part).resolve()
        if rel_resolved.exists():
            return rel_resolved

    if candidate.is_absolute():
        return candidate
    return (PROJECT_ROOT / candidate).resolve()


def _load_yaml_file(file_path: Path) -> dict[str, Any]:
    """Safely load a YAML mapping file."""
    if not file_path.exists():
        raise ConfigurationError(f"Configuration file not found: {file_path}")
    try:
        with file_path.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML in {file_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ConfigurationError(f"Expected YAML mapping at root of {file_path}")
    return data


def _parse_cors_origins(raw_value: str) -> list[str]:
    """Parse comma-separated CORS origins from an environment variable."""
    return [origin.strip() for origin in raw_value.split(",") if origin.strip()]


def validate_cors_origins(origins: list[str], environment: str) -> list[str]:
    """Validate CORS origins and reject wildcard origins in production."""
    cleaned = [origin.strip() for origin in origins if origin and origin.strip()]
    if environment.lower() == "production" and "*" in cleaned:
        raise ConfigurationError(
            "Wildcard '*' CORS origin is not permitted when environment is 'production'."
        )
    return cleaned


def _apply_env_overrides(settings: dict[str, Any]) -> dict[str, Any]:
    """Apply safe environment variable overrides to loaded settings."""
    env_overrides: list[tuple[str, tuple[str, ...], Any]] = [
        ("APP_ENV", ("application", "environment"), str),
        ("DEFAULT_CITY", ("application", "default_city"), lambda v: v.strip().lower()),
        ("LOG_LEVEL", ("logging", "level"), lambda v: v.strip().upper()),
        ("BACKEND_HOST", ("backend", "host"), str),
        ("BACKEND_PORT", ("backend", "port"), int),
        ("CORS_ORIGINS", ("backend", "cors_origins"), _parse_cors_origins),
        ("MONGODB_DB_NAME", ("mongodb", "database_name"), str),
        ("MONGODB_TIMEOUT_MS", ("mongodb", "server_selection_timeout_ms"), int),
        ("JWT_ISSUER", ("auth", "issuer"), str),
        ("JWT_AUDIENCE", ("auth", "audience"), str),
        ("ACCESS_TOKEN_EXPIRE_MINUTES", ("auth", "access_token_expire_minutes"), int),
        ("REFRESH_TOKEN_EXPIRE_DAYS", ("auth", "refresh_token_expire_days"), int),
        ("COOKIE_SAMESITE", ("auth", "cookie_samesite"), lambda v: v.strip().lower()),
        (
            "COOKIE_SECURE",
            ("auth", "cookie_secure"),
            lambda v: v.strip().lower() in {"1", "true", "yes", "on"},
        ),
        ("HDFS_NAMENODE_HOST", ("hdfs", "namenode_host"), str),
        ("HDFS_NAMENODE_PORT", ("hdfs", "namenode_port"), int),
        ("HDFS_DEFAULT_FS", ("hdfs", "default_fs"), str),
        ("HDFS_BASE_PATH", ("hdfs", "base_path"), str),
        ("SPARK_MASTER", ("spark", "master"), str),
        ("SPARK_DRIVER_MEMORY", ("spark", "driver_memory"), str),
        ("SPARK_EXECUTOR_MEMORY", ("spark", "executor_memory"), str),
        ("SPARK_SHUFFLE_PARTITIONS", ("spark", "shuffle_partitions"), int),
        ("SPARK_LOG_LEVEL", ("spark", "log_level"), lambda v: v.strip().upper()),
        ("INGESTION_START_DATE", ("ingestion", "date_range", "start_date"), str),
        ("INGESTION_END_DATE", ("ingestion", "date_range", "end_date"), str),
        ("INGESTION_TIMEOUT", ("ingestion", "http", "request_timeout_seconds"), int),
    ]

    for env_var, key_path, caster in env_overrides:
        raw_val = os.getenv(env_var)
        if raw_val is None or raw_val.strip() == "":
            continue
        try:
            parsed_val = caster(raw_val.strip())
        except ValueError as exc:
            raise ConfigurationError(
                f"Invalid value for environment variable {env_var}: {exc}"
            ) from exc

        target = settings
        for key in key_path[:-1]:
            target = target.setdefault(key, {})
        target[key_path[-1]] = parsed_val

    return settings


def get_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Load, validate, and return the application settings dictionary."""
    dotenv_path = env_file or (PROJECT_ROOT / ".env")
    if dotenv_path.exists():
        load_dotenv(dotenv_path=dotenv_path, override=False)

    target_path = settings_path or DEFAULT_SETTINGS_PATH
    settings = copy.deepcopy(_load_yaml_file(target_path))

    missing_sections = [
        section for section in _REQUIRED_SETTINGS_SECTIONS if section not in settings
    ]
    if missing_sections:
        raise ConfigurationError(
            f"Missing required configuration sections in {target_path}: {missing_sections}"
        )

    settings = _apply_env_overrides(settings)

    environment = str(settings["application"].get("environment", "development"))
    cors_origins = settings["backend"].get("cors_origins", [])
    if not isinstance(cors_origins, list):
        raise ConfigurationError("backend.cors_origins must be a list of origins.")
    settings["backend"]["cors_origins"] = validate_cors_origins(cors_origins, environment)

    return settings


def get_cities(cities_path: Path | None = None) -> dict[str, Any]:
    """Load and validate the city registry configuration."""
    target_path = cities_path or DEFAULT_CITIES_PATH
    data = _load_yaml_file(target_path)
    cities = data.get("cities")
    if not isinstance(cities, dict) or not cities:
        raise ConfigurationError(f"Expected non-empty 'cities' mapping in {target_path}")
    return data


def get_city_config(
    city_id: str | None = None,
    settings_path: Path | None = None,
    cities_path: Path | None = None,
) -> dict[str, Any]:
    """Return configuration for the requested city or the configured default city."""
    settings = get_settings(settings_path=settings_path)
    cities_data = get_cities(cities_path=cities_path)

    target_city = (
        city_id
        or settings.get("application", {}).get("default_city")
        or cities_data.get("default_city")
    )
    if not target_city:
        raise ConfigurationError("No default city configured.")

    normalized_city = str(target_city).strip().lower()
    city_entry = cities_data["cities"].get(normalized_city)
    if not isinstance(city_entry, dict):
        raise ConfigurationError(
            f"Configured city '{normalized_city}' was not found in cities.yaml."
        )
    return copy.deepcopy(city_entry)


def get_ingestion_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return the ingestion configuration section from settings."""
    settings = get_settings(settings_path=settings_path, env_file=env_file)
    ingestion_cfg = settings.get("ingestion")
    if not isinstance(ingestion_cfg, dict):
        raise ConfigurationError("Missing 'ingestion' configuration section in settings.yaml.")
    return copy.deepcopy(ingestion_cfg)


def get_hdfs_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return the HDFS configuration section from settings."""
    settings = get_settings(settings_path=settings_path, env_file=env_file)
    return copy.deepcopy(settings["hdfs"])


def get_spark_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return the Spark configuration section from settings."""
    settings = get_settings(settings_path=settings_path, env_file=env_file)
    return copy.deepcopy(settings["spark"])


def get_processing_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return the processing configuration section from settings."""
    settings = get_settings(settings_path=settings_path, env_file=env_file)
    return copy.deepcopy(settings.get("processing", {}))


def get_geospatial_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return the geospatial configuration section from settings."""
    settings = get_settings(settings_path=settings_path, env_file=env_file)
    return copy.deepcopy(settings.get("geospatial", {}))


def get_analytics_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return the analytics configuration section from settings."""
    settings = get_settings(settings_path=settings_path, env_file=env_file)
    return copy.deepcopy(settings.get("analytics", {}))


def get_inequality_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return the Heat Inequality Index configuration subsection."""
    analytics_cfg = get_analytics_settings(settings_path=settings_path, env_file=env_file)
    return copy.deepcopy(analytics_cfg.get("heat_inequality_index", {}))


def get_mongodb_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return MongoDB operational configuration (without embedding credentials)."""
    settings = get_settings(settings_path=settings_path, env_file=env_file)
    return copy.deepcopy(settings.get("mongodb", {}))


def get_auth_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return authentication and JWT configuration (without embedding JWT_SECRET_KEY)."""
    settings = get_settings(settings_path=settings_path, env_file=env_file)
    return copy.deepcopy(settings.get("auth", {}))


def get_cooling_priority_settings(
    settings_path: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Return the Cooling Priority Score configuration subsection."""
    analytics_cfg = get_analytics_settings(settings_path=settings_path, env_file=env_file)
    return copy.deepcopy(analytics_cfg.get("cooling_priority", {}))
