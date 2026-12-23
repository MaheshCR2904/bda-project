"""Phase 5 unit and integration tests using isolated TEST_FIXTURE_ONLY fixtures."""

from __future__ import annotations

import asyncio
import copy
import importlib
import json
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest

from analytics.exposure import assign_temperature_band, compute_population_exposure
from analytics.inequality import classify_hii_tier, compute_heat_inequality_index
from analytics.phase5_pipeline import run_phase5_inequality_analytics
from analytics.pipeline import run_phase4_geospatial_analytics
from backend.app.main import create_app
from config.loader import get_analytics_settings, get_cities, get_inequality_settings, get_settings
from geospatial.gates import are_core_geospatial_libs_available
from geospatial.population import extract_worldpop_zone_population, summarize_population_completeness
from ingestion.metadata import MetadataStore
from ingestion.schemas.dataset_metadata import DatasetMetadata
from ingestion.validators import compute_sha256

requires_geospatial = pytest.mark.skipif(
    not are_core_geospatial_libs_available(),
    reason="Geospatial libraries (geopandas/rasterio/shapely/pyproj) are installed in WSL2 spark-py312 venv.",
)


def test_phase5_configuration_and_deferred_scope() -> None:
    """Verify Phase 5 HII weights sum to 1.0 and Cooling Priority remains deferred."""
    ana_cfg = get_analytics_settings()
    hii_cfg = get_inequality_settings()

    weights = hii_cfg["weights"]
    assert pytest.approx(sum(weights.values()), abs=1e-6) == 1.0
    assert isinstance(ana_cfg["deferred_phases"], list)
    assert "heat_inequality_index" not in ana_cfg["deferred_phases"]


def test_population_exposure_excludes_missing_without_zero_imputation() -> None:
    """Verify missing LST or population excludes zones rather than imputing zero."""
    df = pd.DataFrame(
        {
            "zone_id": ["TEST_Z1", "TEST_Z2", "TEST_Z3", "TEST_Z4"],
            "landsat_lst_mean": [30.0, 36.0, np.nan, 32.0],
            "population_sum": [1000.0, 3000.0, 5000.0, np.nan],
        }
    )
    res = compute_population_exposure(
        df,
        lst_col="landsat_lst_mean",
        pop_col="population_sum",
        min_completeness_ratio=0.5,
    )
    assert res["status"] == "completed"
    assert res["completeness"]["valid_zones"] == 2
    assert res["completeness"]["excluded_zones"] == 2
    assert pytest.approx(res["total_exposed_population"], abs=1e-6) == 4000.0
    # Population-weighted LST = (30*1000 + 36*3000) / 4000 = 34.5 C
    assert pytest.approx(res["population_weighted_lst_c"], abs=1e-6) == 34.5
    assert pytest.approx(res["unweighted_mean_lst_c"], abs=1e-6) == 33.0
    assert pytest.approx(res["exposure_delta_c"], abs=1e-6) == 1.5

    excluded_by_id = {r["zone_id"]: r["exclusion_reasons"] for r in res["excluded_zones_detail"]}
    assert excluded_by_id["TEST_Z3"] == ["missing_lst"]
    assert excluded_by_id["TEST_Z4"] == ["missing_population"]
    assert assign_temperature_band(34.5) == "30.0-35.0C"


def test_population_exposure_refuses_when_completeness_below_threshold() -> None:
    """Verify exposure returns insufficient_data when too many zones lack real data."""
    df = pd.DataFrame(
        {
            "zone_id": ["TEST_Z1", "TEST_Z2", "TEST_Z3", "TEST_Z4"],
            "landsat_lst_mean": [32.0, np.nan, np.nan, np.nan],
            "population_sum": [1000.0, 2000.0, np.nan, 4000.0],
        }
    )
    res = compute_population_exposure(df, min_completeness_ratio=0.5)
    assert res["status"] == "insufficient_data"
    assert res["population_weighted_lst_c"] is None
    assert res["completeness"]["completeness_ratio"] == 0.25


def test_heat_inequality_index_computation_and_exclusion() -> None:
    """Verify HII math, incomplete-zone exclusion, and no Cooling Priority ranking."""
    df = pd.DataFrame(
        {
            "zone_id": ["TEST_COOL_PARK", "TEST_HOT_DENSE", "TEST_MID", "TEST_MISSING_POP"],
            "landsat_lst_mean": [28.0, 38.0, 33.0, 39.0],
            "population_sum": [500.0, 5000.0, 2750.0, np.nan],
            "ndvi_mean": [0.60, 0.10, 0.35, 0.15],
            "cell_area_m2": [250000.0, 250000.0, 250000.0, 250000.0],
            "building_footprint_ratio": [0.10, 0.60, 0.35, 0.50],
        }
    )
    res = compute_heat_inequality_index(df, min_completeness_ratio=0.5)
    assert res["status"] == "completed"
    assert res["completeness"]["valid_zones"] == 3
    assert res["completeness"]["excluded_zones"] == 1

    by_id = {z["zone_id"]: z for z in res["zones"]}
    assert by_id["TEST_HOT_DENSE"]["hii_score"] == pytest.approx(1.0, abs=1e-6)
    assert by_id["TEST_HOT_DENSE"]["hii_tier"] == "very_high"
    assert by_id["TEST_COOL_PARK"]["hii_score"] == pytest.approx(0.0, abs=1e-6)
    assert by_id["TEST_COOL_PARK"]["hii_tier"] == "low"
    assert by_id["TEST_MID"]["hii_score"] == pytest.approx(0.5, abs=1e-6)
    assert by_id["TEST_MISSING_POP"]["hii_score"] is None
    assert by_id["TEST_MISSING_POP"]["hii_status"] == "excluded_incomplete_data"
    assert "missing_population" in by_id["TEST_MISSING_POP"]["exclusion_reasons"]
    # Cooling Priority ranking must remain deferred.
    assert "cooling_priority_rank" not in by_id["TEST_HOT_DENSE"]
    assert classify_hii_tier(None) == "excluded_incomplete_data"


