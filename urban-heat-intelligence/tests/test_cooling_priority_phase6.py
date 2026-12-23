"""Phase 6 technical unit and integration tests using isolated TEST_FIXTURE_ONLY data."""

from __future__ import annotations

import asyncio
import copy
import importlib
import json
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import numpy as np
import pandas as pd
import pytest

from analytics.cooling_priority import (
    classify_cooling_priority,
    compute_cooling_priority_score,
    normalize_priority_components,
    rank_cooling_zones,
)
from analytics.cooling_recommendations import (
    RECOMMENDATION_STATUS,
    generate_cooling_recommendations,
)
from analytics.cooling_validation import (
    CoolingValidationError,
    validate_cooling_priority_inputs,
    validate_cooling_priority_weights,
)
from analytics.phase5_pipeline import run_phase5_inequality_analytics
from analytics.phase6_pipeline import run_phase6_cooling_priority
from analytics.pipeline import run_phase4_geospatial_analytics
from backend.app.main import create_app
from config.loader import (
    get_analytics_settings,
    get_cities,
    get_cooling_priority_settings,
    get_settings,
)
from geospatial.gates import are_core_geospatial_libs_available
from geospatial.hdfs_sync import publish_analytical_outputs_to_hdfs
from ingestion.metadata import MetadataStore
from ingestion.schemas.dataset_metadata import DatasetMetadata
from ingestion.validators import compute_sha256

requires_geospatial = pytest.mark.skipif(
    not are_core_geospatial_libs_available(),
    reason="Geospatial libraries are installed in WSL2 spark-py312 venv.",
)


def _sample_valid_dataframe() -> pd.DataFrame:
    """Create a small TEST_FIXTURE_ONLY zone DataFrame with Phase 5 HII values."""
    return pd.DataFrame(
        {
            "zone_id": ["TEST_LOW", "TEST_HIGH", "TEST_MID"],
            "landsat_lst_mean": [28.0, 38.0, 33.0],
            "population_sum": [500.0, 5000.0, 2750.0],
            "ndvi_mean": [0.60, 0.10, 0.35],
            "cell_area_m2": [250000.0, 250000.0, 250000.0],
            "building_footprint_ratio": [0.10, 0.60, 0.35],
            "hii_score": [0.0, 1.0, 0.5],
            "hii_status": ["computed", "computed", "computed"],
        }
    )


def test_weight_validation_and_invalid_weight_rejection() -> None:
    """Verify valid CPS weights pass and invalid/negative/non-unit sums fail."""
    cps_cfg = get_cooling_priority_settings()
    validated = validate_cooling_priority_weights(cps_cfg["weights"])
    assert pytest.approx(sum(validated.values()), abs=1e-6) == 1.0

    with pytest.raises(CoolingValidationError):
        validate_cooling_priority_weights(
            {
                "heat_hazard": 0.50,
                "population_exposure": 0.50,
                "vegetation_deficit": 0.20,
                "built_up_burden": 0.10,
                "heat_inequality": 0.15,
            }
        )
    with pytest.raises(CoolingValidationError):
        validate_cooling_priority_weights(
            {
                "heat_hazard": -0.10,
                "population_exposure": 0.40,
                "vegetation_deficit": 0.30,
                "built_up_burden": 0.20,
                "heat_inequality": 0.20,
            }
        )
    with pytest.raises(CoolingValidationError):
        validate_cooling_priority_weights(
            {
                "heat_hazard": True,
                "population_exposure": 0.0,
                "vegetation_deficit": 0.0,
                "built_up_burden": 0.0,
                "heat_inequality": 0.0,
            }
        )
    with pytest.raises(CoolingValidationError):
        validate_cooling_priority_weights({"heat_hazard": 1.0})


