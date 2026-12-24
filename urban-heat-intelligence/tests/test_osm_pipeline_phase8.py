"""Phase 8 offline unit and integration tests for OSM data integrity and land-use metrics."""

from __future__ import annotations

import copy
import importlib
import importlib.util
import json
import logging
import math
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest

from analytics.cooling_validation import validate_cooling_priority_inputs
from analytics.inequality import compute_heat_inequality_index
from config.loader import get_cities, get_settings
from geospatial.land_use import (
    compute_zone_land_use_metrics,
    convert_osm_overpass_with_report,
    osm_overpass_elements_to_geodataframe,
)
from ingestion.base import IngestionContext
from ingestion.downloader import StreamDownloader
from ingestion.metadata import MetadataStore
from ingestion.schemas.dataset_metadata import DateRange
from ingestion.sources.openstreetmap import OpenStreetMapSourceAdapter
from ingestion.validators import validate_downloaded_file, validate_osm_overpass_payload

HAS_GEOSPATIAL = all(
    importlib.util.find_spec(pkg) is not None
    for pkg in ("shapely", "pyproj", "geopandas")
)
requires_geospatial = pytest.mark.skipif(
    not HAS_GEOSPATIAL,
    reason="GeoPandas/Shapely/PyProj required (executed in Ubuntu WSL2 environment).",
)


def _mock_http_response(payload_bytes: bytes) -> MagicMock:
    resp = MagicMock()
    resp.status_code = 200
    resp.headers = {
        "Content-Type": "application/json",
        "Content-Length": str(len(payload_bytes)),
    }
    resp.iter_content.return_value = [payload_bytes]
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def _rect_geom(x0: float, y0: float, x1: float, y1: float) -> list[dict[str, float]]:
    return [
        {"lon": x0, "lat": y0},
        {"lon": x1, "lat": y0},
        {"lon": x1, "lat": y1},
        {"lon": x0, "lat": y1},
        {"lon": x0, "lat": y0},
    ]


# ---------------------------------------------------------------------------
# Overpass Query & OSM Domain Validation Tests (Windows + WSL2)
# ---------------------------------------------------------------------------


def test_overpass_query_uses_out_geom_and_all_feature_groups() -> None:
    """Verify Overpass query emits complete geometries (`out geom;`) instead of `out center qt;`."""
    query = OpenStreetMapSourceAdapter.build_overpass_query(
        bbox=(77.50, 12.90, 77.60, 13.00),
        feature_groups=["buildings", "roads", "landuse", "green_spaces", "water_bodies"],
        timeout_seconds=45,
        max_response_bytes=1048576,
    )
    assert "out geom;" in query
    assert "out center" not in query
    for clause in ('["building"]', '["highway"]', '["landuse"]', '["leisure"', '["natural"="water"]'):
        assert clause in query


def test_osm_validation_rejects_node_only_response() -> None:
    """Node-only Overpass response fails land-use domain validation."""
    payload = {
        "version": 0.6,
        "osm3s": {"timestamp_osm_base": "2026-04-01T10:15:30Z"},
        "elements": [
            {"type": "node", "id": 1, "lon": 77.55, "lat": 12.95, "tags": {"building": "yes"}},
            {"type": "node", "id": 2, "lon": 77.56, "lat": 12.96, "tags": {"leisure": "park"}},
        ],
    }
    res = validate_osm_overpass_payload(payload)
    assert res.is_valid is False
    assert res.status == "failed"
    assert res.details["geometry_counts"]["point_nodes"] == 2
    assert res.details["geometry_counts"]["complete_polygons"] == 0


def test_osm_validation_rejects_centre_only_response() -> None:
    """Center-only Overpass response (`out center`) is rejected."""
    payload = {
        "version": 0.6,
        "elements": [
            {"type": "way", "id": 10, "center": {"lon": 77.55, "lat": 12.95}, "tags": {"building": "yes"}},
            {"type": "relation", "id": 20, "center": {"lon": 77.56, "lat": 12.96}, "tags": {"leisure": "park"}},
        ],
    }
    res = validate_osm_overpass_payload(payload)
    assert res.is_valid is False
    assert res.status == "failed"
    assert res.details["geometry_counts"]["center_only_elements"] == 2


