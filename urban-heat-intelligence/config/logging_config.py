"""Reusable, secret-safe logging configuration for Urban Heat Intelligence."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config.loader import ConfigurationError, get_settings, resolve_project_path

_SENSITIVE_PATTERN = re.compile(
    r"(?i)\b(password|passwd|pwd|password_hash|token|refresh_token|secret|api[_-]?key|authorization|mongodb_uri|cookie)\b\s*([=:]\s*)(\S+)"
)
_BEARER_PATTERN = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9\-._~+/]+=*")
_MONGO_URI_PATTERN = re.compile(r"mongodb(\+srv)?://[^\s\"']+")


class SensitiveDataFilter(logging.Filter):
    """Mask accidental credentials or tokens before log records are emitted."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        sanitized = _SENSITIVE_PATTERN.sub(r"\1\2[REDACTED]", message)
        sanitized = _BEARER_PATTERN.sub(r"\1 [REDACTED]", sanitized)
        sanitized = _MONGO_URI_PATTERN.sub("mongodb://[REDACTED]", sanitized)
        if sanitized != message:
            record.msg = sanitized
            record.args = ()
        return True


def setup_logging(
    logger_name: str = "urban_heat_intelligence",
    log_file: str | Path | None = None,
    level: str | None = None,
) -> logging.Logger:
    """Configure and return a logger with console and rotating file handlers."""
    try:
        settings = get_settings()
        log_cfg = settings.get("logging", {})
    except ConfigurationError:
        log_cfg = {}

    resolved_level_name = (level or log_cfg.get("level") or "INFO").upper()
    resolved_level = getattr(logging, resolved_level_name, logging.INFO)

    log_format = log_cfg.get(
        "format", "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    )
    date_format = log_cfg.get("date_format", "%Y-%m-%d %H:%M:%S")
    max_bytes = int(log_cfg.get("max_bytes", 5 * 1024 * 1024))
    backup_count = int(log_cfg.get("backup_count", 3))

    target_log_path = resolve_project_path(
        log_file or log_cfg.get("app_log_file", "logs/app.log")
    )
    target_log_path.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(logger_name)
    logger.setLevel(resolved_level)
    logger.propagate = False

    # Avoid adding duplicate handlers if setup_logging is called repeatedly.
    if logger.handlers:
        return logger

    formatter = logging.Formatter(fmt=log_format, datefmt=date_format)
    redaction_filter = SensitiveDataFilter()

    console_handler = logging.StreamHandler()
    console_handler.setLevel(resolved_level)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(redaction_filter)

    file_handler = RotatingFileHandler(
        filename=target_log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(resolved_level)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redaction_filter)

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    return logger
