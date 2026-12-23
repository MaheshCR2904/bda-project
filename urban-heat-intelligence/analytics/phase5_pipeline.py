"""Guarded Phase 5 environmental exposure & Heat Inequality Index orchestrator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from analytics.exposure import compute_population_exposure
from analytics.inequality import compute_heat_inequality_index
from config.loader import (
    get_analytics_settings,
    get_city_config,
    get_geospatial_settings,
    resolve_project_path,
)
from config.logging_config import setup_logging
from geospatial.gates import check_real_data_activation
from geospatial.hdfs_sync import publish_analytical_outputs_to_hdfs
from geospatial.population import extract_worldpop_zone_population
from ingestion.metadata import MetadataStore


def _find_phase4_spatial_layer(processed_city_dir: Path, city_id: str) -> Path | None:
    """Locate a persisted Phase 4 integrated spatial layer if one exists."""
    for ext in ("parquet", "csv", "geojson"):
        candidate = processed_city_dir / f"{city_id}_spatial_grid.{ext}"
        if candidate.is_file():
            return candidate
    return None


def _load_tabular_layer(layer_path: Path) -> pd.DataFrame:
    ext = layer_path.suffix.lower()
    if ext == ".parquet":
        return pd.read_parquet(layer_path)
    if ext == ".csv":
        return pd.read_csv(layer_path)
    if ext == ".geojson":
        import geopandas as gpd

        gdf = gpd.read_file(layer_path)
        return pd.DataFrame(gdf.drop(columns=["geometry"]))
    raise ValueError(f"Unsupported Phase 4 layer format: {layer_path}")


def load_persisted_phase5_results(
    city_id: str,
    processed_dir: Path | None = None,
) -> dict[str, Any]:
    """Read persisted Phase 5 exposure & inequality reports if present (read-only)."""
    base_dir = processed_dir or resolve_project_path("data/processed")
    city_dir = base_dir / city_id.lower()
    exposure_path = city_dir / f"{city_id.lower()}_exposure_report.json"
    inequality_path = city_dir / f"{city_id.lower()}_inequality_report.json"

    exposure_data = (
        json.loads(exposure_path.read_text(encoding="utf-8"))
        if exposure_path.is_file()
        else None
    )
    inequality_data = (
        json.loads(inequality_path.read_text(encoding="utf-8"))
        if inequality_path.is_file()
        else None
    )
    return {
        "exposure_report": exposure_data,
        "inequality_report": inequality_data,
        "exposure_available": exposure_data is not None,
        "inequality_available": inequality_data is not None,
    }


def run_phase5_inequality_analytics(
    city_id: str | None = None,
    required_sources: Sequence[str] = ("landsat", "modis", "worldpop", "openstreetmap"),
    metadata_store: MetadataStore | None = None,
    city_config: dict[str, Any] | None = None,
    worldpop_raster: Path | None = None,
    phase4_layer_path: Path | None = None,
    output_dir: Path | None = None,
    lst_sensor: str = "landsat_c2l2",
    publish_to_hdfs: bool = False,
) -> dict[str, Any]:
    """Run Phase 5 population exposure & Heat Inequality Index strictly on real validated data.

    Blocks execution (`status="blocked"` or `"unavailable"`) if verified boundaries,
    validated Phase 2 datasets (including WorldPop), geospatial libraries, or real
    Phase 4 outputs are absent. Never generates synthetic scores.
    """
    logger = setup_logging("urban_heat_intelligence.phase5")
    city_cfg = city_config or get_city_config(city_id=city_id)
    resolved_city = str(city_cfg.get("id", city_id or "unknown")).lower()

    gate = check_real_data_activation(
        city_id=resolved_city,
        required_sources=required_sources,
        metadata_store=metadata_store,
        city_config=city_cfg,
        require_geospatial_libs=True,
    )

    work_dir = (
        Path(output_dir)
        if output_dir
        else resolve_project_path("data/processed") / resolved_city
    )
    resolved_layer = phase4_layer_path or _find_phase4_spatial_layer(work_dir, resolved_city)

    blockers = list(gate.blockers)
    recommendations = list(gate.recommendations)
    if resolved_layer is None or not Path(resolved_layer).is_file():
        blockers.append(
            f"No real Phase 4 spatial grid output found for city '{resolved_city}'."
        )
        recommendations.append(
            "Run Phase 4 geospatial integration (`run_phase4_geospatial_analytics`) on validated datasets first."
        )

    if not gate.ready or resolved_layer is None or not Path(resolved_layer).is_file():
        status = gate.status if not gate.ready else "blocked"
        logger.warning(
            "Phase 5 execution %s for '%s': %s",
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
    analytics_cfg = get_analytics_settings()
    exposure_cfg = analytics_cfg.get("exposure", {})
    hii_cfg = analytics_cfg.get("heat_inequality_index", {})

    layer_path = Path(resolved_layer)
    if worldpop_raster is not None:
        import geopandas as gpd

        if layer_path.suffix.lower() != ".geojson":
            geojson_candidate = layer_path.with_suffix(".geojson")
            if not geojson_candidate.is_file():
                raise ValueError(
                    "WorldPop raster extraction requires a GeoJSON geometry layer."
                )
            layer_path = geojson_candidate
        zones_gdf = gpd.read_file(layer_path)
        pop_rows = extract_worldpop_zone_population(
            population_raster=worldpop_raster,
            zones_gdf=zones_gdf,
            zone_id_col="zone_id",
            area_col="cell_area_m2",
        )
        pop_df = pd.DataFrame(pop_rows)
        base_df = pd.DataFrame(zones_gdf.drop(columns=["geometry"]))
        for col in pop_df.columns:
            if col != "zone_id" and col in base_df.columns:
                base_df = base_df.drop(columns=[col])
        df = base_df.merge(pop_df, on="zone_id", how="left")
    else:
        df = _load_tabular_layer(layer_path)

    lst_col = (
        "landsat_lst_mean"
        if lst_sensor == "landsat_c2l2"
        else "modis_lst_mean"
    )
    min_comp = float(exposure_cfg.get("min_completeness_ratio", 0.5))
    band_edges = tuple(exposure_cfg.get("temperature_band_edges_c", [25.0, 30.0, 35.0, 40.0]))

    exposure_report = compute_population_exposure(
        df=df,
        lst_col=lst_col,
        pop_col="population_sum",
        zone_id_col="zone_id",
        lst_sensor=lst_sensor,
        band_edges_c=band_edges,
        min_completeness_ratio=min_comp,
    )

    inequality_report = compute_heat_inequality_index(
        df=df,
        lst_col=lst_col,
        pop_col="population_sum",
        ndvi_col="ndvi_mean",
        area_col="cell_area_m2",
        building_col="building_footprint_ratio",
        green_col="green_space_ratio",
        zone_id_col="zone_id",
        lst_sensor=lst_sensor,
        weights=hii_cfg.get("weights"),
        min_valid_zones=int(hii_cfg.get("min_valid_zones", 2)),
        min_completeness_ratio=min_comp,
    )

    exposure_out = work_dir / f"{resolved_city}_exposure_report.json"
    inequality_out = work_dir / f"{resolved_city}_inequality_report.json"
    exposure_out.write_text(json.dumps(exposure_report, indent=2), encoding="utf-8")
    inequality_out.write_text(json.dumps(inequality_report, indent=2), encoding="utf-8")

    exported = {
        "exposure_report": str(exposure_out),
        "inequality_report": str(inequality_out),
    }

    hdfs_result = None
    if publish_to_hdfs:
        hdfs_result = publish_analytical_outputs_to_hdfs(
            local_outputs=exported,
            city_id=resolved_city,
            zone_category="inequality_processed",
            gate_result=gate,
            city_config=city_cfg,
            logger=logger,
        )

    overall_status = (
        "completed"
        if exposure_report["status"] == "completed" and inequality_report["status"] == "completed"
        else "insufficient_data"
    )
    return {
        "status": overall_status,
        "city": resolved_city,
        "results_available": True,
        "exposure_status": exposure_report["status"],
        "inequality_status": inequality_report["status"],
        "exported_files": exported,
        "hdfs_publish": hdfs_result,
    }