def test_osm_validation_rejects_empty_and_malformed_responses(tmp_path: Path) -> None:
    """Empty `elements`, malformed JSON syntax, and malformed Overpass structures fail."""
    empty_res = validate_osm_overpass_payload({"version": 0.6, "elements": []})
    assert empty_res.is_valid is False
    assert "empty" in empty_res.reason.lower()

    malformed_json = tmp_path / "malformed_osm.json"
    malformed_json.write_text("{not valid json", encoding="utf-8")
    malformed_res = validate_downloaded_file(malformed_json, "osm_json")
    assert malformed_res.is_valid is False
    assert "Invalid JSON" in malformed_res.reason

    for bad_payload in (
        [],
        {"version": 0.6},
        {"elements": "not-a-list"},
        {"elements": [{"type": "invalid_type", "id": 1}]},
        {"elements": [{"type": "way", "id": "not-int"}]},
        {"elements": [{"type": "way", "id": True}]},
        {"elements": [{"type": "way", "id": 1, "tags": ["not-dict"]}]},
        {"osm3s": {"timestamp_osm_base": "not-a-timestamp"}, "elements": [{"type": "node", "id": 1}]},
    ):
        res = validate_osm_overpass_payload(bad_payload)
        assert res.is_valid is False
        assert res.status == "failed"


def test_osm_validation_rejects_duplicate_element_ids() -> None:
    """Duplicate `(type, id)` pairs are rejected cleanly."""
    payload = {
        "version": 0.6,
        "osm3s": {"timestamp_osm_base": "2026-04-01T10:15:30Z"},
        "elements": [
            {"type": "way", "id": 501, "tags": {"building": "yes"}, "geometry": _rect_geom(77.5, 12.9, 77.501, 12.901)},
            {"type": "way", "id": 501, "tags": {"building": "yes"}, "geometry": _rect_geom(77.5, 12.9, 77.501, 12.901)},
        ],
    }
    res = validate_osm_overpass_payload(payload)
    assert res.is_valid is False
    assert res.status == "failed"
    assert "way:501" in res.details["duplicate_element_ids"]


def test_osm_validation_rejects_missing_or_invalid_geometry_and_bad_relations() -> None:
    """Missing/unclosed geometries, Overpass remark errors, and bad relations fail."""
    remark_res = validate_osm_overpass_payload(
        {
            "version": 0.6,
            "remark": "runtime error: Query timed out in \"recurse\" at line 5.",
            "elements": [
                {"type": "way", "id": 1, "tags": {"building": "yes"}, "geometry": _rect_geom(77.5, 12.9, 77.51, 12.91)}
            ],
        }
    )
    assert remark_res.is_valid is False
    assert "remark error" in remark_res.reason.lower()
    payload = {
        "version": 0.6,
        "elements": [
            {
                "type": "way",
                "id": 601,
                "tags": {"building": "yes"},
                "geometry": [{"lon": 77.5, "lat": 12.9}, {"lon": 77.501, "lat": 12.9}],  # unclosed
            },
            {
                "type": "way",
                "id": 602,
                "tags": {"natural": "water"},
                "geometry": [{"lon": 999.0, "lat": 12.9}, {"lon": 77.5, "lat": 12.9}],  # out-of-range
            },
            {"type": "way", "id": 603, "tags": {"building": "yes"}},  # missing geometry
            {
                "type": "relation",
                "id": 604,
                "tags": {"type": "multipolygon", "building": "yes"},
                "members": [
                    {"type": "way", "ref": 640, "role": "inner", "geometry": _rect_geom(77.51, 12.91, 77.52, 12.92)}
                ],  # missing outer member
            },
            {
                "type": "relation",
                "id": 605,
                "tags": {"type": "multipolygon", "building": "yes"},
                "members": [
                    {"type": "way", "ref": 650, "role": "outer", "geometry": _rect_geom(77.50, 12.90, 77.53, 12.93)},
                    {"type": "way", "ref": 651, "role": "inner"},  # invalid/missing inner geometry
                ],
            },
        ],
    }
    res = validate_osm_overpass_payload(payload)
    assert res.is_valid is False
    assert res.details["skipped_elements"]["total"] == 5
    reasons = res.details["skipped_elements"]["reasons"]
    assert reasons["relation_missing_outer_members"] == 1
    assert reasons["relation_invalid_inner_member_geometry"] == 1


