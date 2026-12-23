"""Phase 4 technical unit and integration tests using isolated TEST_FIXTURE_ONLY data."""

from __future__ import annotations

import copy
import importlib
import json
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from analytics.hotspots import classify_gi_star, compute_getis_ord_gi_star
from analytics.pipeline import run_phase4_geospatial_analytics
from analytics.temporal import (
    compare_landsat_vs_modis_coverage,
    compare_lst_vs_era5_air_context,
    compare_periods,
    compute_temporal_summary,
)
from config.loader import get_analytics_settings, get_cities, get_geospatial_settings
from geospatial.crs import derive_utm_crs_from_lon_lat, resolve_city_metric_crs
from geospatial.gates import (
    _is_verified_boundary_source,
    are_core_geospatial_libs_available,
    check_real_data_activation,
)
from geospatial.hdfs_sync import publish_analytical_outputs_to_hdfs
from geospatial.lst_processor import (
    LANDSAT_LST_SCHEMA,
    MODIS_LST_SCHEMA,
    convert_landsat_dn_to_celsius,
    convert_modis_dn_to_celsius,
    prepare_landsat_lst_raster,
    prepare_modis_lst_raster,
    summarize_era5_air_temperature,
)
from geospatial.ndvi_processor import (
    NDVIValidationError,
    compute_ndvi_from_surface_reflectance,
    process_ndvi_geotiff,
)
from ingestion.metadata import MetadataStore
from ingestion.schemas.dataset_metadata import DatasetMetadata
from ingestion.validators import compute_sha256

requires_geospatial = pytest.mark.skipif(
    not are_core_geospatial_libs_available(),
    reason="Geospatial libraries (geopandas/rasterio/shapely/pyproj) are installed in WSL2 spark-py312 venv.",
)


def test_phase4_configuration_loads_safely() -> None:
    """Verify geospatial and analytics config load with strict separation & no invented UTM."""
    geo_cfg = get_geospatial_settings()
    ana_cfg = get_analytics_settings()

    assert geo_cfg["storage_crs"] == "EPSG:4326"
    assert geo_cfg["default_utm_crs"] is None
    assert geo_cfg["landsat_lst"]["native_resolution_m"] == 30
    assert geo_cfg["modis_lst"]["native_resolution_m"] == 1000
    assert geo_cfg["ndvi"]["require_surface_reflectance"] is True
    assert ana_cfg["require_verified_city_boundary"] is True
    assert ana_cfg["keep_era5_separate_from_lst"] is True
    assert isinstance(ana_cfg["deferred_phases"], list)


def test_activation_gate_blocks_unverified_bengaluru_and_missing_data(tmp_path: Path) -> None:
    """Verify boundary gate passes for validated Bengaluru config while missing datasets stay blocked."""
    empty_store = MetadataStore(tmp_path / "empty_meta")
    gate = check_real_data_activation(
        city_id="bengaluru",
        metadata_store=empty_store,
        require_geospatial_libs=False,
    )
    assert gate.ready is False
    assert gate.status == "blocked"
    assert not any("bounding_box" in b for b in gate.blockers)
    assert not any("Administrative boundary" in b for b in gate.blockers)
    assert any("No validated Phase 2 dataset" in b for b in gate.blockers)

    # An unverified placeholder city configuration must still be blocked on boundary & bbox.
    placeholder_city = copy.deepcopy(get_cities()["cities"]["bengaluru"])
    placeholder_city["geography"]["administrative_boundary_source"] = "PLACEHOLDER_BOUNDARY"
    placeholder_city["geography"]["bounding_box"] = {
        "min_lon": None,
        "min_lat": None,
        "max_lon": None,
        "max_lat": None,
        "status": "PLACEHOLDER_REQUIRES_VERIFIED_BOUNDARY",
    }
    placeholder_gate = check_real_data_activation(
        city_id="bengaluru",
        metadata_store=empty_store,
        city_config=placeholder_city,
        require_geospatial_libs=False,
    )
    assert placeholder_gate.ready is False
    assert any("bounding_box" in b for b in placeholder_gate.blockers)
    assert any("Administrative boundary" in b for b in placeholder_gate.blockers)

    res = run_phase4_geospatial_analytics(
        city_id="bengaluru",
        metadata_store=empty_store,
        output_dir=tmp_path / "should_not_write",
    )
    assert res["status"] in {"blocked", "unavailable"}
    assert not (tmp_path / "should_not_write").exists()


