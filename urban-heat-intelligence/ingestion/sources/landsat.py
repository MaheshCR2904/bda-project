"""NASA / USGS Landsat Collection 2 Level-2 Surface Temperature adapter."""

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


class LandsatSourceAdapter(BaseSourceAdapter):
    """Acquires Landsat Collection 2 Level-2 ST scene catalog and bounded assets.

    Official access mechanism:
    - Scene discovery: USGS LandsatLook STAC API (`/stac-server/search`) for
      `landsat-c2l2-st` (Collection 2 Level-2 Surface Temperature).
    - Raster download: USGS EROS M2M / Earthdata authenticated asset URLs.
    """

    source_name = "landsat"
    dataset_category = "satellite_lst"
    official_product = "Landsat Collection 2 Level-2 Science Product (landsat-c2l2-st)"
    description = (
        "30m multispectral / 100m thermal (resampled to 30m) satellite observations "
        "for historical Land Surface Temperature (LST) and urban surface analysis."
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

        auth_vars = list(src_cfg.get("auth_env_vars", ["USGS_EROS_USERNAME", "USGS_EROS_TOKEN"]))
        missing_auth = check_required_env_vars(auth_vars)
        if missing_auth:
            blockers.append(
                f"Missing required Landsat credentials in environment/.env: {', '.join(missing_auth)}."
            )
            recommendations.append(
                "Register at USGS EarthExplorer / EROS M2M and set USGS_EROS_USERNAME and USGS_EROS_TOKEN in .env."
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
                "stac_search_url", "https://landsatlook.usgs.gov/stac-server/search"
            ),
            "product_identifier": src_cfg.get("collection", "landsat-c2l2-st"),
            "processing_level": src_cfg.get("processing_level", "L2SP"),
            "expected_format": "json",
            "bbox": list(bbox) if bbox else None,
            "date_range": {
                "start_date": ctx.date_range.start_date,
                "end_date": ctx.date_range.end_date,
            },
            "max_cloud_cover_pct": src_cfg.get("max_cloud_cover_pct", 20),
            "max_items": src_cfg.get("max_items", 5),
            "notes": (
                "Queries bounded STAC scene metadata first to avoid downloading the full Landsat archive."
            ),
        }

    def _execute_download(self, ctx: IngestionContext) -> list[DatasetMetadata]:
        src_cfg = ctx.source_config(self.source_name)
        bbox = extract_verified_bbox(ctx.city_config)
        assert bbox is not None

        stac_url = str(
            src_cfg.get("stac_search_url", "https://landsatlook.usgs.gov/stac-server/search")
        )
        collection = str(src_cfg.get("collection", "landsat-c2l2-st"))
        max_cloud = int(src_cfg.get("max_cloud_cover_pct", 20))
        max_items = int(src_cfg.get("max_items", 5))
        start = ctx.date_range.start_date or "2020-03-01"
        end = ctx.date_range.end_date or "2020-03-31"

        payload = {
            "collections": [collection],
            "bbox": list(bbox),
            "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
            "limit": max_items,
            "query": {"eo:cloud_cover": {"lt": max_cloud}},
        }
        headers = {"Accept": "application/geo+json, application/json"}
        eros_token = os.getenv("USGS_EROS_TOKEN", "").strip()
        if eros_token:
            headers["Authorization"] = f"Bearer {eros_token}"

        rate_limit = float(
            ctx.ingestion_config.get("rate_limits", {}).get("earthdata_min_interval_seconds", 1.0)
        )
        dest_dir = ctx.raw_dir_for(self.source_name)
        filename = f"landsat_{ctx.city_id}_{start}_{end}_stac.json"

        dl = ctx.downloader.download(
            url=stac_url,
            dest_dir=dest_dir,
            filename=filename,
            expected_format="json",
            method="POST",
            json_body=payload,
            headers=headers,
            min_interval_seconds=rate_limit,
        )

        return [
            DatasetMetadata(
                dataset_name=f"landsat_{ctx.city_id}_{start}_{end}_stac",
                dataset_source=self.source_name,
                dataset_category=self.dataset_category,
                product_identifier=collection,
                city=ctx.city_id,
                observation_date=f"{start}/{end}",
                requested_date_range=ctx.date_range,
                source_url=stac_url,
                local_file_path=str(dl.file_path) if dl.file_path else None,
                file_format="json",
                file_size_bytes=dl.file_size_bytes,
                sha256_checksum=dl.sha256_checksum,
                spatial_resolution=src_cfg.get("spatial_resolution"),
                temporal_resolution=src_cfg.get("temporal_resolution"),
                coordinate_reference_system=ctx.city_config.get("geography", {}).get("crs"),
                processing_level=src_cfg.get("processing_level", "L2SP"),
                dataset_version="Collection 2",
                download_status=dl.status,
                validation_status=dl.validation_status,
                error_message=dl.error_message,
                license_attribution=src_cfg.get("license_attribution"),
                extra={
                    "platform_family": "Landsat-8 / Landsat-9",
                    "max_cloud_cover_pct": max_cloud,
                    "max_items": max_items,
                },
            )
        ]