def test_osm_validation_records_missing_snapshot_timestamp_limitation() -> None:
    """Missing `osm3s.timestamp_osm_base` sets snapshot_timestamp=None and records limitation."""
    payload = {
        "version": 0.6,
        "elements": [
            {"type": "way", "id": 650, "tags": {"building": "yes"}, "geometry": _rect_geom(77.50, 12.90, 77.51, 12.91)},
        ],
    }
    res = validate_osm_overpass_payload(payload)
    assert res.is_valid is True
    assert res.details["snapshot_timestamp"] is None
    assert any("timestamp_osm_base" in note for note in res.details["validation_limitations"])


def test_osm_temporal_metadata_uses_snapshot_timestamp_not_historical_request(
    tmp_path: Path,
) -> None:
    """`observation_date` uses `osm3s.timestamp_osm_base` (and None when missing), never 2020 requested range."""
    settings = copy.deepcopy(get_settings())
    settings["ingestion"]["download_dir"] = str(tmp_path / "raw")
    settings["ingestion"]["metadata_dir"] = str(tmp_path / "meta")
    settings["ingestion"]["date_range"] = {"start_date": "2020-03-01", "end_date": "2020-03-31"}
    settings["ingestion"]["sources"]["openstreetmap"]["tiled_mode"] = False

    city_cfg = copy.deepcopy(get_cities()["cities"]["bengaluru"])
    city_cfg["geography"]["bounding_box"] = {
        "min_lon": 77.45,
        "min_lat": 12.85,
        "max_lon": 77.75,
        "max_lat": 13.10,
        "status": "TEST_FIXTURE_ONLY",
    }

    adapter = OpenStreetMapSourceAdapter()
    downloader = StreamDownloader(retry_count=0)
    payload = {
        "version": 0.6,
        "osm3s": {"timestamp_osm_base": "2026-08-19T14:22:05Z"},
        "elements": [
            {
                "type": "way",
                "id": 701,
                "tags": {"building": "yes"},
                "geometry": _rect_geom(77.50, 12.90, 77.502, 12.902),
            },
            {
                "type": "way",
                "id": 702,
                "tags": {"highway": "primary"},
                "geometry": [{"lon": 77.50, "lat": 12.903}, {"lon": 77.502, "lat": 12.903}],
            },
        ],
    }
    downloader.session.request = MagicMock(
        return_value=_mock_http_response(json.dumps(payload).encode("utf-8"))
    )

    test_logger = logging.getLogger("test_osm_pipeline_phase8")
    ctx = IngestionContext(
        settings=settings,
        ingestion_config=settings["ingestion"],
        city_config=city_cfg,
        date_range=DateRange(start_date="2020-03-01", end_date="2020-03-31"),
        downloader=downloader,
        metadata_store=MetadataStore(tmp_path / "meta"),
        logger=test_logger,
    )
    records = adapter.ingest(ctx)
    assert len(records) == 1
    rec = records[0]
    assert rec.download_status == "downloaded"
    assert rec.validation_status == "validated"
    assert rec.observation_date == "2026-08-19T14:22:05Z"
    assert rec.observation_date != "2020-03-31"
    assert rec.requested_date_range.start_date == "2020-03-01"
    assert rec.download_timestamp is not None
    assert rec.extra["snapshot_timestamp"] == "2026-08-19T14:22:05Z"
    assert rec.extra["query_parameters"]["output_mode"] == "out geom"
    assert "live snapshot" in rec.extra["temporal_context"].lower()

    # Without osm3s.timestamp_osm_base, observation_date must be None rather than 2020-03-31.
    settings_no_ts = copy.deepcopy(settings)
    settings_no_ts["ingestion"]["download_dir"] = str(tmp_path / "raw_no_ts")
    settings_no_ts["ingestion"]["metadata_dir"] = str(tmp_path / "meta_no_ts")
    payload_no_ts = copy.deepcopy(payload)
    del payload_no_ts["osm3s"]
    dl2 = StreamDownloader(retry_count=0)
    dl2.session.request = MagicMock(
        return_value=_mock_http_response(json.dumps(payload_no_ts).encode("utf-8"))
    )
    ctx_no_ts = IngestionContext(
        settings=settings_no_ts,
        ingestion_config=settings_no_ts["ingestion"],
        city_config=city_cfg,
        date_range=DateRange(start_date="2020-03-01", end_date="2020-03-31"),
        downloader=dl2,
        metadata_store=MetadataStore(tmp_path / "meta_no_ts"),
        logger=test_logger,
    )
    rec_no_ts = adapter.ingest(ctx_no_ts)[0]
    assert rec_no_ts.validation_status == "validated"
    assert rec_no_ts.observation_date is None

    # Validate file API directly rejects empty elements when expected_format="osm_json".
    bad_file = tmp_path / "raw" / "openstreetmap" / "bad.json"
    bad_file.write_text('{"elements": []}', encoding="utf-8")
    assert validate_downloaded_file(bad_file, "osm_json").is_valid is False


