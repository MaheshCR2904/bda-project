"""OpenStreetMap Overpass API source adapter."""

from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ingestion.base import (
    BaseSourceAdapter,
    IngestionContext,
    SourceCheckResult,
    extract_verified_bbox,
)
from ingestion.schemas.dataset_metadata import DatasetMetadata
from ingestion.validators import (
    compute_sha256,
    validate_osm_overpass_file,
)


class OpenStreetMapSourceAdapter(BaseSourceAdapter):
    """Acquires urban form vector features via the OpenStreetMap Overpass API.

    Feature groups:
    - buildings (`building`)
    - roads (`highway`)
    - landuse (`landuse`)
    - green_spaces (`leisure=park|garden|recreation_ground`, `landuse=forest|grass`, `natural=wood`)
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

    @staticmethod
    def build_tile_bboxes(
        bbox: tuple[float, float, float, float],
        rows: int,
        cols: int,
    ) -> list[tuple[int, int, tuple[float, float, float, float]]]:
        """Partition `(min_lon, min_lat, max_lon, max_lat)` into `(row, col, tile_bbox)`."""
        rows = max(1, int(rows))
        cols = max(1, int(cols))
        min_lon, min_lat, max_lon, max_lat = bbox
        lon_step = (max_lon - min_lon) / cols
        lat_step = (max_lat - min_lat) / rows
        tiles: list[tuple[int, int, tuple[float, float, float, float]]] = []
        for r in range(rows):
            t_min_lat = min_lat + r * lat_step
            t_max_lat = max_lat if r == rows - 1 else min_lat + (r + 1) * lat_step
            for c in range(cols):
                t_min_lon = min_lon + c * lon_step
                t_max_lon = max_lon if c == cols - 1 else min_lon + (c + 1) * lon_step
                tiles.append((r, c, (t_min_lon, t_min_lat, t_max_lon, t_max_lat)))
        return tiles

    @staticmethod
    def _has_overpass_remark_error(payload: dict[str, Any]) -> str | None:
        remark = payload.get("remark")
        if isinstance(remark, str) and any(
            kw in remark.lower()
            for kw in ("runtime error", "timed out", "out of memory", "error:")
        ):
            return remark
        return None

    @staticmethod
    def _quarantine_file(file_path: Path) -> Path | None:
        if not file_path.exists():
            return None
        quarantine_dir = file_path.parent / "quarantine"
        quarantine_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dest = quarantine_dir / f"{file_path.stem}.{stamp}{file_path.suffix}"
        shutil.move(str(file_path), str(dest))
        return dest

    def _fetch_tile_with_subdivision(
        self,
        ctx: IngestionContext,
        overpass_url: str,
        tiles_dir: Path,
        group: str,
        tile_label: str,
        tile_bbox: tuple[float, float, float, float],
        timeout_seconds: int,
        max_response_bytes: int,
        rate_limit: float,
        depth: int,
        max_depth: int,
        fallback_urls: list[str] | None = None,
    ) -> list[Path]:
        """Download a feature-group tile, subdividing 2x2 if Overpass hits size/timeout limits."""
        tile_file = tiles_dir / f"{ctx.city_id}_{group}_{tile_label}.json"

        # Reuse cached validated tile on resume so Overpass is never hammered twice.
        if tile_file.is_file():
            try:
                existing = json.loads(tile_file.read_text(encoding="utf-8"))
                if (
                    isinstance(existing, dict)
                    and isinstance(existing.get("elements"), list)
                    and self._has_overpass_remark_error(existing) is None
                ):
                    ctx.logger.info("Reusing cached valid OSM tile: %s", tile_file.name)
                    return [tile_file]
            except Exception:
                self._quarantine_file(tile_file)

        # If a prior run already subdivided this tile, resume directly into its 2x2 sub-tiles.
        if depth < max_depth and any(tiles_dir.glob(f"{ctx.city_id}_{group}_{tile_label}_q*.json")):
            ctx.logger.info(
                "Detected existing sub-tiles for %s_%s; resuming directly at depth=%d/%d.",
                group,
                tile_label,
                depth + 1,
                max_depth,
            )
            sub_paths: list[Path] = []
            for r, c, sub_bbox in self.build_tile_bboxes(tile_bbox, rows=2, cols=2):
                sub_paths.extend(
                    self._fetch_tile_with_subdivision(
                        ctx=ctx,
                        overpass_url=overpass_url,
                        tiles_dir=tiles_dir,
                        group=group,
                        tile_label=f"{tile_label}_q{r}{c}",
                        tile_bbox=sub_bbox,
                        timeout_seconds=timeout_seconds,
                        max_response_bytes=max_response_bytes,
                        rate_limit=rate_limit,
                        depth=depth + 1,
                        max_depth=max_depth,
                        fallback_urls=fallback_urls,
                    )
                )
            return sub_paths

        query = self.build_overpass_query(
            bbox=tile_bbox,
            feature_groups=[group],
            timeout_seconds=timeout_seconds,
            max_response_bytes=max_response_bytes,
        )
        candidate_urls = [overpass_url] + [
            u for u in (fallback_urls or []) if u and u != overpass_url
        ]
        dl = None
        remark_err: str | None = None
        for idx, endpoint in enumerate(candidate_urls):
            if idx > 0:
                ctx.logger.warning(
                    "Falling back to alternate Overpass endpoint %s for %s_%s.",
                    endpoint,
                    group,
                    tile_label,
                )
            dl = ctx.downloader.download(
                url=endpoint,
                dest_dir=tiles_dir,
                filename=tile_file.name,
                expected_format="json",
                method="POST",
                data={"data": query},
                overwrite=True,
                min_interval_seconds=rate_limit,
                max_file_size_bytes=max_response_bytes,
            )
            remark_err = None
            if dl.status == "downloaded" and dl.file_path is not None:
                try:
                    payload = json.loads(dl.file_path.read_text(encoding="utf-8"))
                    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
                        remark_err = "Tile JSON missing elements array."
                    else:
                        remark_err = self._has_overpass_remark_error(payload)
                except Exception as exc:
                    remark_err = f"Failed to parse tile JSON: {exc}"

                if remark_err is None:
                    return [dl.file_path]

                # Quarantine defective tile rather than trusting truncated Overpass output.
                self._quarantine_file(dl.file_path)

        err_reason = remark_err or (dl.error_message if dl else None) or "Tile download failed."
        if depth < max_depth:
            ctx.logger.warning(
                "OSM tile %s_%s failed (%s); subdividing into 2x2 sub-tiles (depth=%d/%d).",
                group,
                tile_label,
                err_reason,
                depth + 1,
                max_depth,
            )
            time.sleep(min(rate_limit, 3.0))
            sub_paths: list[Path] = []
            for r, c, sub_bbox in self.build_tile_bboxes(tile_bbox, rows=2, cols=2):
                sub_paths.extend(
                    self._fetch_tile_with_subdivision(
                        ctx=ctx,
                        overpass_url=overpass_url,
                        tiles_dir=tiles_dir,
                        group=group,
                        tile_label=f"{tile_label}_q{r}{c}",
                        tile_bbox=sub_bbox,
                        timeout_seconds=timeout_seconds,
                        max_response_bytes=max_response_bytes,
                        rate_limit=rate_limit,
                        depth=depth + 1,
                        max_depth=max_depth,
                        fallback_urls=fallback_urls,
                    )
                )
            return sub_paths

        raise RuntimeError(f"OSM tile {group}_{tile_label} failed permanently: {err_reason}")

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
        tiled_mode = bool(src_cfg.get("tiled_mode", False))
        tile_grid_cfg = dict(src_cfg.get("tile_grid", {}))
        planned_tiles = (
            sum(
                int(tile_grid_cfg.get(grp, [1, 1])[0])
                * int(tile_grid_cfg.get(grp, [1, 1])[1])
                for grp in feature_groups
            )
            if tiled_mode
            else 1
        )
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
            "tiled_mode": tiled_mode,
            "planned_tile_requests": planned_tiles,
            "bbox": list(bbox) if bbox else None,
            "overpass_query": query,
        }

    def _build_metadata_record(
        self,
        ctx: IngestionContext,
        overpass_url: str,
        bbox: tuple[float, float, float, float],
        feature_groups: list[str],
        timeout_seconds: int,
        download_status: str,
        validation_status: str,
        file_path: Path | None,
        file_size_bytes: int | None,
        sha256_checksum: str | None,
        error_message: str | None,
        details: dict[str, Any],
        extra_overrides: dict[str, Any] | None = None,
    ) -> DatasetMetadata:
        src_cfg = ctx.source_config(self.source_name)
        snapshot_ts = details.get("snapshot_timestamp")
        validation_limitations = list(details.get("validation_limitations", []))
        extra_payload: dict[str, Any] = {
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
        }
        if extra_overrides:
            extra_payload.update(extra_overrides)

        return DatasetMetadata(
            dataset_name=f"osm_{ctx.city_id}_urban_features",
            dataset_source=self.source_name,
            dataset_category=self.dataset_category,
            product_identifier="overpass_urban_context",
            city=ctx.city_id,
            observation_date=snapshot_ts,
            requested_date_range=ctx.date_range,
            source_url=overpass_url,
            local_file_path=str(file_path) if file_path else None,
            file_format="json",
            file_size_bytes=file_size_bytes,
            sha256_checksum=sha256_checksum,
            spatial_resolution="vector (variable)",
            temporal_resolution="live crowd-sourced snapshot (osm3s.timestamp_osm_base)",
            coordinate_reference_system="EPSG:4326",
            processing_level="raw Overpass JSON (full out geom geometries)",
            dataset_version=snapshot_ts or "OSM live snapshot",
            download_status=download_status,
            validation_status=validation_status,
            error_message=error_message,
            license_attribution=src_cfg.get("license_attribution"),
            extra=extra_payload,
        )

    def _execute_tiled_download(self, ctx: IngestionContext) -> list[DatasetMetadata]:
        src_cfg = ctx.source_config(self.source_name)
        bbox = extract_verified_bbox(ctx.city_config)
        assert bbox is not None

        overpass_url = str(
            src_cfg.get("overpass_url", "https://overpass-api.de/api/interpreter")
        )
        fallback_urls = [str(u) for u in src_cfg.get("fallback_overpass_urls", []) if u]
        feature_groups = list(
            src_cfg.get(
                "feature_groups",
                ["buildings", "roads", "landuse", "green_spaces", "water_bodies"],
            )
        )
        timeout_seconds = int(src_cfg.get("timeout_seconds", 60))
        max_resp_bytes = int(src_cfg.get("max_response_bytes", 52428800))
        max_merged_bytes = int(src_cfg.get("max_merged_file_size_bytes", 2147483648))
        max_split_depth = int(src_cfg.get("max_tile_split_depth", 2))
        tile_grid_cfg = dict(src_cfg.get("tile_grid", {}))
        rate_limit = float(
            ctx.ingestion_config.get("rate_limits", {}).get("overpass_min_interval_seconds", 5.0)
        )

        dest_dir = ctx.raw_dir_for(self.source_name)
        target_path = dest_dir / f"osm_{ctx.city_id}_urban_features.json"

        # Duplicate prevention: reuse already-validated merged local dataset.
        if target_path.is_file():
            existing_val = validate_osm_overpass_file(target_path)
            if existing_val.is_valid:
                sha = compute_sha256(target_path)
                return [
                    self._build_metadata_record(
                        ctx=ctx,
                        overpass_url=overpass_url,
                        bbox=bbox,
                        feature_groups=feature_groups,
                        timeout_seconds=timeout_seconds,
                        download_status="skipped",
                        validation_status="validated",
                        file_path=target_path,
                        file_size_bytes=target_path.stat().st_size,
                        sha256_checksum=sha,
                        error_message=None,
                        details=existing_val.details,
                        extra_overrides={"tiled_merge": {"reused_validated_file": True}},
                    )
                ]
            self._quarantine_file(target_path)

        tiles_dir = dest_dir / "tiles"
        tiles_dir.mkdir(parents=True, exist_ok=True)
        fetched_tile_files: list[Path] = []
        group_tile_counts: dict[str, int] = {}

        try:
            for grp in feature_groups:
                grid_dims = tile_grid_cfg.get(grp, [1, 1])
                rows = int(grid_dims[0]) if len(grid_dims) >= 2 else 1
                cols = int(grid_dims[1]) if len(grid_dims) >= 2 else 1
                grp_files: list[Path] = []
                for r, c, t_bbox in self.build_tile_bboxes(bbox, rows=rows, cols=cols):
                    grp_files.extend(
                        self._fetch_tile_with_subdivision(
                            ctx=ctx,
                            overpass_url=overpass_url,
                            tiles_dir=tiles_dir,
                            group=grp,
                            tile_label=f"r{r}_c{c}",
                            tile_bbox=t_bbox,
                            timeout_seconds=timeout_seconds,
                            max_response_bytes=max_resp_bytes,
                            rate_limit=rate_limit,
                            depth=0,
                            max_depth=max_split_depth,
                            fallback_urls=fallback_urls,
                        )
                    )
                group_tile_counts[grp] = len(grp_files)
                fetched_tile_files.extend(grp_files)
        except RuntimeError as exc:
            return [
                self._build_metadata_record(
                    ctx=ctx,
                    overpass_url=overpass_url,
                    bbox=bbox,
                    feature_groups=feature_groups,
                    timeout_seconds=timeout_seconds,
                    download_status="failed",
                    validation_status="not_run",
                    file_path=None,
                    file_size_bytes=None,
                    sha256_checksum=None,
                    error_message=str(exc),
                    details={},
                    extra_overrides={"group_tile_counts": group_tile_counts},
                )
            ]

        # Stream-merge and deduplicate elements by (type, id) across tiles to keep memory bounded.
        seen_keys: set[tuple[str, int]] = set()
        tile_timestamps: list[str] = []
        raw_element_total = 0

        for tf in fetched_tile_files:
            with tf.open("r", encoding="utf-8") as tf_fh:
                data = json.load(tf_fh)
            ts = data.get("osm3s", {}).get("timestamp_osm_base")
            if isinstance(ts, str) and ts.strip():
                tile_timestamps.append(ts.strip())
            del data

        latest_ts = max(tile_timestamps) if tile_timestamps else None
        header_meta = {
            "version": 0.6,
            "generator": "UrbanHeatIntelligence Tiled Overpass Merger",
            "osm3s": {
                **({"timestamp_osm_base": latest_ts} if latest_ts else {}),
                "copyright": "The data included in this document is from www.openstreetmap.org. OpenStreetMap contributors (ODbL 1.0).",
            },
        }
        # Prefix ends cleanly at `"elements": [\n` so each element can stream one-per-line.
        header_prefix = json.dumps(header_meta)[:-1] + ', "elements": [\n'

        part_path = target_path.with_suffix(".json.part")
        with part_path.open("w", encoding="utf-8") as out_fh:
            out_fh.write(header_prefix)
            first_written = True
            for tf in fetched_tile_files:
                with tf.open("r", encoding="utf-8") as tf_fh:
                    data = json.load(tf_fh)
                for elem in data.get("elements", []):
                    raw_element_total += 1
                    etype = elem.get("type")
                    eid = elem.get("id")
                    if (
                        etype in {"node", "way", "relation"}
                        and isinstance(eid, int)
                        and not isinstance(eid, bool)
                    ):
                        key = (etype, eid)
                        if key in seen_keys:
                            continue
                        seen_keys.add(key)
                        if not first_written:
                            out_fh.write(",\n")
                        else:
                            first_written = False
                        out_fh.write(json.dumps(elem, separators=(",", ":")))
                del data
            out_fh.write("\n]}\n")

        dedup_count = len(seen_keys)

        merged_size = part_path.stat().st_size
        if merged_size > max_merged_bytes:
            self._quarantine_file(part_path)
            return [
                self._build_metadata_record(
                    ctx=ctx,
                    overpass_url=overpass_url,
                    bbox=bbox,
                    feature_groups=feature_groups,
                    timeout_seconds=timeout_seconds,
                    download_status="failed",
                    validation_status="failed",
                    file_path=None,
                    file_size_bytes=merged_size,
                    sha256_checksum=None,
                    error_message=(
                        f"Merged OSM file ({merged_size} bytes) exceeds max_merged_file_size_bytes ({max_merged_bytes})."
                    ),
                    details={},
                )
            ]

        validation = validate_osm_overpass_file(part_path)
        if not validation.is_valid:
            q_path = self._quarantine_file(part_path)
            return [
                self._build_metadata_record(
                    ctx=ctx,
                    overpass_url=overpass_url,
                    bbox=bbox,
                    feature_groups=feature_groups,
                    timeout_seconds=timeout_seconds,
                    download_status="failed",
                    validation_status="failed",
                    file_path=None,
                    file_size_bytes=merged_size,
                    sha256_checksum=None,
                    error_message=f"{validation.reason} (quarantined={q_path})",
                    details=validation.details,
                )
            ]

        part_path.replace(target_path)
        sha = compute_sha256(target_path)
        return [
            self._build_metadata_record(
                ctx=ctx,
                overpass_url=overpass_url,
                bbox=bbox,
                feature_groups=feature_groups,
                timeout_seconds=timeout_seconds,
                download_status="downloaded",
                validation_status="validated",
                file_path=target_path,
                file_size_bytes=target_path.stat().st_size,
                sha256_checksum=sha,
                error_message=None,
                details=validation.details,
                extra_overrides={
                    "tiled_merge": {
                        "tile_file_count": len(fetched_tile_files),
                        "group_tile_counts": group_tile_counts,
                        "raw_elements_before_dedup": raw_element_total,
                        "unique_elements_after_dedup": dedup_count,
                        "earliest_tile_timestamp": min(tile_timestamps) if tile_timestamps else None,
                        "latest_tile_timestamp": latest_ts,
                    }
                },
            )
        ]

    def _execute_download(self, ctx: IngestionContext) -> list[DatasetMetadata]:
        src_cfg = ctx.source_config(self.source_name)
        if bool(src_cfg.get("tiled_mode", False)):
            return self._execute_tiled_download(ctx)

        bbox = extract_verified_bbox(ctx.city_config)
        assert bbox is not None

        overpass_url = str(
            src_cfg.get("overpass_url", "https://overpass-api.de/api/interpreter")
        )
        fallback_urls = [str(u) for u in src_cfg.get("fallback_overpass_urls", []) if u]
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
        return [
            self._build_metadata_record(
                ctx=ctx,
                overpass_url=overpass_url,
                bbox=bbox,
                feature_groups=feature_groups,
                timeout_seconds=timeout_seconds,
                download_status=dl.status,
                validation_status=dl.validation_status,
                file_path=dl.file_path,
                file_size_bytes=dl.file_size_bytes,
                sha256_checksum=dl.sha256_checksum,
                error_message=dl.error_message,
                details=details,
            )
        ]
