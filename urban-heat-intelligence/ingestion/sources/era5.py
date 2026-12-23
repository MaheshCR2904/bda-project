"""Copernicus ERA5 climate & weather reanalysis source adapter."""

from __future__ import annotations

import os
from datetime import date
from typing import Any

from ingestion.base import (
    BaseSourceAdapter,
    IngestionContext,
    SourceCheckResult,
    check_required_env_vars,
    extract_verified_bbox,
)
from ingestion.schemas.dataset_metadata import DatasetMetadata


class ERA5SourceAdapter(BaseSourceAdapter):
    """Acquires ERA5 single-level meteorological reanalysis context via CDS API.

    Scientific note:
    - ERA5 `2m_temperature` represents modeled near-surface AIR temperature at 2m
      height (~27.8 km grid), which is physically distinct from satellite-derived
      radiometric Land Surface Temperature (LST).
    """

    source_name = "era5"
    dataset_category = "climate_reanalysis"
    official_product = "ECMWF ERA5 Hourly Single Levels (reanalysis-era5-single-levels)"
    description = (
        "Hourly air temperature, precipitation, 10m wind components, and solar radiation "
        "from Copernicus Climate Data Store (CDS)."
    )
    requires_auth = True
    requires_bbox = True

    @staticmethod
    def _requested_days(start_str: str | None, end_str: str | None) -> int | None:
        if not start_str or not end_str:
            return None
        try:
            start_dt = date.fromisoformat(start_str)
            end_dt = date.fromisoformat(end_str)
            return (end_dt - start_dt).days + 1
        except ValueError:
            return None

    def check_prerequisites(self, ctx: IngestionContext) -> SourceCheckResult:
        src_cfg = ctx.source_config(self.source_name)
        blockers: list[str] = []
        recommendations: list[str] = []

        if extract_verified_bbox(ctx.city_config) is None:
            blockers.append(
                f"Verified geographic bounding_box is not configured for '{ctx.city_id}' in config/cities.yaml."
            )
            recommendations.append(
                "Populate verified min_lon, min_lat, max_lon, max_lat so CDS 'area' [N, W, S, E] can be bounded."
            )

        max_days = int(src_cfg.get("max_days_per_request", 31))
        days = self._requested_days(ctx.date_range.start_date, ctx.date_range.end_date)
        if days is None or days <= 0:
            blockers.append("Invalid or missing ingestion date_range for ERA5 request.")
            recommendations.append("Set valid ISO start_date and end_date in config/settings.yaml.")
        elif days > max_days:
            blockers.append(
                f"Requested ERA5 span ({days} days) exceeds max_days_per_request ({max_days}) guard."
            )
            recommendations.append(
                "Split large ERA5 intervals or raise max_days_per_request explicitly in settings.yaml."
            )

        auth_vars = list(src_cfg.get("auth_env_vars", ["CDS_API_KEY"]))
        missing_auth = check_required_env_vars(auth_vars)
        if missing_auth:
            blockers.append(
                f"Missing required Copernicus CDS credentials in environment/.env: {', '.join(missing_auth)}."
            )
            recommendations.append(
                "Accept the ERA5 license on cds.climate.copernicus.eu and set CDS_API_KEY in .env."
            )

        return SourceCheckResult(
            ready=len(blockers) == 0,
            blockers=blockers,
            recommendations=recommendations,
        )

    def build_plan(self, ctx: IngestionContext) -> dict[str, Any]:
        src_cfg = ctx.source_config(self.source_name)
        bbox = extract_verified_bbox(ctx.city_config)
        # CDS area format is [North, West, South, East]
        cds_area = [bbox[3], bbox[0], bbox[1], bbox[2]] if bbox else None
        return {
            "source_url": src_cfg.get("api_url", "https://cds.climate.copernicus.eu/api"),
            "product_identifier": src_cfg.get("dataset_id", "reanalysis-era5-single-levels"),
            "expected_format": src_cfg.get("output_format", "netcdf"),
            "variables": src_cfg.get("variables", []),
            "cds_area_nwse": cds_area,
            "date_range": {
                "start_date": ctx.date_range.start_date,
                "end_date": ctx.date_range.end_date,
            },
            "scientific_note": (
                "ERA5 2m_temperature measures 2m air temperature, not satellite Land Surface Temperature."
            ),
        }

    def _execute_download(self, ctx: IngestionContext) -> list[DatasetMetadata]:
        src_cfg = ctx.source_config(self.source_name)
        bbox = extract_verified_bbox(ctx.city_config)
        assert bbox is not None

        dataset_id = str(src_cfg.get("dataset_id", "reanalysis-era5-single-levels"))
        api_url = os.getenv("CDS_API_URL", str(src_cfg.get("api_url", "https://cds.climate.copernicus.eu/api"))).rstrip("/")
        retrieve_url = f"{api_url}/retrieve/v1/processes/{dataset_id}/execution"
        api_key = os.getenv("CDS_API_KEY", "").strip()
        start = ctx.date_range.start_date or "2020-03-01"
        end = ctx.date_range.end_date or "2020-03-31"
        variables = list(src_cfg.get("variables", ["2m_temperature"]))
        fmt = str(src_cfg.get("output_format", "netcdf"))

        request_body = {
            "inputs": {
                "product_type": ["reanalysis"],
                "variable": variables,
                "date": [f"{start}/{end}"],
                "time": ["00:00", "06:00", "12:00", "18:00"],
                "area": [bbox[3], bbox[0], bbox[1], bbox[2]],
                "data_format": fmt,
            }
        }
        headers = {
            "PRIVATE-TOKEN": api_key,
            "Content-Type": "application/json",
            "Accept": "application/x-netcdf, application/json",
        }

        rate_limit = float(
            ctx.ingestion_config.get("rate_limits", {}).get("cds_min_interval_seconds", 2.0)
        )
        dest_dir = ctx.raw_dir_for(self.source_name)
        ext = "nc" if fmt == "netcdf" else fmt
        filename = f"era5_{ctx.city_id}_{start}_{end}.{ext}"

        dl = ctx.downloader.download(
            url=retrieve_url,
            dest_dir=dest_dir,
            filename=filename,
            expected_format=fmt,
            method="POST",
            json_body=request_body,
            headers=headers,
            min_interval_seconds=rate_limit,
        )

        return [
            DatasetMetadata(
                dataset_name=f"era5_{ctx.city_id}_{start}_{end}",
                dataset_source=self.source_name,
                dataset_category=self.dataset_category,
                product_identifier=dataset_id,
                city=ctx.city_id,
                observation_date=f"{start}/{end}",
                requested_date_range=ctx.date_range,
                source_url=retrieve_url,
                local_file_path=str(dl.file_path) if dl.file_path else None,
                file_format=fmt,
                file_size_bytes=dl.file_size_bytes,
                sha256_checksum=dl.sha256_checksum,
                spatial_resolution=src_cfg.get("spatial_resolution", "0.25 deg (~27.8 km)"),
                temporal_resolution=src_cfg.get("temporal_resolution", "hourly"),
                coordinate_reference_system="EPSG:4326 (regular lat-lon grid)",
                processing_level="reanalysis",
                dataset_version="ERA5",
                download_status=dl.status,
                validation_status=dl.validation_status,
                error_message=dl.error_message,
                license_attribution=src_cfg.get("license_attribution"),
                extra={
                    "variables": variables,
                    "air_vs_lst_note": (
                        "2m_temperature is modeled air temperature, distinct from satellite LST."
                    ),
                },
            )
        ]