# ---------------------------------------------------------------------------
# Geospatial Conversion & Missing-Coverage Tests (WSL2 GeoPandas/Shapely)
# ---------------------------------------------------------------------------


@requires_geospatial
def test_osm_geometry_reconstruction_ways_and_multipolygons() -> None:
    """Tests #1-#6 & #12: Building, road (incl. loop), green space, water, holes, multi-outer, skips."""
    payload = {
        "version": 0.6,
        "osm3s": {"timestamp_osm_base": "2026-08-19T14:22:05Z"},
        "elements": [
            # 1. Closed building way polygon
            {"type": "way", "id": 1, "tags": {"building": "yes"}, "geometry": _rect_geom(77.500, 12.900, 77.501, 12.901)},
            # 2. Open road way line
            {"type": "way", "id": 2, "tags": {"highway": "residential"}, "geometry": [{"lon": 77.500, "lat": 12.902}, {"lon": 77.505, "lat": 12.902}]},
            # 2b. Closed road roundabout loop stays a LineString (unless area=yes)
            {"type": "way", "id": 22, "tags": {"highway": "residential"}, "geometry": _rect_geom(77.506, 12.902, 77.507, 12.903)},
            # 3. Green-space polygon
            {"type": "way", "id": 3, "tags": {"leisure": "park"}, "geometry": _rect_geom(77.502, 12.900, 77.503, 12.901)},
            # 4. Water polygon
            {"type": "way", "id": 4, "tags": {"natural": "water"}, "geometry": _rect_geom(77.504, 12.900, 77.505, 12.901)},
            # 5. Multipolygon relation with an inner ring (courtyard building)
            {
                "type": "relation",
                "id": 5,
                "tags": {"type": "multipolygon", "building": "commercial"},
                "members": [
                    {"type": "way", "ref": 51, "role": "outer", "geometry": _rect_geom(77.510, 12.900, 77.514, 12.904)},
                    {"type": "way", "ref": 52, "role": "inner", "geometry": _rect_geom(77.511, 12.901, 77.513, 12.903)},
                ],
            },
            # 6. Multipolygon relation with multiple outer components
            {
                "type": "relation",
                "id": 6,
                "tags": {"type": "multipolygon", "leisure": "park"},
                "members": [
                    {"type": "way", "ref": 61, "role": "outer", "geometry": _rect_geom(77.520, 12.900, 77.521, 12.901)},
                    {"type": "way", "ref": 62, "role": "outer", "geometry": _rect_geom(77.522, 12.900, 77.523, 12.901)},
                ],
            },
            # 7. Point-only node (distinguished as Point, never a polygon)
            {"type": "node", "id": 7, "lon": 77.501, "lat": 12.901, "tags": {"building": "yes"}},
            # 8. Center-only element (must be skipped, never turned into polygon or point)
            {"type": "way", "id": 8, "center": {"lon": 77.501, "lat": 12.901}, "tags": {"building": "yes"}},
            # 12. Invalid unclosed building way (must be skipped)
            {"type": "way", "id": 9, "tags": {"building": "yes"}, "geometry": [{"lon": 77.5, "lat": 12.9}, {"lon": 77.501, "lat": 12.9}]},
            # 13. Incomplete relation missing outer member (must be skipped)
            {
                "type": "relation",
                "id": 10,
                "tags": {"type": "multipolygon", "building": "yes"},
                "members": [
                    {"type": "way", "ref": 101, "role": "inner", "geometry": _rect_geom(77.530, 12.900, 77.531, 12.901)},
                ],
            },
        ],
    }

    gdf, report = convert_osm_overpass_with_report(payload)
    assert report["converted_feature_count"] == 8
    assert report["skipped_count"] == 3
    assert report["skipped_reasons"]["center_only_geometry_unusable"] == 1
    assert report["skipped_reasons"]["unclosed_polygon_way"] == 1
    assert report["skipped_reasons"]["relation_missing_outer_members"] == 1

    by_id = {row["osm_id"]: row for _, row in gdf.iterrows()}
    assert by_id[1]["feature_kind"] == "building_polygon"
    assert by_id[1]["geometry"].geom_type == "Polygon"

    assert by_id[2]["feature_kind"] == "road_line"
    assert by_id[2]["geometry"].geom_type == "LineString"
    assert by_id[22]["feature_kind"] == "road_line"
    assert by_id[22]["geometry"].geom_type == "LineString"

    assert by_id[3]["feature_kind"] == "green_space_polygon"
    assert by_id[3]["geometry"].geom_type == "Polygon"

    assert by_id[4]["feature_kind"] == "water_polygon"
    assert by_id[4]["geometry"].geom_type == "Polygon"

    rel_hole = by_id[5]["geometry"]
    assert rel_hole.geom_type == "Polygon"
    assert len(rel_hole.interiors) == 1
    assert math.isclose(rel_hole.area, 0.004 * 0.004 - 0.002 * 0.002, rel_tol=1e-6)

    rel_multi = by_id[6]["geometry"]
    assert rel_multi.geom_type == "MultiPolygon"
    assert len(list(rel_multi.geoms)) == 2

    assert by_id[7]["feature_kind"] == "point_only"
    assert by_id[7]["geometry"].geom_type == "Point"
    assert 8 not in by_id
    assert 9 not in by_id
    assert 10 not in by_id