def test_cps_score_calculation_normalization_and_classification() -> None:
    """Verify CPS v1.0 0-100 calculation, rank_percentile mode, and priority classes."""
    df = _sample_valid_dataframe()
    res = compute_cooling_priority_score(df, normalization="min_max")
    assert res["status"] == "completed"
    assert res["completeness"]["valid_zones"] == 3
    assert res["completeness"]["excluded_zones"] == 0

    ranked = {z["zone_id"]: z for z in res["ranked_zones"]}
    assert ranked["TEST_HIGH"]["cooling_priority_score"] == pytest.approx(100.0, abs=1e-6)
    assert ranked["TEST_HIGH"]["priority_rank"] == 1
    assert ranked["TEST_HIGH"]["priority_category"] == "Very High Priority"
    assert ranked["TEST_MID"]["cooling_priority_score"] == pytest.approx(50.0, abs=1e-6)
    assert ranked["TEST_MID"]["priority_rank"] == 2
    assert ranked["TEST_MID"]["priority_category"] == "Medium Priority"
    assert ranked["TEST_LOW"]["cooling_priority_score"] == pytest.approx(0.0, abs=1e-6)
    assert ranked["TEST_LOW"]["priority_rank"] == 3
    assert ranked["TEST_LOW"]["priority_category"] == "Low Priority"

    assert classify_cooling_priority(80.0) == "Very High Priority"
    assert classify_cooling_priority(60.0) == "High Priority"
    assert classify_cooling_priority(40.0) == "Medium Priority"
    assert classify_cooling_priority(39.9) == "Low Priority"
    assert classify_cooling_priority(None) == "insufficient_data"

    # Also verify rank_percentile normalization.
    norm_pct, _ = normalize_priority_components(
        validate_cooling_priority_inputs(df)[0], method="rank_percentile"
    )
    assert norm_pct["norm_heat_hazard"].max() == pytest.approx(1.0, abs=1e-6)


def test_constant_valued_components_handled_gracefully() -> None:
    """Verify constant single component yields 0.0 and all-constant yields insufficient_data."""
    df = _sample_valid_dataframe()
    df["building_footprint_ratio"] = 0.25  # Constant built-up ratio
    res = compute_cooling_priority_score(df)
    assert res["status"] == "completed"
    assert "built_up_burden" in res["summary"]["zero_variance_components"]

    # Constant across all 5 indicators -> cannot rank meaningfully.
    df_const = pd.DataFrame(
        {
            "zone_id": ["TEST_A", "TEST_B"],
            "landsat_lst_mean": [32.0, 32.0],
            "population_sum": [1000.0, 1000.0],
            "ndvi_mean": [0.30, 0.30],
            "cell_area_m2": [100000.0, 100000.0],
            "building_footprint_ratio": [0.20, 0.20],
            "hii_score": [0.50, 0.50],
            "hii_status": ["computed", "computed"],
        }
    )
    res_const = compute_cooling_priority_score(df_const)
    assert res_const["status"] == "insufficient_data"


def test_missing_nan_inf_and_negative_population_rejection() -> None:
    """Verify missing/NaN/inf/negative values exclude zones without zero imputation."""
    df = _sample_valid_dataframe()
    bad_rows = pd.DataFrame(
        {
            "zone_id": ["TEST_NAN_POP", "TEST_INF_LST", "TEST_NEG_POP", "TEST_NO_HII"],
            "landsat_lst_mean": [35.0, np.inf, 34.0, 34.0],
            "population_sum": [np.nan, 2000.0, -10.0, 2000.0],
            "ndvi_mean": [0.20, 0.20, 0.20, 0.20],
            "cell_area_m2": [250000.0, 250000.0, 250000.0, 250000.0],
            "building_footprint_ratio": [0.40, 0.40, 0.40, 0.40],
            "hii_score": [0.60, 0.60, 0.60, np.nan],
            "hii_status": ["computed", "computed", "computed", "excluded_incomplete_data"],
        }
    )
    combined = pd.concat([df, bad_rows], ignore_index=True)
    res = compute_cooling_priority_score(combined, min_completeness_ratio=0.4)
    assert res["status"] == "completed"
    assert res["completeness"]["valid_zones"] == 3
    assert res["completeness"]["excluded_zones"] == 4

    excluded = {z["zone_id"]: z for z in res["excluded_zones_detail"]}
    for bad_id in ("TEST_NAN_POP", "TEST_INF_LST", "TEST_NEG_POP", "TEST_NO_HII"):
        assert excluded[bad_id]["status"] == "insufficient_data"
        assert excluded[bad_id]["cooling_priority_score"] is None
        assert excluded[bad_id]["priority_rank"] is None
        assert excluded[bad_id]["priority_category"] is None
    assert "missing_or_invalid_population" in excluded["TEST_NAN_POP"]["exclusion_reasons"]
    assert "missing_or_invalid_lst" in excluded["TEST_INF_LST"]["exclusion_reasons"]
    assert "negative_population" in excluded["TEST_NEG_POP"]["exclusion_reasons"]
    assert "missing_or_invalid_hii" in excluded["TEST_NO_HII"]["exclusion_reasons"]


