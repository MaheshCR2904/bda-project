"""OpenStreetMap Overpass API source adapter."""

from __future__ import annotations

from typing import Any

from ingestion.base import (
    BaseSourceAdapter,
    IngestionContext,
    SourceCheckResult,
    extract_verified_bbox,
)
from ingestion.schemas.dataset_metadata import DatasetMetadata


class OpenStreetMapSourceAdapter(BaseSourceAdapter):
    """Acquires urban form vector features via the OpenStreetMap Overpass API.

    Feature groups:
    - buildings (`building`)
    - roads (`highway`)
    - landuse (`landuse`)
    - green_spaces (`leisure=park|garden`, `landuse=forest|grass`, `natural=wood`)
    - water_bodies (`natural=water`, `waterway`)

    Limitations documented:
    - OpenStreetMap is crowdsourced; feature completeness and attribute tagging
      vary across neighborhoods and should not be assumed uniform.
    - The Overpass API returns a live OSM database snapshot at query execution
      time (`osm3s.timestamp_osm_base`), not historical observations matching
      a past `requested_date_range`.
    """

    source_name = "openstreetmap"
    dataset_category = "urban_vector"
    official_product = "OpenStreetMap Overpass API Vector Extract"
    description = (
        "Urban infrastructure, buildings, roads, land-use, green spaces, and water "
        "features queried within a verified city bounding box."
    )
    requires_auth = False
    requires_bbox = True

    @staticmethod
    def build_overpass_query(
        bbox: tuple[float, float, float, float],
        feature_groups: list[str],
        timeout_seconds: int = 60,
        max_response_bytes: int = 52428800,
    ) -> str:
        """Construct a bounded Overpass QL query using (south, west, north, east)."""
        min_lon, min_lat, max_lon, max_lat = bbox
        bbox_str = f"{min_lat},{min_lon},{max_lat},{max_lon}"

        clauses: list[str] = []
        if "buildings" in feature_groups:
            clauses.append(f'  nwr["building"]({bbox_str});')
        if "roads" in feature_groups:
            clauses.append(f'  way["highway"]({bbox_str});')
        if "landuse" in feature_groups:
            clauses.append(f'  nwr["landuse"]({bbox_str});')
        if "green_spaces" in feature_groups:
            clauses.append(f'  nwr["leisure"~"park|garden|recreation_ground"]({bbox_str});')
            clauses.append(f'  nwr["natural"="wood"]({bbox_str});')
        if "water_bodies" in feature_groups:
            clauses.append(f'  nwr["natural"="water"]({bbox_str});')
            clauses.append(f'  way["waterway"]({bbox_str});')

        body = "\n".join(clauses) if clauses else f'  nwr["building"]({bbox_str});'
        return (
            f"[out:json][timeout:{timeout_seconds}][maxsize:{max_response_bytes}];\n"
            "(\n"
            f"{body}\n"
            ");\n"
            "out geom;"
        )

    def check_prerequisites(self, ctx: IngestionContext) -> SourceCheckResult:
        blockers: list[str] = []
        recommendations: list[str] = []

        if extract_verified_bbox(ctx.city_config) is None:
            blockers.append(
                f"Verified geographic bounding_box is not configured for '{ctx.city_id}' in config/cities.yaml."
            )
            recommendations.append(
                "Populate verified min_lon, min_lat, max_lon, max_lat in config/cities.yaml before querying Overpass API."
            )

        return SourceCheckResult(
            ready=len(blockers) == 0,
            blockers=blockers,
            recommendations=recommendations,
        )

    def build_plan(self, ctx: IngestionContext) -> dict[str, Any]:
        src_cfg = ctx.source_config(self.source_name)
        bbox = extract_verified_bbox(ctx.city_config)
        feature_groups = list(
            src_cfg.get(
                "feature_groups",
                ["buildings", "roads", "landuse", "green_spaces", "water_bodies"],
            )
        )
        timeout_seconds = int(src_cfg.get("timeout_seconds", 60))
        max_bytes = int(src_cfg.get("max_response_bytes", 52428800))
        query = (
            self.build_overpass_query(bbox, feature_groups, timeout_seconds, max_bytes)
            if bbox
            else None
        )
        return {
            "source_url": src_cfg.get("overpass_url", "https://overpass-api.de/api/interpreter"),
            "product_identifier": "overpass_urban_context",
            "expected_format": src_cfg.get("output_format", "json"),
            "feature_groups": feature_groups,
            "bbox": list(bbox) if bbox else None,
            "overpass_query": query,
        }

    def _execute_download(self, ctx: IngestionContext) -> list[DatasetMetadata]:
        src_cfg = ctx.source_config(self.source_name)
        bbox = extract_verified_bbox(ctx.city_config)
        assert bbox is not None

        overpass_url = str(
            src_cfg.get("overpass_url", "https://overpass-api.de/api/interpreter")
        )
        feature_groups = list(
            src_cfg.get(
                "feature_groups",
                ["buildings", "roads", "landuse", "green_spaces", "water_bodies"],
            )
        )
        timeout_seconds = int(src_cfg.get("timeout_seconds", 60))
        max_bytes = int(src_cfg.get("max_response_bytes", 52428800))
        query = self.build_overpass_query(bbox, feature_groups, timeout_seconds, max_bytes)

        rate_limit = float(
            ctx.ingestion_config.get("rate_limits", {}).get("overpass_min_interval_seconds", 5.0)
        )
        dest_dir = ctx.raw_dir_for(self.source_name)
        filename = f"osm_{ctx.city_id}_urban_features.json"

        dl = ctx.downloader.download(
            url=overpass_url,
            dest_dir=dest_dir,
            filename=filename,
            expected_format="osm_json",
            method="POST",
            data={"data": query},
            min_interval_seconds=rate_limit,
            max_file_size_bytes=max_bytes,
        )
        details = dl.validation_details if isinstance(dl.validation_details, dict) else {}
        snapshot_ts = details.get("snapshot_timestamp")
        validation_limitations = list(details.get("validation_limitations", []))

        return [
            DatasetMetadata(
                dataset_name=f"osm_{ctx.city_id}_urban_features",
                dataset_source=self.source_name,
                dataset_category=self.dataset_category,
                product_identifier="overpass_urban_context",
                city=ctx.city_id,
                observation_date=snapshot_ts,
                requested_date_range=ctx.date_range,
                source_url=overpass_url,
                local_file_path=str(dl.file_path) if dl.file_path else None,
                file_format="json",
                file_size_bytes=dl.file_size_bytes,
                sha256_checksum=dl.sha256_checksum,
                spatial_resolution="vector (variable)",
                temporal_resolution="live crowd-sourced snapshot (osm3s.timestamp_osm_base)",
                coordinate_reference_system="EPSG:4326",
                processing_level="raw Overpass JSON (full out geom geometries)",
                dataset_version=snapshot_ts or "OSM live snapshot",
                download_status=dl.status,
                validation_status=dl.validation_status,
                error_message=dl.error_message,
                license_attribution=src_cfg.get("license_attribution"),
                extra={
                    "query_parameters": {
                        "bbox_lon_lat": list(bbox),
                        "feature_groups": feature_groups,
                        "timeout_seconds": timeout_seconds,
                        "output_mode": "out geom",
                    },
                    "snapshot_timestamp": snapshot_ts,
                    "temporal_context": (
                        "Overpass API returns a live snapshot at osm3s.timestamp_osm_base; "
                        "requested_date_range is preserved solely as request context and does not "
                        "imply historical OSM state."
                    ),
                    "element_counts": details.get("element_counts", {}),
                    "geometry_counts": details.get("geometry_counts", {}),
                    "skipped_elements": details.get("skipped_elements", {}),
                    "validation_limitations": validation_limitations,
                    "limitations": [
                        "Crowdsourced OSM coverage is not uniform across all wards.",
                        "Overpass returns a live database snapshot rather than historical time-series observations.",
                        *validation_limitations,
                    ],
                },
            )
        ]
