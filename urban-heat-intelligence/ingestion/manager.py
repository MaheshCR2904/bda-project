"""Central ingestion orchestrator coordinating configured source adapters."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from config.loader import (
    get_city_config,
    get_ingestion_settings,
    get_settings,
    resolve_project_path,
)
from config.logging_config import setup_logging
from ingestion.base import IngestionContext
from ingestion.downloader import StreamDownloader
from ingestion.metadata import MetadataStore
from ingestion.registry import SourceRegistry
from ingestion.reporting import build_ingestion_report, generate_and_save_report
from ingestion.schemas.dataset_metadata import DatasetMetadata, DateRange


class IngestionManager:
    """Coordinates multi-source data acquisition, validation, and reporting."""

    def __init__(
        self,
        settings: dict[str, Any] | None = None,
        registry: SourceRegistry | None = None,
        metadata_store: MetadataStore | None = None,
        downloader: StreamDownloader | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.ingestion_config = (
            dict(self.settings.get("ingestion"))
            if isinstance(self.settings.get("ingestion"), dict)
            else get_ingestion_settings()
        )
        self.logger = logger or setup_logging("urban_heat_intelligence.ingestion")
        self.registry = registry or SourceRegistry()

        metadata_dir = resolve_project_path(
            self.ingestion_config.get("metadata_dir", "data/raw/metadata")
        )
        self.metadata_store = metadata_store or MetadataStore(metadata_dir)

        http_cfg = self.ingestion_config.get("http", {})
        self.downloader = downloader or StreamDownloader(
            timeout_seconds=int(http_cfg.get("request_timeout_seconds", 30)),
            retry_count=int(http_cfg.get("retry_count", 3)),
            retry_delay_seconds=float(http_cfg.get("retry_delay_seconds", 2.0)),
            backoff_factor=float(http_cfg.get("backoff_factor", 2.0)),
            chunk_size_bytes=int(http_cfg.get("chunk_size_bytes", 65536)),
            max_file_size_bytes=int(http_cfg.get("max_file_size_bytes", 104857600)),
            user_agent=str(http_cfg.get("user_agent", "UrbanHeatIntelligence/0.2")),
            logger=self.logger,
        )

    def _resolve_city_config(self, city_id: str | None = None) -> dict[str, Any]:
        target_city = city_id or self.ingestion_config.get("default_city")
        return get_city_config(city_id=target_city)

    def build_context(
        self,
        city_id: str | None = None,
        dry_run: bool = False,
    ) -> IngestionContext:
        """Create an IngestionContext for the requested or default city."""
        city_cfg = self._resolve_city_config(city_id)
        date_cfg = self.ingestion_config.get("date_range", {})
        date_range = DateRange(
            start_date=date_cfg.get("start_date"),
            end_date=date_cfg.get("end_date"),
        )
        return IngestionContext(
            settings=self.settings,
            ingestion_config=self.ingestion_config,
            city_config=city_cfg,
            date_range=date_range,
            downloader=self.downloader,
            metadata_store=self.metadata_store,
            logger=self.logger,
            dry_run=dry_run,
        )

    def list_available_sources(self, city_id: str | None = None) -> list[dict[str, Any]]:
        """Return safe descriptive summaries for every registered source."""
        ctx = self.build_context(city_id=city_id, dry_run=True)
        return [
            self.registry.get(name).describe(ctx) for name in self.registry.list_names()
        ]

    def list_enabled_sources(self, city_id: str | None = None) -> list[str]:
        """Return source names enabled in both global and city configuration."""
        ctx = self.build_context(city_id=city_id, dry_run=True)
        return [
            name
            for name in self.registry.list_names()
            if self.registry.get(name).is_enabled(ctx)
        ]

    def run_source(
        self,
        source_name: str,
        city_id: str | None = None,
        dry_run: bool = False,
    ) -> list[DatasetMetadata]:
        """Execute a single source adapter safely without crashing on source errors."""
        adapter = self.registry.get(source_name)
        ctx = self.build_context(city_id=city_id, dry_run=dry_run)

        if not adapter.is_enabled(ctx):
            self.logger.info(
                "Source '%s' is disabled for city '%s'; skipping.",
                adapter.source_name,
                ctx.city_id,
            )
            skipped = DatasetMetadata(
                dataset_name=f"{adapter.source_name}_{ctx.city_id}_disabled",
                dataset_source=adapter.source_name,
                dataset_category=adapter.dataset_category,
                product_identifier=adapter.official_product,
                city=ctx.city_id,
                requested_date_range=ctx.date_range,
                download_status="dry_run" if dry_run else "skipped",
                validation_status="not_run" if dry_run else "skipped",
                error_message="Source is disabled in configuration.",
            )
            if not dry_run:
                self.metadata_store.save(skipped)
            return [skipped]

        try:
            return adapter.ingest(ctx)
        except Exception as exc:  # pragma: no cover - defensive isolation guard
            self.logger.exception(
                "Unexpected failure in source '%s' for city '%s': %s",
                adapter.source_name,
                ctx.city_id,
                exc,
            )
            failed = DatasetMetadata(
                dataset_name=f"{adapter.source_name}_{ctx.city_id}_error",
                dataset_source=adapter.source_name,
                dataset_category=adapter.dataset_category,
                product_identifier=adapter.official_product,
                city=ctx.city_id,
                requested_date_range=ctx.date_range,
                download_status="failed",
                validation_status="not_run",
                error_message=f"Unexpected ingestion error: {exc}",
            )
            if not dry_run:
                self.metadata_store.save(failed)
            return [failed]

    def run_all(
        self,
        city_id: str | None = None,
        dry_run: bool = False,
        only_enabled: bool = True,
    ) -> dict[str, Any]:
        """Execute all configured sources independently and return an ingestion report."""
        target_sources = (
            self.list_enabled_sources(city_id=city_id)
            if only_enabled
            else self.registry.list_names()
        )
        collected: list[DatasetMetadata] = []
        for source_name in target_sources:
            records = self.run_source(source_name=source_name, city_id=city_id, dry_run=dry_run)
            collected.extend(records)

        if dry_run:
            return build_ingestion_report(records=collected, city_filter=city_id)

        return self.generate_report(city_id=city_id, save=True)

    def generate_report(
        self,
        city_id: str | None = None,
        save: bool = True,
    ) -> dict[str, Any]:
        """Generate and optionally save the inventory report from stored metadata."""
        report_path: Path = resolve_project_path(
            self.ingestion_config.get(
                "report_file", "data/raw/metadata/ingestion_report.json"
            )
        )
        return generate_and_save_report(
            metadata_store=self.metadata_store,
            report_path=report_path,
            city_filter=city_id,
            save=save,
        )