@requires_geospatial
def test_validated_bengaluru_boundary_file_and_crs_gate() -> None:
    """Verify the configured Greater Bengaluru 2025 validated GeoJSON satisfies boundary & CRS checks."""
    import hashlib
    gpd = importlib.import_module("geopandas")
    from config.loader import get_city_config, resolve_project_path

    city_cfg = get_city_config("bengaluru")
    ok, err = _is_verified_boundary_source(city_cfg)
    assert ok is True
    assert err is None
    assert resolve_city_metric_crs(city_cfg) == "EPSG:32643"

    boundary_path = resolve_project_path(city_cfg["geography"]["administrative_boundary_source"])
    sha = hashlib.sha256(boundary_path.read_bytes()).hexdigest()
    assert sha == "73e189d2815a92427d163e2d978f128f67019574e4c49ce219bde4d10070cfb2"

    gdf = gpd.read_file(boundary_path)
    assert str(gdf.crs) == "EPSG:4326"
    assert len(gdf) == 369
    assert int((~gdf.geometry.is_valid).sum()) == 0
    assert int(gdf.geometry.is_empty.sum()) == 0
    assert gdf["ward_key"].nunique(dropna=False) == 369


def test_hdfs_publish_refuses_when_activation_gate_blocked(tmp_path: Path) -> None:
    """Verify synthetic outputs are never uploaded to real HDFS zones when gate is blocked."""
    dummy_out = tmp_path / "TEST_FIXTURE_ONLY.geojson"
    dummy_out.write_text("{}", encoding="utf-8")
    mock_hdfs = MagicMock()

    result = publish_analytical_outputs_to_hdfs(
        local_outputs={"grid": dummy_out},
        city_id="bengaluru",
        metadata_store=MetadataStore(tmp_path / "empty_meta"),
        hdfs_client=mock_hdfs,
    )
    assert result["status"] in {"blocked", "unavailable"}
    assert result["published_count"] == 0
    mock_hdfs.upload_file.assert_not_called()


def test_landsat_modis_lst_conversion_and_era5_separation() -> None:
    """Verify Landsat & MODIS LST math, invalid DN masking, and ERA5 air temp separation."""
    assert LANDSAT_LST_SCHEMA["native_resolution_m"] == 30
    assert MODIS_LST_SCHEMA["native_resolution_m"] == 1000
    assert LANDSAT_LST_SCHEMA["sensor_family"] != MODIS_LST_SCHEMA["sensor_family"]

    # Landsat C2L2: DN=45000 -> 45000*0.00341802 + 149.0 = 302.8109 K -> 29.6609 C
    ls_dn = np.array([[45000, 0], [46000, 65535]], dtype=np.float64)
    ls_qa = np.array([[True, True], [False, True]])
    ls_c = convert_landsat_dn_to_celsius(ls_dn, qa_valid_mask=ls_qa)
    assert pytest.approx(ls_c[0, 0], abs=1e-3) == (45000 * 0.00341802 + 149.0 - 273.15)
    assert np.isnan(ls_c[0, 1])  # DN=0 masked
    assert np.isnan(ls_c[1, 0])  # QA=False masked

    # MODIS MOD11A2: DN=15000 -> 15000*0.02 = 300.0 K -> 26.85 C
    md_dn = np.array([[15000, 0]], dtype=np.float64)
    md_c = convert_modis_dn_to_celsius(md_dn)
    assert pytest.approx(md_c[0, 0], abs=1e-4) == 26.85
    assert np.isnan(md_c[0, 1])  # Fill DN < 7500 masked

    era5_summary = summarize_era5_air_temperature(
        np.array([298.15, 300.15]), observation_date="2020-03-15"
    )
    assert era5_summary["temperature_domain"] == "air_temperature_2m"
    assert era5_summary["is_land_surface_temperature"] is False
    assert pytest.approx(era5_summary["era5_air_temp_mean_c"], abs=1e-4) == 26.0