def test_deterministic_tie_breaking_in_ranking() -> None:
    """Verify identical CPS scores break deterministically by HII, LST, and zone_id."""
    tied_df = pd.DataFrame(
        {
            "zone_id": ["ZONE_B", "ZONE_A"],
            "cooling_priority_score": [75.0, 75.0],
            "hii_score": [0.60, 0.60],
            "lst_c": [35.0, 35.0],
        }
    )
    ranked = rank_cooling_zones(tied_df)
    assert ranked["zone_id"].tolist() == ["ZONE_A", "ZONE_B"]
    assert ranked["priority_rank"].tolist() == [1, 2]


def test_cooling_recommendations_generation_and_provenance_notes() -> None:
    """Verify conditional recommendations only target eligible zones with disclaimers."""
    df = _sample_valid_dataframe()
    priority_res = compute_cooling_priority_score(df)
    recs_res = generate_cooling_recommendations(priority_res)

    assert recs_res["status"] == "completed"
    assert recs_res["recommendation_count"] > 0
    high_recs = [r for r in recs_res["recommendations"] if r["zone_id"] == "TEST_HIGH"]
    high_types = {r["intervention_type"] for r in high_recs}
    assert "urban_tree_plantation" in high_types
    assert "green_corridor_development" in high_types
    assert "cool_roof_programmes" in high_types
    assert "urban_shade_infrastructure" in high_types
    for rec in high_recs:
        assert rec["recommendation_status"] == RECOMMENDATION_STATUS
        assert "Preliminary analytical suggestion" in rec["limitations"]
        assert "supporting_indicators" in rec

    # Non-completed priority result must emit zero recommendations.
    blocked_recs = generate_cooling_recommendations({"status": "insufficient_data"})
    assert blocked_recs["recommendation_count"] == 0


def test_phase6_pipeline_blocks_unverified_bengaluru_and_missing_phase5(
    tmp_path: Path,
) -> None:
    """Verify Phase 6 blocks when Bengaluru boundary or Phase 5 outputs are missing."""
    ana_cfg = get_analytics_settings()
    assert "cooling_priority_ranking" not in ana_cfg["deferred_phases"]

    out_dir = tmp_path / "should_not_exist"
    res = run_phase6_cooling_priority(
        city_id="bengaluru",
        metadata_store=MetadataStore(tmp_path / "empty_meta"),
        output_dir=out_dir,
    )
    assert res["status"] in {"blocked", "unavailable"}
    assert res["results_available"] is False
    assert len(res["blockers"]) > 0
    assert not out_dir.exists()


def test_hdfs_publish_gate_for_cooling_priority(tmp_path: Path) -> None:
    """Verify Phase 6 HDFS publish refuses when real-data activation gate is blocked."""
    dummy = tmp_path / "TEST_FIXTURE_ONLY_cooling.json"
    dummy.write_text("{}", encoding="utf-8")
    mock_hdfs = MagicMock()

    res = publish_analytical_outputs_to_hdfs(
        local_outputs={"cooling_priority": dummy},
        city_id="bengaluru",
        zone_category="cooling_priority_processed",
        metadata_store=MetadataStore(tmp_path / "empty_meta"),
        hdfs_client=mock_hdfs,
    )
    assert res["status"] in {"blocked", "unavailable"}
    assert res["published_count"] == 0
    mock_hdfs.upload_file.assert_not_called()


def test_fastapi_cooling_endpoints_blocked_when_real_data_absent(tmp_path: Path) -> None:
    """Verify all /api/cooling/* endpoints return blocked/unavailable without fake scores."""
    base_settings = copy.deepcopy(get_settings())
    base_settings["ingestion"]["metadata_dir"] = str(tmp_path / "meta")
    base_settings["paths"]["processed_dir"] = str(tmp_path / "processed")

    async def _run() -> list[httpx.Response]:
        app = create_app(custom_settings=base_settings)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return [
                await client.get("/api/cooling/status"),
                await client.get("/api/cooling/priority"),
                await client.get("/api/cooling/priority/summary"),
                await client.get("/api/cooling/recommendations"),
                await client.get("/api/cooling/zones/zone_00001"),
            ]

    responses = asyncio.run(_run())
    for resp in responses:
        assert resp.status_code == 200
        data = resp.json()
        assert data["city"] == "bengaluru"
        assert data["status"] in {"blocked", "unavailable"}
        assert data.get("ready", False) is False
        assert data.get("results_available", False) is False
        assert len(data["blockers"]) > 0
        if "results" in data:
            assert data["results"] == []


