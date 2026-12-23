"""Phase 4 HDFS integration for verified analytical geospatial outputs."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from config.loader import get_geospatial_settings, get_hdfs_settings
from config.logging_config import setup_logging
from geospatial.gates import ActivationGateResult, check_real_data_activation
from ingestion.metadata import MetadataStore
from processing.hdfs_client import HDFSClient


def publish_analytical_outputs_to_hdfs(
    local_outputs: dict[str, str | Path],
    city_id: str,
    zone_category: str = "geospatial_processed",
    gate_result: ActivationGateResult | None = None,
    metadata_store: MetadataStore | None = None,
    city_config: dict[str, Any] | None = None,
    hdfs_client: HDFSClient | None = None,
    overwrite: bool = False,
    logger: logging.Logger | None = None,
) -> dict[str, Any]:
    """Upload verified real analytical outputs to HDFS `processed/` zones.

    Refuses to upload if the real-data activation gate is not `ready`, ensuring
    synthetic test outputs are never pushed into real HDFS project zones.
    """
    log = logger or setup_logging("urban_heat_intelligence.geospatial_hdfs")
    gate = gate_result or check_real_data_activation(
        city_id=city_id,
        metadata_store=metadata_store,
        city_config=city_config,
    )
    if not gate.ready:
        log.warning(
            "Blocked Phase 4 HDFS publish for '%s': %s",
            city_id,
            "; ".join(gate.blockers),
        )
        return {
            "status": gate.status,
            "published_count": 0,
            "blockers": gate.blockers,
            "uploads": [],
        }

    geo_cfg = get_geospatial_settings()
    hdfs_cfg = get_hdfs_settings()
    zone_dir = str(
        geo_cfg.get("hdfs_zones", {}).get(
            zone_category, "/user/urban_heat_intelligence/processed/geospatial"
        )
    ).rstrip("/")
    client = hdfs_client or HDFSClient(hdfs_config=hdfs_cfg, logger=log)

    uploads: list[dict[str, Any]] = []
    for label, local_path in local_outputs.items():
        src = Path(local_path)
        target_hdfs = f"{zone_dir}/{city_id}/{src.name}"
        res = client.upload_file(local_path=src, hdfs_path=target_hdfs, overwrite=overwrite)
        uploads.append(
            {
                "label": label,
                "local_path": str(src),
                "hdfs_path": res.path,
                "success": res.success,
                "status": res.status,
                "message": res.message,
            }
        )

    all_ok = all(item["success"] for item in uploads) if uploads else False
    return {
        "status": "published" if all_ok else "partial_or_failed",
        "published_count": sum(1 for item in uploads if item["success"]),
        "uploads": uploads,
    }