def test_ndvi_surface_reflectance_guard_and_bounds() -> None:
    """Verify NDVI enforces Surface Reflectance input and [-1, 1] / zero-denom masking."""
    red = np.array([[0.10, 0.0, 0.50], [0.20, -0.10, np.nan]])
    nir = np.array([[0.40, 0.0, 0.10], [0.20, 0.40, 0.30]])

    ndvi = compute_ndvi_from_surface_reflectance(
        red_band=red,
        nir_band=nir,
        band_product_type="surface_reflectance",
        is_scaled_reflectance=True,
    )
    assert pytest.approx(ndvi[0, 0], abs=1e-6) == (0.40 - 0.10) / (0.40 + 0.10)
    assert np.isnan(ndvi[0, 1])  # Zero denominator masked
    assert pytest.approx(ndvi[0, 2], abs=1e-6) == (0.10 - 0.50) / (0.10 + 0.50)
    assert pytest.approx(ndvi[1, 0], abs=1e-6) == 0.0
    assert np.isnan(ndvi[1, 1])  # Negative invalid SR masked
    assert np.isnan(ndvi[1, 2])  # NaN input masked

    with pytest.raises(NDVIValidationError):
        compute_ndvi_from_surface_reflectance(red, nir, band_product_type="raw_dn")


def test_temporal_comparisons_and_cross_sensor_separation() -> None:
    """Verify temporal summary, period delta, and LST vs. ERA5 domain pairing."""
    df_ls = pd.DataFrame(
        {
            "observation_date": ["2020-03-01", "2020-03-01", "2020-03-17"],
            "landsat_lst_mean_c": [31.0, 33.0, 35.0],
        }
    )
    df_md = pd.DataFrame(
        {
            "observation_date": ["2020-03-01", "2020-03-09"],
            "modis_lst_mean_c": [30.0, 31.5],
        }
    )
    ts_ls = compute_temporal_summary(df_ls, "observation_date", "landsat_lst_mean_c", "landsat")
    assert ts_ls["observation_count"] == 3
    assert pytest.approx(ts_ls["overall_mean"], abs=1e-6) == 33.0

    delta = compare_periods([30.0, 32.0], [34.0, 36.0], "2020", "2021")
    assert delta["status"] == "ok"
    assert pytest.approx(delta["delta_mean"], abs=1e-6) == 4.0

    cov = compare_landsat_vs_modis_coverage(df_ls, df_md)
    assert cov["resolution_equivalent"] is False
    assert cov["overlapping_dates"] == ["2020-03-01"]

    paired = compare_lst_vs_era5_air_context(
        lst_series=ts_ls["series"],
        era5_series=[{"date": "2020-03-01", "mean": 27.0}],
        lst_sensor="landsat_c2l2",
    )
    assert len(paired["paired_observations"]) == 1
    assert pytest.approx(paired["paired_observations"][0]["surface_minus_air_diff_c"]) == 5.0


def test_getis_ord_gi_star_hotspot_math_on_fixture_grid() -> None:
    """Verify Getis-Ord Gi* detects high cluster hotspot and low cluster coldspot cleanly."""
    # TEST_FIXTURE_ONLY 4x4 metric grid (500m spacing) with concentrated warm NE & cool SW corner.
    rows = []
    values = [
        [22.0, 22.5, 25.0, 26.0],
        [22.5, 23.0, 26.0, 27.0],
        [25.0, 26.0, 34.0, 35.0],
        [26.0, 27.0, 35.0, 36.0],
    ]
    for r in range(4):
        for c in range(4):
            rows.append(
                {
                    "zone_id": f"TEST_FIXTURE_{r}_{c}",
                    "centroid_x_m": float(c * 500),
                    "centroid_y_m": float(r * 500),
                    "lst_c": values[r][c],
                }
            )
    df = pd.DataFrame(rows)
    res = compute_getis_ord_gi_star(
        df,
        value_col="lst_c",
        distance_band_meters=800.0,
        min_neighbors=3,
        alpha=0.05,
    )
    assert classify_gi_star(3.0, 0.002) == "hotspot_99"
    ne_cell = res.loc[res["zone_id"] == "TEST_FIXTURE_3_3"].iloc[0]
    sw_cell = res.loc[res["zone_id"] == "TEST_FIXTURE_0_0"].iloc[0]
    assert ne_cell["gi_star_z"] > 1.96
    assert sw_cell["gi_star_z"] < -1.96
    assert ne_cell["hotspot_class"].startswith("hotspot")
    assert sw_cell["hotspot_class"].startswith("coldspot")