def test_heat_inequality_index_blocks_when_required_inputs_missing() -> None:
    """Verify HII refuses to compute when population or LST column is absent or too sparse."""
    df_no_pop = pd.DataFrame(
        {
            "zone_id": ["TEST_Z1", "TEST_Z2"],
            "landsat_lst_mean": [30.0, 34.0],
            "ndvi_mean": [0.4, 0.2],
        }
    )
    res = compute_heat_inequality_index(df_no_pop)
    assert res["status"] == "insufficient_data"
    assert res["summary"] is None


def test_phase5_pipeline_blocks_unverified_bengaluru(tmp_path: Path) -> None:
    """Verify Phase 5 orchestrator blocks execution when Bengaluru real data is absent."""
    res = run_phase5_inequality_analytics(
        city_id="bengaluru",
        metadata_store=MetadataStore(tmp_path / "empty_meta"),
        output_dir=tmp_path / "should_not_exist",
    )
    assert res["status"] in {"blocked", "unavailable"}
    assert res["results_available"] is False
    assert not (tmp_path / "should_not_exist").exists()


def test_fastapi_analytics_endpoints_return_blocked_without_real_data(
    tmp_path: Path,
) -> None:
    """Verify /api/analytics/* endpoints never fabricate scores when real data is absent."""
    base_settings = copy.deepcopy(get_settings())
    base_settings["ingestion"]["metadata_dir"] = str(tmp_path / "meta")
    base_settings["paths"]["processed_dir"] = str(tmp_path / "processed")

    async def _run() -> tuple[httpx.Response, httpx.Response, httpx.Response, httpx.Response]:
        app = create_app(custom_settings=base_settings)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r_status = await client.get("/api/analytics/status")
            r_exp = await client.get("/api/analytics/exposure")
            r_hii = await client.get("/api/analytics/inequality")
            r_missing_city = await client.get("/api/analytics/status?city=unknown_city")
            return r_status, r_exp, r_hii, r_missing_city

    r_status, r_exp, r_hii, r_missing_city = asyncio.run(_run())
    assert r_status.status_code == 200
    assert r_exp.status_code == 200
    assert r_hii.status_code == 200
    assert r_missing_city.status_code == 404

    st_json = r_status.json()
    assert st_json["city"] == "bengaluru"
    assert st_json["ready"] is False
    assert st_json["status"] in {"blocked", "unavailable"}
    assert st_json["exposure_available"] is False
    assert st_json["inequality_available"] is False

    for payload in (r_exp.json(), r_hii.json()):
        assert payload["status"] in {"blocked", "unavailable"}
        assert payload["results_available"] is False
        assert payload["report"] is None
        assert len(payload["blockers"]) > 0


# ---------------------------------------------------------------------------
# Geospatial + WorldPop + Phase 4 -> Phase 5 End-to-End Fixture Test (WSL2)
# ---------------------------------------------------------------------------


