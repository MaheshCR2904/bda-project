"""Guarded Phase 4 geospatial & analytical orchestrator."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from analytics.hotspots import compute_getis_ord_gi_star
from config.loader import (
    get_analytics_settings,
    get_city_config,
    get_geospatial_settings,
    resolve_project_path,
)
from config.logging_config import setup_logging
from geospatial.crs import resolve_city_metric_crs
from geospatial.gates import check_real_data_activation
from geospatial.hdfs_sync import publish_analytical_outputs_to_hdfs
from geospatial.land_use import (
    compute_zone_land_use_metrics,
    osm_overpass_elements_to_geodataframe,
)
from geospatial.lst_processor import prepare_landsat_lst_raster, prepare_modis_lst_raster
from geospatial.ndvi_processor import process_ndvi_geotiff
from geospatial.raster_ops import compute_raster_zonal_stats
from geospatial.spatial_integration import (
    create_metric_grid,
    export_integrated_layer,
    integrate_spatial_layers,
)
from ingestion.metadata import MetadataStore


def run_phase4_geospatial_analytics(
    city_id: str | None = None,
    required_sources: Sequence[str] = ("landsat", "modis", "openstreetmap"),
    metadata_store: MetadataStore | None = None,
    city_config: dict[str, Any] | None = None,
    landsat_lst_raster: Path | None = None,
    landsat_red_sr_raster: Path | None = None,
    landsat_nir_sr_raster: Path | None = None,
    ndvi_is_scaled_reflectance: bool = True,
    modis_lst_raster: Path | None = None,
    osm_json_path: Path | None = None,
    output_dir: Path | None = None,
    publish_to_hdfs: bool = False,
) -> dict[str, Any]:
    """Execute Phase 4 spatial analytics ONLY when real-data activation gate passes.

    Explicitly blocks execution (`status="blocked"` or `"unavailable"`) when
    verified city boundaries, validated Phase 2 datasets, or geospatial dependencies
    are missing. Heat Inequality Index and Cooling Priority remain deferred.
    """
    logger = setup_logging("urban_heat_intelligence.analytics")
    city_cfg = city_config or get_city_config(city_id=city_id)
    resolved_city = str(city_cfg.get("id", city_id or "unknown")).lower()

    gate = check_real_data_activation(
        city_id=resolved_city,
        required_sources=required_sources,
        metadata_store=metadata_store,
        city_config=city_cfg,
        require_geospatial_libs=True,
    )
    if not gate.ready:
        logger.warning(
            "Phase 4 execution %s for city '%s': %s",
            gate.status,
            resolved_city,
            "; ".join(gate.blockers),
        )
        return {
            "status": gate.status,
            "city": resolved_city,
            "blockers": gate.blockers,
            "recommendations": gate.recommendations,
            "validated_sources": gate.validated_sources,
            "dependency_status": gate.dependency_status,
        }

    geo_cfg = get_geospatial_settings()
    analytics_cfg = get_analytics_settings()
    work_dir = Path(output_dir) if output_dir else resolve_project_path("data/processed") / resolved_city
    work_dir.mkdir(parents=True, exist_ok=True)

    import geopandas as gpd
    import json

    boundary_path = resolve_project_path(
        city_cfg["geography"]["administrative_boundary_source"]
    )
    boundary_gdf = gpd.read_file(boundary_path)
    metric_crs = resolve_city_metric_crs(city_cfg)

    cell_size_m = float(geo_cfg.get("grid", {}).get("cell_size_meters", 500.0))
    grid_gdf = create_metric_grid(
        boundary_gdf=boundary_gdf,
        metric_crs=metric_crs,
        cell_size_meters=cell_size_m,
    )

    landsat_stats = None
    if landsat_lst_raster is not None:
        ls_c_path = work_dir / f"{resolved_city}_landsat_lst_c.tif"
        prepare_landsat_lst_raster(landsat_lst_raster, ls_c_path)
        landsat_stats = compute_raster_zonal_stats(
            ls_c_path, grid_gdf, zone_id_col="zone_id", value_prefix="landsat_lst"
        )

    modis_stats = None
    if modis_lst_raster is not None:
        md_c_path = work_dir / f"{resolved_city}_modis_lst_c.tif"
        prepare_modis_lst_raster(modis_lst_raster, md_c_path)
        modis_stats = compute_raster_zonal_stats(
            md_c_path, grid_gdf, zone_id_col="zone_id", value_prefix="modis_lst"
        )

    ndvi_stats = None
    if landsat_red_sr_raster is not None and landsat_nir_sr_raster is not None:
        ndvi_path = work_dir / f"{resolved_city}_ndvi.tif"
        process_ndvi_geotiff(
            red_raster=landsat_red_sr_raster,
            nir_raster=landsat_nir_sr_raster,
            output_raster=ndvi_path,
            band_product_type="surface_reflectance",
            is_scaled_reflectance=ndvi_is_scaled_reflectance,
        )
        ndvi_stats = compute_raster_zonal_stats(
            ndvi_path,
            grid_gdf,
            zone_id_col="zone_id",
            value_prefix="ndvi",
            valid_min=-1.0,
            valid_max=1.0,
        )

    land_use_stats = None
    if osm_json_path is not None and Path(osm_json_path).is_file():
        osm_payload = json.loads(Path(osm_json_path).read_text(encoding="utf-8"))
        osm_gdf = osm_overpass_elements_to_geodataframe(osm_payload)
        land_use_stats = compute_zone_land_use_metrics(
            zones_gdf=grid_gdf,
            features_gdf=osm_gdf,
            metric_crs=metric_crs,
            zone_id_col="zone_id",
        )

    integrated = integrate_spatial_layers(
        zones_gdf=grid_gdf,
        landsat_stats=landsat_stats,
        modis_stats=modis_stats,
        ndvi_stats=ndvi_stats,
        land_use_stats=land_use_stats,
    )

    hotspot_cfg = analytics_cfg.get("hotspot", {})
    hotspot_col = (
        "landsat_lst_mean"
        if "landsat_lst_mean" in integrated.columns
        else ("modis_lst_mean" if "modis_lst_mean" in integrated.columns else None)
    )
    if hotspot_col:
        integrated_df = compute_getis_ord_gi_star(
            pd.DataFrame(integrated.drop(columns=["geometry"])),
            value_col=hotspot_col,
            distance_band_meters=float(hotspot_cfg.get("distance_band_meters", 1500.0)),
            min_neighbors=int(hotspot_cfg.get("min_neighbors", 3)),
            alpha=float(hotspot_cfg.get("alpha", 0.05)),
        )
        for col in ("gi_star_z", "gi_star_p", "neighbor_count", "hotspot_class"):
            integrated[col] = integrated_df[col]

    exported = export_integrated_layer(
        integrated_gdf=integrated,
        output_dir=work_dir,
        layer_name=f"{resolved_city}_spatial_grid",
        storage_crs=str(geo_cfg.get("storage_crs", "EPSG:4326")),
    )

    hdfs_result = None
    if publish_to_hdfs:
        hdfs_result = publish_analytical_outputs_to_hdfs(
            local_outputs=exported,
            city_id=resolved_city,
            gate_result=gate,
            city_config=city_cfg,
            logger=logger,
        )

    return {
        "status": "completed",
        "city": resolved_city,
        "metric_crs": metric_crs,
        "grid_cell_count": int(len(integrated)),
        "exported_files": exported,
        "hdfs_publish": hdfs_result,
    }