# ---------------------------------------------------------------------------
# Geospatial Library Integration Tests (Executed inside WSL2 spark-py312)
# ---------------------------------------------------------------------------


@requires_geospatial
def test_phase4_geospatial_pipeline_on_isolated_test_fixture(tmp_path: Path) -> None:
    """Verify full CRS, rasterio, NDVI, OSM land-use, spatial grid, and Gi* on TEST_FIXTURE_ONLY."""
    rasterio = importlib.import_module("rasterio")
    from_origin = importlib.import_module("rasterio.transform").from_origin
    gpd = importlib.import_module("geopandas")
    shapely_box = importlib.import_module("shapely.geometry").box

    # Verify UTM derivation on an explicit synthetic test coordinate (not Bengaluru config).
    assert derive_utm_crs_from_lon_lat(77.5, 13.0) == "EPSG:32643"

    # Build a synthetic TEST_FIXTURE_ONLY 10x10 EPSG:32643 100m raster extent (1000m x 1000m).
    transform = from_origin(770000.0, 1440000.0, 100.0, 100.0)
    profile = {
        "driver": "GTiff",
        "height": 10,
        "width": 10,
        "count": 1,
        "dtype": "uint16",
        "crs": "EPSG:32643",
        "transform": transform,
        "nodata": 0,
    }

    ls_dn_path = tmp_path / "TEST_FIXTURE_landsat_b10.tif"
    md_dn_path = tmp_path / "TEST_FIXTURE_modis_lst.tif"
    red_sr_path = tmp_path / "TEST_FIXTURE_landsat_red_sr.tif"
    nir_sr_path = tmp_path / "TEST_FIXTURE_landsat_nir_sr.tif"

    # Gradient warmer in south-east, cooler in north-west.
    ls_dn = np.full((10, 10), 44500, dtype=np.uint16)
    ls_dn[5:, 5:] = 46500
    with rasterio.open(ls_dn_path, "w", **profile) as dst:
        dst.write(ls_dn, 1)

    md_dn = np.full((10, 10), 15100, dtype=np.uint16)
    with rasterio.open(md_dn_path, "w", **profile) as dst:
        dst.write(md_dn, 1)

    # Landsat C2L2 SR scaled uint16: ~0.10 Red, ~0.35 NIR (DN = (SR + 0.2) / 0.0000275)
    red_dn = np.full((10, 10), int((0.10 + 0.2) / 0.0000275), dtype=np.uint16)
    nir_dn = np.full((10, 10), int((0.35 + 0.2) / 0.0000275), dtype=np.uint16)
    with rasterio.open(red_sr_path, "w", **profile) as dst:
        dst.write(red_dn, 1)
    with rasterio.open(nir_sr_path, "w", **profile) as dst:
        dst.write(nir_dn, 1)

    # Verify NDVI GeoTIFF direct computation (unscaled C2L2 SR DN).
    ndvi_out = tmp_path / "TEST_FIXTURE_ndvi.tif"
    ndvi_summary = process_ndvi_geotiff(
        red_sr_path,
        nir_sr_path,
        ndvi_out,
        band_product_type="surface_reflectance",
        is_scaled_reflectance=False,
    )
    assert ndvi_summary["valid_pixel_count"] == 100
    assert 0.50 < ndvi_summary["mean_ndvi"] < 0.60

    # Create a TEST_FIXTURE_ONLY boundary polygon in EPSG:4326 covering the 1000m x 1000m area.
    boundary_m = gpd.GeoDataFrame(
        [{"zone_name": "TEST_FIXTURE_AREA", "geometry": shapely_box(770000.0, 1439000.0, 771000.0, 1440000.0)}],
        crs="EPSG:32643",
    )
    boundary_4326 = boundary_m.to_crs("EPSG:4326")
    boundary_path = tmp_path / "TEST_FIXTURE_boundary.geojson"
    boundary_4326.to_file(boundary_path, driver="GeoJSON")
    minx, miny, maxx, maxy = boundary_4326.total_bounds

    # Create a TEST_FIXTURE_ONLY Overpass JSON response inside the fixture polygon.
    cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
    d = 0.0005
    osm_path = tmp_path / "TEST_FIXTURE_osm.json"
    osm_path.write_text(
        json.dumps(
            {
                "elements": [
                    {
                        "type": "way",
                        "id": 101,
                        "tags": {"building": "yes"},
                        "geometry": [
                            {"lon": cx - d, "lat": cy - d},
                            {"lon": cx, "lat": cy - d},
                            {"lon": cx, "lat": cy},
                            {"lon": cx - d, "lat": cy},
                            {"lon": cx - d, "lat": cy - d},
                        ],
                    },
                    {
                        "type": "way",
                        "id": 102,
                        "tags": {"leisure": "park"},
                        "geometry": [
                            {"lon": cx, "lat": cy},
                            {"lon": cx + d, "lat": cy},
                            {"lon": cx + d, "lat": cy + d},
                            {"lon": cx, "lat": cy + d},
                            {"lon": cx, "lat": cy},
                        ],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    # Create isolated validated Phase 2 metadata store in tmp_path.
    meta_store = MetadataStore(tmp_path / "meta")
    for src_name, fpath, fmt in (
        ("landsat", ls_dn_path, "geotiff"),
        ("modis", md_dn_path, "geotiff"),
        ("openstreetmap", osm_path, "json"),
    ):
        meta_store.save(
            DatasetMetadata(
                dataset_name=f"TEST_FIXTURE_{src_name}",
                dataset_source=src_name,
                dataset_category="test_fixture",
                city="test_city_fixture",
                local_file_path=str(fpath),
                file_format=fmt,
                file_size_bytes=fpath.stat().st_size,
                sha256_checksum=compute_sha256(fpath),
                download_status="downloaded",
                validation_status="validated",
            )
        )

    fixture_city_cfg = copy.deepcopy(get_cities()["cities"]["bengaluru"])
    fixture_city_cfg["id"] = "test_city_fixture"
    fixture_city_cfg["name"] = "TEST_FIXTURE_CITY"
    fixture_city_cfg["geography"]["utm_zone_crs"] = "EPSG:32643"
    fixture_city_cfg["geography"]["administrative_boundary_source"] = str(boundary_path)
    fixture_city_cfg["geography"]["bounding_box"] = {
        "min_lon": float(minx),
        "min_lat": float(miny),
        "max_lon": float(maxx),
        "max_lat": float(maxy),
        "status": "TEST_FIXTURE_ONLY",
    }
    assert resolve_city_metric_crs(fixture_city_cfg) == "EPSG:32643"

    # Also test LST raster preparation directly.
    ls_out = tmp_path / "ls_c.tif"
    md_out = tmp_path / "md_c.tif"
    assert prepare_landsat_lst_raster(ls_dn_path, ls_out)["native_resolution_m"] == 30
    assert prepare_modis_lst_raster(md_dn_path, md_out)["native_resolution_m"] == 1000

    out_dir = tmp_path / "phase4_out"
    result = run_phase4_geospatial_analytics(
        city_id="test_city_fixture",
        metadata_store=meta_store,
        city_config=fixture_city_cfg,
        landsat_lst_raster=ls_dn_path,
        modis_lst_raster=md_dn_path,
        osm_json_path=osm_path,
        output_dir=out_dir,
        publish_to_hdfs=False,
    )
    assert result["status"] == "completed"
    assert result["metric_crs"] == "EPSG:32643"
    assert result["grid_cell_count"] >= 4
    geojson_file = Path(result["exported_files"]["geojson"])
    assert geojson_file.is_file()
    out_gdf = gpd.read_file(geojson_file)
    assert "landsat_lst_mean" in out_gdf.columns
    assert "modis_lst_mean" in out_gdf.columns
    assert "building_footprint_ratio" in out_gdf.columns
    assert "green_space_ratio" in out_gdf.columns
    assert "hotspot_class" in out_gdf.columns