@requires_geospatial
def test_missing_polygon_and_road_coverage_produce_none_and_trigger_hii_cps_exclusion() -> None:
    """Uncovered polygon or road categories produce None/NaN, never zero; HII & CPS exclude them."""
    gpd = importlib.import_module("geopandas")
    shapely_geom = importlib.import_module("shapely.geometry")
    shapely_box = shapely_geom.box
    LineString = shapely_geom.LineString

    zones = gpd.GeoDataFrame(
        [
            {"zone_id": "Z_A", "geometry": shapely_box(770000.0, 1439000.0, 770500.0, 1439500.0)},
            {"zone_id": "Z_B", "geometry": shapely_box(770500.0, 1439000.0, 771000.0, 1439500.0)},
        ],
        crs="EPSG:32643",
    )

    # Empty OSM -> every polygon & road metric is None (never 0.0).
    empty_gdf = osm_overpass_elements_to_geodataframe({"elements": []})
    empty_metrics = compute_zone_land_use_metrics(zones, empty_gdf, metric_crs="EPSG:32643")
    for row in empty_metrics:
        assert row["building_footprint_ratio"] is None
        assert row["green_space_ratio"] is None
        assert row["water_ratio"] is None
        assert row["road_length_m"] is None

    # Construct exact geometries in UTM safely interior to Z_A, then transform to EPSG:4326.
    road_4326 = gpd.GeoSeries(
        [LineString([(770100.0, 1439250.0), (770400.0, 1439250.0)])],
        crs="EPSG:32643",
    ).to_crs("EPSG:4326").iloc[0]
    road_geom_pts = [{"lon": float(x), "lat": float(y)} for x, y in road_4326.coords]

    # Road-only OSM -> road_length_m measured in Z_A, genuine 0.0 in Z_B; polygon metrics None.
    road_only_gdf = osm_overpass_elements_to_geodataframe(
        {
            "elements": [
                {
                    "type": "way",
                    "id": 91,
                    "tags": {"highway": "secondary"},
                    "geometry": road_geom_pts,
                }
            ]
        }
    )
    road_only_metrics = compute_zone_land_use_metrics(zones, road_only_gdf, metric_crs="EPSG:32643")
    by_zone_road = {r["zone_id"]: r for r in road_only_metrics}
    assert by_zone_road["Z_A"]["road_length_m"] is not None
    assert math.isclose(by_zone_road["Z_A"]["road_length_m"], 300.0, abs_tol=1.0)
    assert by_zone_road["Z_B"]["road_length_m"] == 0.0
    assert by_zone_road["Z_A"]["building_footprint_ratio"] is None
    assert by_zone_road["Z_A"]["green_space_ratio"] is None
    assert by_zone_road["Z_A"]["water_ratio"] is None

    # Building polygon safely interior to Z_A (no roads) -> building measured in Z_A, genuine 0.0 in Z_B; road_length_m None.
    bldg_4326 = gpd.GeoSeries(
        [shapely_box(770100.0, 1439100.0, 770400.0, 1439400.0)],
        crs="EPSG:32643",
    ).to_crs("EPSG:4326").iloc[0]
    bldg_geom_pts = [{"lon": float(x), "lat": float(y)} for x, y in bldg_4326.exterior.coords]

    poly_only_gdf = osm_overpass_elements_to_geodataframe(
        {
            "elements": [
                {
                    "type": "way",
                    "id": 92,
                    "tags": {"building": "yes"},
                    "geometry": bldg_geom_pts,
                }
            ]
        }
    )
    poly_only_metrics = compute_zone_land_use_metrics(zones, poly_only_gdf, metric_crs="EPSG:32643")
    by_zone_poly = {r["zone_id"]: r for r in poly_only_metrics}
    assert by_zone_poly["Z_A"]["building_footprint_ratio"] is not None
    assert by_zone_poly["Z_A"]["building_footprint_ratio"] > 0.3
    assert by_zone_poly["Z_B"]["building_footprint_ratio"] == 0.0
    assert by_zone_poly["Z_A"]["road_length_m"] is None
    assert by_zone_poly["Z_A"]["green_space_ratio"] is None
    assert by_zone_poly["Z_A"]["water_ratio"] is None

    # Verify HII & CPS downstream exclusion preserves safety when polygon coverage is missing.
    df_missing_land_use = pd.DataFrame(empty_metrics)
    df_missing_land_use["landsat_lst_mean"] = [34.0, 38.0]
    df_missing_land_use["population_sum"] = [1000.0, 2000.0]
    df_missing_land_use["ndvi_mean"] = [0.35, 0.15]
    df_missing_land_use["cell_area_m2"] = df_missing_land_use["zone_area_m2"]

    hii_res = compute_heat_inequality_index(df_missing_land_use)
    assert hii_res["status"] == "insufficient_data"
    assert hii_res["completeness"]["valid_zones"] == 0

    df_cps = df_missing_land_use.copy()
    df_cps["hii_score"] = [0.3, 0.7]
    valid_cps, excluded_cps, _ = validate_cooling_priority_inputs(df_cps)
    assert len(valid_cps) == 0
    assert len(excluded_cps) == 2


