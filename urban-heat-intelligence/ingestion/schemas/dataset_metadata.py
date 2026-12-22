"""Structured dataset metadata schema for Phase 2 ingestion."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

DownloadStatus = Literal[
    "downloaded",
    "skipped",
    "failed",
    "unavailable",
    "dry_run",
]

ValidationStatus = Literal[
    "validated",
    "failed",
    "skipped",
    "unavailable",
    "not_run",
]


class DateRange(BaseModel):
    """Configurable acquisition date range."""

    start_date: str | None = None
    end_date: str | None = None


class DatasetMetadata(BaseModel):
    """Reproducible metadata record associated with an acquired or attempted dataset."""

    dataset_name: str
    dataset_source: str
    dataset_category: str
    product_identifier: str | None = None
    city: str
    observation_date: str | None = None
    requested_date_range: DateRange = Field(default_factory=DateRange)
    download_timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    source_url: str | None = None
    local_file_path: str | None = None
    file_format: str | None = None
    file_size_bytes: int | None = None
    sha256_checksum: str | None = None
    spatial_resolution: str | None = None
    temporal_resolution: str | None = None
    coordinate_reference_system: str | None = None
    processing_level: str | None = None
    dataset_version: str | None = None
    download_status: DownloadStatus
    validation_status: ValidationStatus
    error_message: str | None = None
    license_attribution: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)