@requires_geospatial
def test_phase5_worldpop_and_end_to_end_pipeline_on_test_fixture(tmp_path: Path) -> None:
    """Verify WorldPop zonal extraction and Phase 4 -> Phase 5 pipeline on TEST_FIXTURE_ONLY."""
    rasterio = importlib.import_module("rasterio")
    from_origin = importlib.import_module("rasterio.transform").from_origin
    gpd = importlib.import_module("geopandas")
    shapely_box = importlib.import_module("shapely.geometry").box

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

    ls_dn_path = tmp_path / "TEST_FIXTURE_ls_b10.tif"
    md_dn_path = tmp_path / "TEST_FIXTURE_md_lst.tif"
    red_sr_path = tmp_path / "TEST_FIXTURE_red_sr.tif"
    nir_sr_path = tmp_path / "TEST_FIXTURE_nir_sr.tif"
    wp_path = tmp_path / "TEST_FIXTURE_worldpop.tif"

    # Varying LST across quadrants.
    ls_dn = np.full((10, 10), 44500, dtype=np.uint16)
    ls_dn[5:, 5:] = 47000
    ls_dn[:5, 5:] = 45500
    with rasterio.open(ls_dn_path, "w", **profile) as dst:
        dst.write(ls_dn, 1)

    md_dn = np.full((10, 10), 15100, dtype=np.uint16)
    with rasterio.open(md_dn_path, "w", **profile) as dst:
        dst.write(md_dn, 1)

    # Varying SR Red/NIR across quadrants so NDVI has spatial variance.
    red_dn = np.full((10, 10), int((0.12 + 0.2) / 0.0000275), dtype=np.uint16)
    red_dn[5:, 5:] = int((0.25 + 0.2) / 0.0000275)
    nir_dn = np.full((10, 10), int((0.40 + 0.2) / 0.0000275), dtype=np.uint16)
    nir_dn[5:, 5:] = int((0.28 + 0.2) / 0.0000275)
    with rasterio.open(red_sr_path, "w", **profile) as dst:
        dst.write(red_dn, 1)
    with rasterio.open(nir_sr_path, "w", **profile) as dst:
        dst.write(nir_dn, 1)

    # WorldPop counts raster (nodata=-9999.0 so 0.0 can represent uninhabited vs missing).
    wp_profile = dict(profile)
    wp_profile.update({"dtype": "float32", "nodata": -9999.0})
    wp_arr = np.full((10, 10), 50.0, dtype=np.float32)
    wp_arr[5:, 5:] = 200.0
    with rasterio.open(wp_path, "w", **wp_profile) as dst:
        dst.write(wp_arr, 1)

    boundary_m = gpd.GeoDataFrame(
        [{"zone_name": "TEST_AREA", "geometry": shapely_box(770000.0, 1439000.0, 771000.0, 1440000.0)}],
        crs="EPSG:32643",
    )
    boundary_4326 = boundary_m.to_crs("EPSG:4326")
    boundary_path = tmp_path / "TEST_FIXTURE_boundary.geojson"
    boundary_4326.to_file(boundary_path, driver="GeoJSON")
    minx, miny, maxx, maxy = boundary_4326.total_bounds

    # Check direct WorldPop non-overlapping zone returns None (not 0.0).
    outside_zone = gpd.GeoDataFrame(
        [{"zone_id": "OUTSIDE", "cell_area_m2": 1000.0, "geometry": shapely_box(780000.0, 1440000.0, 781000.0, 1441000.0)}],
        crs="EPSG:32643",
    )
    outside_res = extract_worldpop_zone_population(wp_path, outside_zone)
    assert outside_res[0]["population_sum"] is None
    comp = summarize_population_completeness(pd.DataFrame(outside_res))
    assert comp["completeness_ratio"] == 0.0

    cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
    d = 0.0005
    osm_path = tmp_path / "TEST_FIXTURE_osm.json"
    osm_path.write_text(
        json.dumps(
            {
                "elements": [
                    {
                        "type": "way",
                        "id": 201,
                        "tags": {"building": "yes"},
                        "geometry": [
                            {"lon": cx, "lat": cy - d},
                            {"lon": cx + d, "lat": cy - d},
                            {"lon": cx + d, "lat": cy},
                            {"lon": cx, "lat": cy},
                            {"lon": cx, "lat": cy - d},
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    meta_store = MetadataStore(tmp_path / "meta")
    for src_name, fpath, fmt in (
        ("landsat", ls_dn_path, "geotiff"),
        ("modis", md_dn_path, "geotiff"),
        ("worldpop", wp_path, "geotiff"),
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

    work_dir = tmp_path / "processed_fixture"
    p4_res = run_phase4_geospatial_analytics(
        city_id="test_city_fixture",
        metadata_store=meta_store,
        city_config=fixture_city_cfg,
        landsat_lst_raster=ls_dn_path,
        landsat_red_sr_raster=red_sr_path,
        landsat_nir_sr_raster=nir_sr_path,
        ndvi_is_scaled_reflectance=False,
        modis_lst_raster=md_dn_path,
        osm_json_path=osm_path,
        output_dir=work_dir,
        publish_to_hdfs=False,
    )
    assert p4_res["status"] == "completed"

    p5_res = run_phase5_inequality_analytics(
        city_id="test_city_fixture",
        metadata_store=meta_store,
        city_config=fixture_city_cfg,
        worldpop_raster=wp_path,
        output_dir=work_dir,
        publish_to_hdfs=False,
    )
    assert p5_res["status"] == "completed"
    assert p5_res["exposure_status"] == "completed"
    assert p5_res["inequality_status"] == "completed"

    exp_payload = json.loads(Path(p5_res["exported_files"]["exposure_report"]).read_text(encoding="utf-8"))
    hii_payload = json.loads(Path(p5_res["exported_files"]["inequality_report"]).read_text(encoding="utf-8"))
    assert exp_payload["total_exposed_population"] > 0.0
    assert exp_payload["population_weighted_lst_c"] > exp_payload["unweighted_mean_lst_c"]
    assert hii_payload["summary"]["max_hii_score"] <= 1.0
    assert hii_payload["summary"]["min_hii_score"] >= 0.0