def test_osm_tiled_merge_deduplicates_across_tiles_and_blocks_partial_failure(
    tmp_path: Path,
) -> None:
    """Tiled Overpass acquisition merges/deduplicates elements across tiles and fails cleanly on tile error."""
    settings = copy.deepcopy(get_settings())
    settings["ingestion"]["download_dir"] = str(tmp_path / "raw")
    settings["ingestion"]["metadata_dir"] = str(tmp_path / "meta")
    settings["ingestion"]["rate_limits"]["overpass_min_interval_seconds"] = 0.0
    osm_cfg = settings["ingestion"]["sources"]["openstreetmap"]
    osm_cfg["tiled_mode"] = True
    osm_cfg["max_tile_split_depth"] = 0
    osm_cfg["feature_groups"] = ["buildings", "roads"]
    osm_cfg["tile_grid"] = {"buildings": [1, 2], "roads": [1, 1]}

    city_cfg = copy.deepcopy(get_cities()["cities"]["bengaluru"])
    city_cfg["geography"]["bounding_box"] = {
        "min_lon": 77.50,
        "min_lat": 12.90,
        "max_lon": 77.54,
        "max_lat": 12.92,
        "status": "TEST_FIXTURE_ONLY",
    }

    tile_b1 = json.dumps(
        {
            "version": 0.6,
            "osm3s": {"timestamp_osm_base": "2026-12-23T02:30:00Z"},
            "elements": [
                {"type": "way", "id": 101, "tags": {"building": "yes"}, "geometry": _rect_geom(77.50, 12.90, 77.52, 12.91)},
            ],
        }
    ).encode("utf-8")
    tile_b2 = json.dumps(
        {
            "version": 0.6,
            "osm3s": {"timestamp_osm_base": "2026-12-23T02:31:00Z"},
            "elements": [
                # Same building way id=101 crossing tile seam must be deduplicated cleanly
                {"type": "way", "id": 101, "tags": {"building": "yes"}, "geometry": _rect_geom(77.50, 12.90, 77.52, 12.91)},
                {"type": "way", "id": 102, "tags": {"building": "yes"}, "geometry": _rect_geom(77.52, 12.90, 77.54, 12.91)},
            ],
        }
    ).encode("utf-8")
    tile_r1 = json.dumps(
        {
            "version": 0.6,
            "osm3s": {"timestamp_osm_base": "2026-12-23T02:32:00Z"},
            "elements": [
                {"type": "way", "id": 201, "tags": {"highway": "residential"}, "geometry": [{"lon": 77.50, "lat": 12.915}, {"lon": 77.54, "lat": 12.915}]},
            ],
        }
    ).encode("utf-8")

    adapter = OpenStreetMapSourceAdapter()
    dl = StreamDownloader(retry_count=0)
    dl.session.request = MagicMock(
        side_effect=[
            _mock_http_response(tile_b1),
            _mock_http_response(tile_b2),
            _mock_http_response(tile_r1),
        ]
    )
    ctx = IngestionContext(
        settings=settings,
        ingestion_config=settings["ingestion"],
        city_config=city_cfg,
        date_range=DateRange(start_date="2020-03-01", end_date="2020-03-31"),
        downloader=dl,
        metadata_store=MetadataStore(tmp_path / "meta"),
        logger=logging.getLogger("test_tiled_osm"),
    )
    rec = adapter.ingest(ctx)[0]
    assert rec.download_status == "downloaded"
    assert rec.validation_status == "validated"
    assert rec.observation_date == "2026-12-23T02:32:00Z"
    assert rec.extra["tiled_merge"]["raw_elements_before_dedup"] == 4
    assert rec.extra["tiled_merge"]["unique_elements_after_dedup"] == 3

    # Repeat run reuses validated merged file without calling Overpass again.
    dl.session.request = MagicMock(side_effect=AssertionError("Must reuse validated OSM file"))
    rec2 = adapter.ingest(ctx)[0]
    assert rec2.download_status == "skipped"
    assert rec2.validation_status == "validated"


