"""NASA MODIS Land Surface Temperature (MOD11A2) source adapter."""

from __future__ import annotations

import os
from typing import Any

from ingestion.base import (
    BaseSourceAdapter,
    IngestionContext,
    SourceCheckResult,
    check_required_env_vars,
    extract_verified_bbox,
)
from ingestion.schemas.dataset_metadata import DatasetMetadata


class MODISSourceAdapter(BaseSourceAdapter):
    """Acquires NASA MODIS MOD11A2 Collection 6.1 1km 8-day LST granule metadata.

    Notes on spatial/temporal characteristics:
    - Spatial resolution is 1000m (1 km Sinusoidal grid), which is substantially
      coarser than Landsat 30m observations and must NOT be treated as equivalent.
    - Temporal resolution is an 8-day clear-sky composite, susceptible to monsoon
      cloud-cover gaps.
    """

    source_name = "modis"
    dataset_category = "satellite_lst"
    official_product = "MOD11A2 Collection 061 (MODIS/Terra LST/Emissivity 8-Day 1km)"
    description = (
        "1000m 8-day composite Land Surface Temperature from NASA LP DAAC via Earthdata CMR."
    )
    requires_auth = True
    requires_bbox = True

    def check_prerequisites(self, ctx: IngestionContext) -> SourceCheckResult:
        src_cfg = ctx.source_config(self.source_name)
        blockers: list[str] = []
        recommendations: list[str] = []

        if extract_verified_bbox(ctx.city_config) is None:
            blockers.append(
                f"Verified geographic bounding_box is not configured for '{ctx.city_id}' in config/cities.yaml."
            )
            recommendations.append(
                "Populate verified min_lon, min_lat, max_lon, max_lat for the city from an authoritative boundary."
            )

        auth_vars = list(src_cfg.get("auth_env_vars", ["NASA_EARTHDATA_TOKEN"]))
        missing_auth = check_required_env_vars(auth_vars)
        if missing_auth:
            blockers.append(
                f"Missing required NASA Earthdata credentials in environment/.env: {', '.join(missing_auth)}."
            )
            recommendations.append(
                "Generate a NASA Earthdata bearer token at urs.earthdata.nasa.gov and set NASA_EARTHDATA_TOKEN in .env."
            )

        return SourceCheckResult(
            ready=len(blockers) == 0,
            blockers=blockers,
            recommendations=recommendations,
        )

    def build_plan(self, ctx: IngestionContext) -> dict[str, Any]:
        src_cfg = ctx.source_config(self.source_name)
        bbox = extract_verified_bbox(ctx.city_config)
        return {
            "source_url": src_cfg.get(
                "cmr_granules_url", "https://cmr.earthdata.nasa.gov/search/granules.json"
            ),
            "product_identifier": src_cfg.get("product_id", "MOD11A2"),
            "collection_version": src_cfg.get("collection_version", "061"),
            "expected_format": "json",
            "bbox": list(bbox) if bbox else None,
            "date_range": {
                "start_date": ctx.date_range.start_date,
                "end_date": ctx.date_range.end_date,
            },
            "max_granules": src_cfg.get("max_granules", 4),
            "resolution_note": "MODIS 1000m resolution differs from Landsat 30m/100m.",
        }

    def _execute_download(self, ctx: IngestionContext) -> list[DatasetMetadata]:
        src_cfg = ctx.source_config(self.source_name)
        bbox = extract_verified_bbox(ctx.city_config)
        assert bbox is not None

        cmr_url = str(
            src_cfg.get(
                "cmr_granules_url", "https://cmr.earthdata.nasa.gov/search/granules.json"
            )
        )
        product_id = str(src_cfg.get("product_id", "MOD11A2"))
        version = str(src_cfg.get("collection_version", "061"))
        max_granules = int(src_cfg.get("max_granules", 4))
        start = ctx.date_range.start_date or "2020-03-01"
        end = ctx.date_range.end_date or "2020-03-31"

        params = {
            "short_name": product_id,
            "version": version,
            "bounding_box": f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}",
            "temporal": f"{start}T00:00:00Z,{end}T23:59:59Z",
            "page_size": max_granules,
        }
        token = os.getenv("NASA_EARTHDATA_TOKEN", "").strip()
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        rate_limit = float(
            ctx.ingestion_config.get("rate_limits", {}).get("earthdata_min_interval_seconds", 1.0)
        )
        dest_dir = ctx.raw_dir_for(self.source_name)
        filename = f"modis_{product_id}_v{version}_{ctx.city_id}_{start}_{end}_cmr.json"

        dl = ctx.downloader.download(
            url=cmr_url,
            dest_dir=dest_dir,
            filename=filename,
            expected_format="json",
            method="GET",
            params=params,
            headers=headers,
            min_interval_seconds=rate_limit,
        )

        return [
            DatasetMetadata(
                dataset_name=f"modis_{product_id}_{ctx.city_id}_{start}_{end}",
                dataset_source=self.source_name,
                dataset_category=self.dataset_category,
                product_identifier=product_id,
                city=ctx.city_id,
                observation_date=f"{start}/{end}",
                requested_date_range=ctx.date_range,
                source_url=cmr_url,
                local_file_path=str(dl.file_path) if dl.file_path else None,
                file_format="json",
                file_size_bytes=dl.file_size_bytes,
                sha256_checksum=dl.sha256_checksum,
                spatial_resolution=src_cfg.get("spatial_resolution", "1000m (1 km Sinusoidal grid)"),
                temporal_resolution=src_cfg.get("temporal_resolution", "8-day composite"),
                coordinate_reference_system="MODIS Sinusoidal (requires Phase 4 reprojection)",
                processing_level=src_cfg.get("processing_level", "L3"),
                dataset_version=version,
                download_status=dl.status,
                validation_status=dl.validation_status,
                error_message=dl.error_message,
                license_attribution=src_cfg.get("license_attribution"),
                extra={
                    "limitations": [
                        "1 km coarse spatial resolution compared to Landsat 30m",
                        "8-day composite can contain cloud-induced missing pixels",
                    ]
                },
            )
        ]
