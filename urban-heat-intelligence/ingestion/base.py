"""Base source adapter contract and shared helper utilities."""

from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from config.loader import resolve_project_path
from ingestion.downloader import StreamDownloader
from ingestion.metadata import MetadataStore
from ingestion.schemas.dataset_metadata import DatasetMetadata, DateRange


@dataclass
class SourceCheckResult:
    """Prerequisite evaluation outcome for a data source."""

    ready: bool
    blockers: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)


@dataclass
class IngestionContext:
    """Runtime execution context shared across ingestion adapters."""

    settings: dict[str, Any]
    ingestion_config: dict[str, Any]
    city_config: dict[str, Any]
    date_range: DateRange
    downloader: StreamDownloader
    metadata_store: MetadataStore
    logger: logging.Logger
    dry_run: bool = False

    @property
    def city_id(self) -> str:
        return str(self.city_config.get("id", "unknown")).lower()

    def source_config(self, source_name: str) -> dict[str, Any]:
        return dict(self.ingestion_config.get("sources", {}).get(source_name, {}))

    def raw_dir_for(self, source_name: str) -> Path:
        base_raw = resolve_project_path(self.ingestion_config.get("download_dir", "data/raw"))
        target = base_raw / source_name
        target.mkdir(parents=True, exist_ok=True)
        return target


def extract_verified_bbox(city_config: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """Return (min_lon, min_lat, max_lon, max_lat) only when all bounds are verified numbers."""
    bbox = city_config.get("geography", {}).get("bounding_box", {})
    coords = (
        bbox.get("min_lon"),
        bbox.get("min_lat"),
        bbox.get("max_lon"),
        bbox.get("max_lat"),
    )
    if any(val is None for val in coords):
        return None
    try:
        min_lon, min_lat, max_lon, max_lat = (float(v) for v in coords)
    except (TypeError, ValueError):
        return None
    if min_lon >= max_lon or min_lat >= max_lat:
        return None
    return (min_lon, min_lat, max_lon, max_lat)


def check_required_env_vars(env_var_names: list[str]) -> list[str]:
    """Return names of required environment variables that are unset or empty."""
    return [name for name in env_var_names if not os.getenv(name, "").strip()]


class BaseSourceAdapter(ABC):
    """Abstract base class for every Phase 2 dataset source adapter."""

    source_name: str = ""
    dataset_category: str = ""
    official_product: str = ""
    description: str = ""
    requires_auth: bool = False
    requires_bbox: bool = True

    def is_enabled(self, ctx: IngestionContext) -> bool:
        """Check both global ingestion config and city-level source toggle."""
        global_enabled = bool(ctx.source_config(self.source_name).get("enabled", True))
        city_sources = ctx.city_config.get("data_sources", {})
        city_flag_key = (
            "osm_enabled"
            if self.source_name == "openstreetmap"
            else f"{self.source_name}_enabled"
        )
        city_enabled = bool(city_sources.get(city_flag_key, True))
        return global_enabled and city_enabled

    def describe(self, ctx: IngestionContext) -> dict[str, Any]:
        """Return safe, secret-free metadata about this source adapter."""
        src_cfg = ctx.source_config(self.source_name)
        auth_vars = list(src_cfg.get("auth_env_vars", []))
        missing_auth = check_required_env_vars(auth_vars)
        prereq = self.check_prerequisites(ctx)
        return {
            "source_name": self.source_name,
            "category": self.dataset_category,
            "official_product": self.official_product,
            "provider": src_cfg.get("provider"),
            "enabled": self.is_enabled(ctx),
            "requires_auth": self.requires_auth,
            "auth_env_vars": auth_vars,
            "credentials_configured": len(missing_auth) == 0,
            "requires_verified_bbox": self.requires_bbox,
            "ready_for_city": prereq.ready,
            "blockers": prereq.blockers,
            "spatial_resolution": src_cfg.get("spatial_resolution"),
            "temporal_resolution": src_cfg.get("temporal_resolution"),
            "license_attribution": src_cfg.get("license_attribution"),
        }

    @abstractmethod
    def check_prerequisites(self, ctx: IngestionContext) -> SourceCheckResult:
        """Validate whether geographical boundaries, config, and credentials exist."""

    @abstractmethod
    def build_plan(self, ctx: IngestionContext) -> dict[str, Any]:
        """Describe the planned acquisition request for dry-run inspection."""

    @abstractmethod
    def _execute_download(self, ctx: IngestionContext) -> list[DatasetMetadata]:
        """Perform actual API query/download and return metadata records."""

    def ingest(self, ctx: IngestionContext) -> list[DatasetMetadata]:
        """Execute prerequisite check, dry-run handling, or live acquisition safely."""
        src_cfg = ctx.source_config(self.source_name)
        prereq = self.check_prerequisites(ctx)
        plan = self.build_plan(ctx)

        if ctx.dry_run:
            record = DatasetMetadata(
                dataset_name=f"{self.source_name}_{ctx.city_id}_dry_run",
                dataset_source=self.source_name,
                dataset_category=self.dataset_category,
                product_identifier=plan.get("product_identifier"),
                city=ctx.city_id,
                requested_date_range=ctx.date_range,
                source_url=plan.get("source_url"),
                file_format=plan.get("expected_format"),
                spatial_resolution=src_cfg.get("spatial_resolution"),
                temporal_resolution=src_cfg.get("temporal_resolution"),
                coordinate_reference_system=ctx.city_config.get("geography", {}).get("crs"),
                processing_level=src_cfg.get("processing_level"),
                dataset_version=str(src_cfg.get("collection_version") or src_cfg.get("dataset_year") or "unknown"),
                download_status="dry_run",
                validation_status="not_run",
                error_message="; ".join(prereq.blockers) if not prereq.ready else None,
                license_attribution=src_cfg.get("license_attribution"),
                extra={
                    "dry_run": True,
                    "ready": prereq.ready,
                    "blockers": prereq.blockers,
                    "recommendations": prereq.recommendations,
                    "planned_request": plan,
                },
            )
            return [record]

        if not prereq.ready:
            blocker_msg = "; ".join(prereq.blockers)
            ctx.logger.warning(
                "Source '%s' unavailable for city '%s': %s",
                self.source_name,
                ctx.city_id,
                blocker_msg,
            )
            record = DatasetMetadata(
                dataset_name=f"{self.source_name}_{ctx.city_id}_unavailable",
                dataset_source=self.source_name,
                dataset_category=self.dataset_category,
                product_identifier=plan.get("product_identifier"),
                city=ctx.city_id,
                requested_date_range=ctx.date_range,
                source_url=plan.get("source_url"),
                file_format=plan.get("expected_format"),
                spatial_resolution=src_cfg.get("spatial_resolution"),
                temporal_resolution=src_cfg.get("temporal_resolution"),
                coordinate_reference_system=ctx.city_config.get("geography", {}).get("crs"),
                processing_level=src_cfg.get("processing_level"),
                dataset_version=str(src_cfg.get("collection_version") or src_cfg.get("dataset_year") or "unknown"),
                download_status="unavailable",
                validation_status="unavailable",
                error_message=blocker_msg,
                license_attribution=src_cfg.get("license_attribution"),
                extra={
                    "blockers": prereq.blockers,
                    "recommendations": prereq.recommendations,
                    "planned_request": plan,
                },
            )
            ctx.metadata_store.save(record)
            return [record]

        records = self._execute_download(ctx)
        for rec in records:
            ctx.metadata_store.save(rec)
        return records