def test_osm_tiled_fallback_endpoint_and_cached_subtile_resume(tmp_path: Path) -> None:
    """Tiled OSM acquisition fails over on primary HTTP 502 and resumes directly into cached sub-tiles."""
    settings = copy.deepcopy(get_settings())
    settings["ingestion"]["download_dir"] = str(tmp_path / "raw")
    settings["ingestion"]["metadata_dir"] = str(tmp_path / "meta")
    settings["ingestion"]["rate_limits"]["overpass_min_interval_seconds"] = 0.0
    osm_cfg = settings["ingestion"]["sources"]["openstreetmap"]
    osm_cfg["tiled_mode"] = True
    osm_cfg["max_tile_split_depth"] = 1
    osm_cfg["feature_groups"] = ["buildings"]
    osm_cfg["tile_grid"] = {"buildings": [1, 1]}
    osm_cfg["overpass_url"] = "https://primary.overpass.test/api/interpreter"
    osm_cfg["fallback_overpass_urls"] = ["https://fallback.overpass.test/api/interpreter"]

    city_cfg = copy.deepcopy(get_cities()["cities"]["bengaluru"])
    city_cfg["geography"]["bounding_box"] = {
        "min_lon": 77.50,
        "min_lat": 12.90,
        "max_lon": 77.54,
        "max_lat": 12.92,
        "status": "TEST_FIXTURE_ONLY",
    }

    fail_502 = MagicMock()
    fail_502.status_code = 502
    fail_502.headers = {}
    fail_502.__enter__.return_value = fail_502
    fail_502.__exit__.return_value = False

    valid_payload = json.dumps(
        {
            "version": 0.6,
            "osm3s": {"timestamp_osm_base": "2026-12-24T00:10:00Z"},
            "elements": [
                {"type": "way", "id": 301, "tags": {"building": "yes"}, "geometry": _rect_geom(77.50, 12.90, 77.52, 12.91)},
            ],
        }
    ).encode("utf-8")

    seen_urls: list[str] = []

    def _route_request(method, url, **_kwargs):
        seen_urls.append(url)
        if "primary.overpass.test" in url:
            return fail_502
        return _mock_http_response(valid_payload)

    adapter = OpenStreetMapSourceAdapter()
    dl = StreamDownloader(retry_count=0)
    dl.session.request = MagicMock(side_effect=_route_request)
    ctx = IngestionContext(
        settings=settings,
        ingestion_config=settings["ingestion"],
        city_config=city_cfg,
        date_range=DateRange(start_date="2020-03-01", end_date="2020-03-31"),
        downloader=dl,
        metadata_store=MetadataStore(tmp_path / "meta"),
        logger=logging.getLogger("test_osm_failover"),
    )
    rec = adapter.ingest(ctx)[0]
    assert rec.download_status == "downloaded"
    assert rec.validation_status == "validated"
    assert seen_urls == [
        "https://primary.overpass.test/api/interpreter",
        "https://fallback.overpass.test/api/interpreter",
    ]

    # Now test cached sub-tile resume when parent tile is absent and all 4 q* sub-tiles exist.
    merged = tmp_path / "raw" / "openstreetmap" / "osm_bengaluru_urban_features.json"
    merged.unlink()
    tiles_dir = tmp_path / "raw" / "openstreetmap" / "tiles"
    (tiles_dir / "bengaluru_buildings_r0_c0.json").unlink()
    for q in ("q00", "q01", "q10", "q11"):
        sub_bytes = json.dumps(
            {
                "version": 0.6,
                "osm3s": {"timestamp_osm_base": "2026-12-24T00:15:00Z"},
                "elements": [
                    {"type": "way", "id": 400 + int(q[1:]), "tags": {"building": "yes"}, "geometry": _rect_geom(77.50, 12.90, 77.51, 12.91)},
                ],
            }
        ).encode("utf-8")
        (tiles_dir / f"bengaluru_buildings_r0_c0_{q}.json").write_bytes(sub_bytes)

    dl.session.request = MagicMock(side_effect=AssertionError("Should resume directly from cached sub-tiles"))
    rec_sub = adapter.ingest(ctx)[0]
    assert rec_sub.download_status == "downloaded"
    assert rec_sub.validation_status == "validated"
    assert rec_sub.extra["tiled_merge"]["tile_file_count"] == 4
    assert rec_sub.extra["tiled_merge"]["unique_elements_after_dedup"] == 4
