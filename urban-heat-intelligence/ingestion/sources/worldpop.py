"""WorldPop gridded population dataset source adapter."""

from __future__ import annotations

from typing import Any

import requests

from ingestion.base import BaseSourceAdapter, IngestionContext, SourceCheckResult
from ingestion.schemas.dataset_metadata import DatasetMetadata


class WorldPopSourceAdapter(BaseSourceAdapter):
    """Acquires country-level WorldPop 100m UN-adjusted population count GeoTIFFs.

    Official access mechanism:
    - Metadata REST API: `https://www.worldpop.org/rest/data/pop/wpgpunadj?iso3=IND`
    - Direct GeoTIFF download from the returned `files` URL (bounded by
      `max_file_size_bytes` to prevent accidental giant archive pulls).

    Limitations documented:
    - Top-down census disaggregation model (2000-2020 UN-adjusted series), not a
      direct real-time household count.
    - Country file covers all of India; city-level clipping occurs in Phase 4.
    """

    source_name = "worldpop"
    dataset_category = "population_grid"
    official_product = "WorldPop UN-Adjusted Population Count 100m (wpgpunadj)"
    description = (
        "100m gridded population distribution for India (ISO3: IND) used for future "
        "population heat-exposure analysis."
    )
    requires_auth = False
    requires_bbox = False

    @staticmethod
    def _period_suitability_note(start_date: str | None, end_date: str | None, dataset_year: int) -> str:
        years: list[int] = []
        for val in (start_date, end_date):
            if val and len(val) >= 4 and val[:4].isdigit():
                years.append(int(val[:4]))
        if not years:
            return f"Dataset year {dataset_year}; requested period year not specified."
        if all(y == dataset_year for y in years):
            return f"Suitable: requested period ({min(years)}-{max(years)}) matches dataset year {dataset_year}."
        return (
            f"Temporal mismatch warning: requested period covers {min(years)}-{max(years)}, "
            f"whereas WorldPop UN-adjusted grid is for {dataset_year}."
        )

    def check_prerequisites(self, ctx: IngestionContext) -> SourceCheckResult:
        src_cfg = ctx.source_config(self.source_name)
        blockers: list[str] = []
        recommendations: list[str] = []

        country_code = str(ctx.city_config.get("country_code", "")).strip().upper()
        if not country_code:
            blockers.append("City configuration is missing country_code (e.g. 'IN').")
            recommendations.append("Set country_code in config/cities.yaml.")

        dataset_year = src_cfg.get("dataset_year")
        if not isinstance(dataset_year, int) or dataset_year < 2000 or dataset_year > 2020:
            blockers.append(
                f"Configured WorldPop wpgpunadj dataset_year ({dataset_year}) is outside 2000-2020 coverage."
            )
            recommendations.append("Set ingestion.sources.worldpop.dataset_year between 2000 and 2020.")

        return SourceCheckResult(
            ready=len(blockers) == 0,
            blockers=blockers,
            recommendations=recommendations,
        )

    def build_plan(self, ctx: IngestionContext) -> dict[str, Any]:
        src_cfg = ctx.source_config(self.source_name)
        dataset_year = int(src_cfg.get("dataset_year", 2020))
        iso3 = "IND" if str(ctx.city_config.get("country_code", "IN")).upper() == "IN" else str(
            ctx.city_config.get("country_code", "IND")
        ).upper()
        api_url = str(
            src_cfg.get("api_url", "https://www.worldpop.org/rest/data/pop/wpgpunadj")
        )
        return {
            "source_url": f"{api_url}?iso3={iso3}",
            "product_identifier": f"wpgpunadj_{iso3}_{dataset_year}",
            "expected_format": "geotiff",
            "country_iso3": iso3,
            "dataset_year": dataset_year,
            "max_file_size_bytes": src_cfg.get(
                "max_file_size_bytes",
                ctx.ingestion_config.get("http", {}).get("max_file_size_bytes"),
            ),
            "temporal_suitability": self._period_suitability_note(
                ctx.date_range.start_date, ctx.date_range.end_date, dataset_year
            ),
        }

    def _execute_download(self, ctx: IngestionContext) -> list[DatasetMetadata]:
        src_cfg = ctx.source_config(self.source_name)
        plan = self.build_plan(ctx)
        dataset_year = int(plan["dataset_year"])
        iso3 = str(plan["country_iso3"])
        catalog_url = str(plan["source_url"])
        max_bytes = int(
            src_cfg.get(
                "max_file_size_bytes",
                ctx.ingestion_config.get("http", {}).get("max_file_size_bytes", 104857600),
            )
        )
        timeout = int(
            ctx.ingestion_config.get("http", {}).get("request_timeout_seconds", 30)
        )

        # Query WorldPop REST catalog to resolve the exact year's GeoTIFF URL.
        try:
            resp = ctx.downloader.session.get(catalog_url, timeout=timeout)
            resp.raise_for_status()
            catalog_json = resp.json()
        except (requests.RequestException, ValueError) as exc:
            return [
                DatasetMetadata(
                    dataset_name=f"worldpop_{iso3}_{dataset_year}",
                    dataset_source=self.source_name,
                    dataset_category=self.dataset_category,
                    product_identifier=plan["product_identifier"],
                    city=ctx.city_id,
                    observation_date=str(dataset_year),
                    requested_date_range=ctx.date_range,
                    source_url=catalog_url,
                    file_format="geotiff",
                    spatial_resolution=src_cfg.get("spatial_resolution"),
                    temporal_resolution=src_cfg.get("temporal_resolution"),
                    coordinate_reference_system="EPSG:4326",
                    dataset_version=str(dataset_year),
                    download_status="failed",
                    validation_status="not_run",
                    error_message=f"Failed to query WorldPop catalog API: {exc}",
                    license_attribution=src_cfg.get("license_attribution"),
                    extra={"temporal_suitability": plan["temporal_suitability"]},
                )
            ]

        entries = catalog_json.get("data", []) if isinstance(catalog_json, dict) else []
        match = next(
            (
                item
                for item in entries
                if str(item.get("popyear")) == str(dataset_year) and item.get("files")
            ),
            None,
        )
        if not match:
            return [
                DatasetMetadata(
                    dataset_name=f"worldpop_{iso3}_{dataset_year}",
                    dataset_source=self.source_name,
                    dataset_category=self.dataset_category,
                    product_identifier=plan["product_identifier"],
                    city=ctx.city_id,
                    observation_date=str(dataset_year),
                    requested_date_range=ctx.date_range,
                    source_url=catalog_url,
                    file_format="geotiff",
                    spatial_resolution=src_cfg.get("spatial_resolution"),
                    temporal_resolution=src_cfg.get("temporal_resolution"),
                    coordinate_reference_system="EPSG:4326",
                    dataset_version=str(dataset_year),
                    download_status="unavailable",
                    validation_status="unavailable",
                    error_message=(
                        f"No WorldPop file entry found for ISO3={iso3} year={dataset_year}."
                    ),
                    license_attribution=src_cfg.get("license_attribution"),
                    extra={"temporal_suitability": plan["temporal_suitability"]},
                )
            ]

        file_url = str(match["files"][0])
        rate_limit = float(
            ctx.ingestion_config.get("rate_limits", {}).get("worldpop_min_interval_seconds", 1.0)
        )
        dest_dir = ctx.raw_dir_for(self.source_name)
        filename = f"worldpop_{iso3}_{dataset_year}_100m.tif"

        dl = ctx.downloader.download(
            url=file_url,
            dest_dir=dest_dir,
            filename=filename,
            expected_format="geotiff",
            method="GET",
            min_interval_seconds=rate_limit,
            max_file_size_bytes=max_bytes,
        )

        return [
            DatasetMetadata(
                dataset_name=f"worldpop_{iso3}_{dataset_year}",
                dataset_source=self.source_name,
                dataset_category=self.dataset_category,
                product_identifier=str(match.get("id") or plan["product_identifier"]),
                city=ctx.city_id,
                observation_date=str(dataset_year),
                requested_date_range=ctx.date_range,
                source_url=file_url,
                local_file_path=str(dl.file_path) if dl.file_path else None,
                file_format="geotiff",
                file_size_bytes=dl.file_size_bytes,
                sha256_checksum=dl.sha256_checksum,
                spatial_resolution=src_cfg.get("spatial_resolution", "100m (3 arc-seconds)"),
                temporal_resolution=src_cfg.get("temporal_resolution", "annual"),
                coordinate_reference_system="EPSG:4326",
                processing_level="Modelled UN-adjusted population count",
                dataset_version=str(dataset_year),
                download_status=dl.status,
                validation_status=dl.validation_status,
                error_message=dl.error_message,
                license_attribution=src_cfg.get("license_attribution"),
                extra={
                    "country_iso3": iso3,
                    "temporal_suitability": plan["temporal_suitability"],
                    "limitations": [
                        "Top-down spatial disaggregation of census counts; not direct ground enumeration",
                        "National file covers all of India and requires Phase 4 city boundary clipping",
                    ],
                },
            )
        ]
