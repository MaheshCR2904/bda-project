"""Gated Phase 6 Cooling Priority Ranking & Intervention Planning orchestrator."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from analytics.cooling_priority import compute_cooling_priority_score
from analytics.cooling_recommendations import generate_cooling_recommendations
from analytics.phase5_pipeline import _find_phase4_spatial_layer, _load_tabular_layer, load_persisted_phase5_results
from config.loader import (
    get_city_config,
    get_cooling_priority_settings,
    get_geospatial_settings,
    get_settings,
    resolve_project_path,
)
from config.logging_config import setup_logging
from geospatial.gates import check_real_data_activation
from geospatial.hdfs_sync import publish_analytical_outputs_to_hdfs
from ingestion.metadata import MetadataStore


def load_persisted_cooling_priority_results(
    city_id: str,
    processed_dir: Path | None = None,
) -> dict[str, Any]:
    """Read persisted Phase 6 cooling priority & recommendation JSON reports (read-only)."""
    base_dir = processed_dir or resolve_project_path("data/processed")
    city_dir = base_dir / city_id.lower()
    priority_path = city_dir / f"{city_id.lower()}_cooling_priority_report.json"
    recs_path = city_dir / f"{city_id.lower()}_cooling_recommendations.json"

    priority_data = (
        json.loads(priority_path.read_text(encoding="utf-8"))
        if priority_path.is_file()
        else None
    )
    recs_data = (
        json.loads(recs_path.read_text(encoding="utf-8"))
        if recs_path.is_file()
        else None
    )
    return {
        "priority_report": priority_data,
        "recommendations_report": recs_data,
        "priority_available": priority_data is not None,
        "recommendations_available": recs_data is not None,
    }


def _collect_source_provenance(
    metadata_store: MetadataStore,
    city_id: str,
    required_sources: Sequence[str],
) -> tuple[dict[str, str | None], dict[str, str | None]]:
    """Collect validated Phase 2 dataset identifiers and SHA-256 checksums."""
    records = metadata_store.list_all(city=city_id)
    dataset_ids: dict[str, str | None] = {}
    checksums: dict[str, str | None] = {}
    for src in required_sources:
        match = next(
            (
                r
                for r in records
                if r.dataset_source == src
                and r.validation_status == "validated"
                and r.download_status in {"downloaded", "skipped"}
            ),
            None,
        )
        dataset_ids[src] = match.dataset_name if match else None
        checksums[src] = match.sha256_checksum if match else None
    return dataset_ids, checksums


def run_phase6_cooling_priority(
    city_id: str | None = None,
    required_sources: Sequence[str] = ("landsat", "modis", "worldpop", "openstreetmap"),
    metadata_store: MetadataStore | None = None,
    city_config: dict[str, Any] | None = None,
    phase4_layer_path: Path | None = None,
    output_dir: Path | None = None,
    lst_sensor: str = "landsat_c2l2",
    publish_to_hdfs: bool = False,
) -> dict[str, Any]:
    """Execute Phase 6 Cooling Priority Ranking ONLY when all real-data gates pass.

    Requires verified boundaries, validated Phase 2 datasets with SHA-256 metadata,
    geospatial dependencies, real Phase 4 spatial layer, and real completed Phase 5
    exposure + HII reports. Never calculates or persists synthetic rankings.
    """
    logger = setup_logging("urban_heat_intelligence.phase6")
    settings = get_settings()
    city_cfg = city_config or get_city_config(city_id=city_id)
    resolved_city = str(city_cfg.get("id", city_id or "unknown")).lower()

    store = metadata_store or MetadataStore(
        resolve_project_path(
            settings.get("ingestion", {}).get("metadata_dir", "data/raw/metadata")
        )
    )
    gate = check_real_data_activation(
        city_id=resolved_city,
        required_sources=required_sources,
        metadata_store=store,
        city_config=city_cfg,
        require_geospatial_libs=True,
    )

    work_dir = (
        Path(output_dir)
        if output_dir
        else resolve_project_path("data/processed") / resolved_city
    )
    resolved_layer = phase4_layer_path or _find_phase4_spatial_layer(work_dir, resolved_city)
    phase5_persisted = load_persisted_phase5_results(
        city_id=resolved_city,
        processed_dir=work_dir.parent if output_dir else resolve_project_path("data/processed"),
    )

    blockers = list(gate.blockers)
    recommendations = list(gate.recommendations)

    if resolved_layer is None or not Path(resolved_layer).is_file():
        blockers.append(
            f"Real Phase 4 spatial grid output is unavailable for city '{resolved_city}'."
        )
        recommendations.append("Execute Phase 4 geospatial integration on real validated datasets.")

    if not phase5_persisted["exposure_available"] or not phase5_persisted["inequality_available"]:
        blockers.append(
            f"Real Phase 5 exposure and Heat Inequality Index outputs are unavailable for city '{resolved_city}'."
        )
        recommendations.append("Execute Phase 5 inequality analytics on real Phase 4 outputs.")
    else:
        hii_status = phase5_persisted["inequality_report"].get("status")
        exp_status = phase5_persisted["exposure_report"].get("status")
        if hii_status != "completed" or exp_status != "completed":
            blockers.append(
                f"Phase 5 outputs are not in completed state (exposure={exp_status}, hii={hii_status})."
            )
            recommendations.append("Resolve Phase 5 data completeness before Phase 6 ranking.")

    if not gate.ready or blockers:
        status = gate.status if not gate.ready else "blocked"
        logger.warning(
            "Phase 6 execution %s for '%s': %s",
            status,
            resolved_city,
            "; ".join(blockers),
        )
        return {
            "status": status,
            "city": resolved_city,
            "results_available": False,
            "blockers": blockers,
            "recommendations": recommendations,
            "validated_sources": gate.validated_sources,
            "dependency_status": gate.dependency_status,
        }

    work_dir.mkdir(parents=True, exist_ok=True)
    cps_cfg = get_cooling_priority_settings()
    geo_cfg = get_geospatial_settings()
    hii_report = phase5_persisted["inequality_report"]
    df = _load_tabular_layer(Path(resolved_layer))

    lst_col = "landsat_lst_mean" if lst_sensor == "landsat_c2l2" else "modis_lst_mean"
    resolution_m = (
        geo_cfg.get("landsat_lst", {}).get("native_resolution_m", 30)
        if lst_sensor == "landsat_c2l2"
        else geo_cfg.get("modis_lst", {}).get("native_resolution_m", 1000)
    )

    priority_result = compute_cooling_priority_score(
        df=df,
        hii_report=hii_report,
        lst_col=lst_col,
        pop_col="population_sum",
        ndvi_col="ndvi_mean",
        building_col="building_footprint_ratio",
        hii_col="hii_score",
        zone_id_col="zone_id",
        area_col="cell_area_m2",
        lst_sensor=lst_sensor,
        weights=cps_cfg.get("weights"),
        thresholds=cps_cfg.get("thresholds"),
        normalization=str(cps_cfg.get("normalization", "min_max")),
        scale_max=float(cps_cfg.get("scale_max", 100.0)),
        min_valid_zones=int(cps_cfg.get("min_valid_zones", 2)),
        min_completeness_ratio=float(cps_cfg.get("min_completeness_ratio", 0.5)),
    )

    rec_cfg = cps_cfg.get("recommendation_thresholds", {})
    recs_result = generate_cooling_recommendations(
        priority_result=priority_result,
        high_threshold=float(rec_cfg.get("high_component_norm", 0.60)),
        critical_threshold=float(rec_cfg.get("critical_component_norm", 0.75)),
    )

    dataset_ids, checksums = _collect_source_provenance(
        metadata_store=store,
        city_id=resolved_city,
        required_sources=required_sources,
    )
    provenance = {
        "city": resolved_city,
        "source_dataset_identifiers": dataset_ids,
        "dataset_checksums": checksums,
        "processing_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "storage_crs": geo_cfg.get("storage_crs", "EPSG:4326"),
        "metric_crs": city_cfg.get("geography", {}).get("utm_zone_crs"),
        "lst_sensor": lst_sensor,
        "native_resolution_m": resolution_m,
        "methodology_version": cps_cfg.get("methodology_version", "1.0"),
        "scoring_weights": priority_result["methodology"]["weights"],
        "normalization_method": priority_result["methodology"]["normalization_method"],
        "completeness": priority_result["completeness"],
        "software_version": settings.get("project", {}).get("version", "0.6.0"),
    }
    priority_result["provenance"] = provenance
    recs_result["provenance"] = provenance

    priority_out = work_dir / f"{resolved_city}_cooling_priority_report.json"
    recs_out = work_dir / f"{resolved_city}_cooling_recommendations.json"
    priority_out.write_text(json.dumps(priority_result, indent=2), encoding="utf-8")
    recs_out.write_text(json.dumps(recs_result, indent=2), encoding="utf-8")

    exported = {
        "cooling_priority_report": str(priority_out),
        "cooling_recommendations_report": str(recs_out),
    }

    hdfs_result = None
    if publish_to_hdfs and priority_result["status"] == "completed":
        hdfs_result = publish_analytical_outputs_to_hdfs(
            local_outputs=exported,
            city_id=resolved_city,
            zone_category="cooling_priority_processed",
            gate_result=gate,
            city_config=city_cfg,
            logger=logger,
        )

    return {
        "status": priority_result["status"],
        "city": resolved_city,
        "results_available": priority_result["status"] == "completed",
        "recommendation_status": recs_result["status"],
        "exported_files": exported,
        "hdfs_publish": hdfs_result,
    }