@requires_geospatial
def test_phase6_end_to_end_pipeline_and_api_with_isolated_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify Phase 4 -> Phase 5 -> Phase 6 pipeline & FastAPI on isolated TEST_FIXTURE_ONLY."""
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

    ls_dn = np.full((10, 10), 44500, dtype=np.uint16)
    ls_dn[5:, 5:] = 47500
    ls_dn[:5, 5:] = 45500
    with rasterio.open(ls_dn_path, "w", **profile) as dst:
        dst.write(ls_dn, 1)

    md_dn = np.full((10, 10), 15100, dtype=np.uint16)
    with rasterio.open(md_dn_path, "w", **profile) as dst:
        dst.write(md_dn, 1)

    red_dn = np.full((10, 10), int((0.12 + 0.2) / 0.0000275), dtype=np.uint16)
    red_dn[5:, 5:] = int((0.28 + 0.2) / 0.0000275)
    nir_dn = np.full((10, 10), int((0.42 + 0.2) / 0.0000275), dtype=np.uint16)
    nir_dn[5:, 5:] = int((0.26 + 0.2) / 0.0000275)
    with rasterio.open(red_sr_path, "w", **profile) as dst:
        dst.write(red_dn, 1)
    with rasterio.open(nir_sr_path, "w", **profile) as dst:
        dst.write(nir_dn, 1)

    wp_profile = dict(profile)
    wp_profile.update({"dtype": "float32", "nodata": -9999.0})
    wp_arr = np.full((10, 10), 50.0, dtype=np.float32)
    wp_arr[5:, 5:] = 250.0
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

    cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
    d = 0.0005
    osm_path = tmp_path / "TEST_FIXTURE_osm.json"
    osm_path.write_text(
        json.dumps(
            {
                "elements": [
                    {
                        "type": "way",
                        "id": 301,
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

    meta_dir = tmp_path / "meta"
    meta_store = MetadataStore(meta_dir)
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

    processed_root = tmp_path / "processed"
    work_dir = processed_root / "test_city_fixture"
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

    p6_res = run_phase6_cooling_priority(
        city_id="test_city_fixture",
        metadata_store=meta_store,
        city_config=fixture_city_cfg,
        output_dir=work_dir,
        publish_to_hdfs=False,
    )
    assert p6_res["status"] == "completed"
    assert p6_res["results_available"] is True

    p6_report = json.loads(
        Path(p6_res["exported_files"]["cooling_priority_report"]).read_text(encoding="utf-8")
    )
    assert p6_report["provenance"]["city"] == "test_city_fixture"
    assert p6_report["provenance"]["source_dataset_identifiers"]["worldpop"] == "TEST_FIXTURE_worldpop"
    top_zone_id = p6_report["summary"]["top_priority_zone_id"]

    # Verify FastAPI endpoints against the isolated persisted fixture (via monkeypatch).
    monkeypatch.setattr("backend.app.main.get_city_config", lambda city_id=None: fixture_city_cfg)
    app_settings = copy.deepcopy(get_settings())
    app_settings["ingestion"]["metadata_dir"] = str(meta_dir)
    app_settings["paths"]["processed_dir"] = str(processed_root)

    async def _query_api() -> tuple[httpx.Response, httpx.Response, httpx.Response, httpx.Response, httpx.Response]:
        app = create_app(custom_settings=app_settings)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r_status = await client.get("/api/cooling/status?city=test_city_fixture")
            r_prio = await client.get("/api/cooling/priority?city=test_city_fixture")
            r_sum = await client.get("/api/cooling/priority/summary?city=test_city_fixture")
            r_zone = await client.get(f"/api/cooling/zones/{top_zone_id}?city=test_city_fixture")
            r_missing_zone = await client.get("/api/cooling/zones/NO_SUCH_ZONE?city=test_city_fixture")
            return r_status, r_prio, r_sum, r_zone, r_missing_zone

    r_st, r_pr, r_sm, r_zn, r_404 = asyncio.run(_query_api())
    assert r_st.status_code == 200 and r_st.json()["priority_available"] is True
    assert r_pr.status_code == 200 and r_pr.json()["results_available"] is True
    assert r_sm.status_code == 200 and r_sm.json()["summary"]["top_priority_zone_id"] == top_zone_id
    assert r_zn.status_code == 200 and r_zn.json()["zone"]["priority_rank"] == 1
    assert r_404.status_code == 404
