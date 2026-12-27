"""Phase C tests: checksum caching, Bengaluru boundary API, and system diagnostics."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest

from backend.app.geo_boundary import invalidate_boundary_cache, load_city_boundary
from backend.app.main import create_app
from config.loader import get_cities, get_settings, resolve_project_path
from geospatial.gates import (
    check_real_data_activation,
    invalidate_checksum_cache,
    verify_record_checksum,
)
from ingestion.metadata import MetadataStore
from ingestion.schemas.dataset_metadata import DatasetMetadata
from ingestion.validators import compute_sha256


async def _asgi_get(application, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.get(path)


def test_checksum_cache_hits_invalidates_and_supports_force_rehash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Repeated gate/checksum reads use size/mtime cache, invalidate on change, and support force_rehash."""
    invalidate_checksum_cache()
    sample = tmp_path / "fixture_sample.tif"
    sample.write_bytes(b"TEST_FIXTURE_ONLY_RASTER_V1")
    digest = compute_sha256(sample)

    rec = DatasetMetadata(
        dataset_name="fixture_worldpop",
        dataset_source="worldpop",
        dataset_category="population_grid",
        city="bengaluru",
        local_file_path=str(sample),
        file_format="geotiff",
        file_size_bytes=sample.stat().st_size,
        sha256_checksum=digest,
        download_status="downloaded",
        validation_status="validated",
    )

    first = verify_record_checksum(rec, force_rehash=False)
    assert first["verified"] is True
    assert first["rehashed"] is True
    assert first["cache_hit"] is False

    # Prevent any physical hashing on second call to prove cache hit.
    monkeypatch.setattr(
        "geospatial.gates.compute_sha256",
        lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("Should hit checksum cache")),
    )
    second = verify_record_checksum(rec, force_rehash=False)
    assert second["verified"] is True
    assert second["rehashed"] is False
    assert second["cache_hit"] is True

    # Dashboard mode (verify_checksums=False) must never hash raw files either.
    store = MetadataStore(tmp_path / "meta")
    store.save(rec)
    gate = check_real_data_activation(
        city_id="bengaluru",
        required_sources=("worldpop", "landsat"),
        metadata_store=store,
        require_geospatial_libs=False,
        verify_checksums=False,
    )
    assert "worldpop" in gate.validated_sources
    assert gate.ready is False  # landsat still absent

    # Explicit force_rehash (or same-size content tamper) must recompute SHA-256 and detect tampering.
    monkeypatch.undo()
    sample.write_bytes(b"TEST_FIXTURE_ONLY_RASTER_V2")  # identical byte length, altered content
    forced = verify_record_checksum(rec, force_rehash=True)
    assert forced["verified"] is False
    assert forced["rehashed"] is True

    invalidate_checksum_cache(sample)


def test_boundary_api_returns_369_validated_bengaluru_wards_and_caches() -> None:
    """GET /api/geo/boundary serves validated 369-ward EPSG:4326 GeoJSON with caveats and caching."""
    invalidate_boundary_cache()
    app = create_app()

    resp1 = asyncio.run(_asgi_get(app, "/api/geo/boundary?city=bengaluru"))
    assert resp1.status_code == 200
    body1 = resp1.json()
    assert body1["city"] == "bengaluru"
    assert body1["crs"] == "EPSG:4326"
    assert body1["analysis_crs"] == "EPSG:32643"
    assert body1["feature_count"] == 369
    assert body1["ward_id_field"] == "ward_key"
    assert body1["cache_hit"] is False
    assert body1["geojson"]["type"] == "FeatureCollection"
    assert len(body1["geojson"]["features"]) == 369
    first_props = body1["geojson"]["features"][0]["properties"]
    assert "ward_key" in first_props
    assert "Corporation" in first_props
    assert any("not an officially verified bbmp boundary" in lim.lower() for lim in body1["limitations"])

    resp2 = asyncio.run(_asgi_get(app, "/api/geo/boundary?city=bengaluru"))
    assert resp2.status_code == 200
    assert resp2.json()["cache_hit"] is True


def test_boundary_api_handles_missing_invalid_placeholder_and_unknown_city(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Missing, malformed, placeholder, or unknown city boundaries return clear errors and never cache."""
    invalidate_boundary_cache()
    app = create_app()

    unknown_resp = asyncio.run(_asgi_get(app, "/api/geo/boundary?city=unknown_city_xyz"))
    assert unknown_resp.status_code == 404

    base_city = copy.deepcopy(get_cities()["cities"]["bengaluru"])

    # 1) Missing file -> 404
    missing_city = copy.deepcopy(base_city)
    missing_city["geography"]["administrative_boundary_source"] = str(tmp_path / "missing.geojson")
    monkeypatch.setattr("backend.app.geo_boundary.get_city_config", lambda **_kw: missing_city)
    missing_resp = asyncio.run(_asgi_get(app, "/api/geo/boundary?city=bengaluru"))
    assert missing_resp.status_code == 404

    # 2) Invalid JSON -> 422, not cached
    bad_file = tmp_path / "broken.geojson"
    bad_file.write_text("{not valid json", encoding="utf-8")
    broken_city = copy.deepcopy(base_city)
    broken_city["geography"]["administrative_boundary_source"] = str(bad_file)
    monkeypatch.setattr("backend.app.geo_boundary.get_city_config", lambda **_kw: broken_city)
    broken_resp = asyncio.run(_asgi_get(app, "/api/geo/boundary?city=bengaluru"))
    assert broken_resp.status_code == 422

    # 3) Placeholder config -> 422
    ph_city = copy.deepcopy(base_city)
    ph_city["geography"]["administrative_boundary_source"] = "PLACEHOLDER_BOUNDARY"
    monkeypatch.setattr("backend.app.geo_boundary.get_city_config", lambda **_kw: ph_city)
    ph_resp = asyncio.run(_asgi_get(app, "/api/geo/boundary?city=bengaluru"))
    assert ph_resp.status_code == 422


def test_system_status_and_explicit_verify_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """System status reports interpreter, boundary, infra, and standardized layer blockers quickly."""
    invalidate_boundary_cache()
    settings = copy.deepcopy(get_settings())
    settings["ingestion"]["metadata_dir"] = str(tmp_path / "meta")
    settings["paths"]["processed_dir"] = str(tmp_path / "processed")

    # Avoid slow external CLI calls during offline unit tests.
    monkeypatch.setattr(
        "backend.app.system_diagnostics.HDFSClient.is_namenode_reachable",
        lambda *_a, **_kw: False,
    )

    app = create_app(custom_settings=settings)

    health_resp = asyncio.run(_asgi_get(app, "/api/health"))
    assert health_resp.status_code == 200
    assert "python_executable" in health_resp.json()

    sys_resp = asyncio.run(_asgi_get(app, "/api/system/status?city=bengaluru"))
    assert sys_resp.status_code == 200
    sys_body = sys_resp.json()
    assert sys_body["boundary"]["available"] is True
    assert sys_body["boundary"]["feature_count"] == 369
    assert sys_body["infrastructure"]["hdfs"]["status"] == "unavailable"
    assert "geospatial" in sys_body

    layers = {item["layer_id"]: item for item in sys_body["layer_availability"]}
    assert layers["ward_boundaries"]["status"] == "available"
    assert layers["landsat_lst"]["status"] == "unavailable"
    assert layers["hii"]["status"] == "blocked"

    # Explicit verify with isolated fixture
    fixture = tmp_path / "verify_fixture.json"
    fixture.write_text('{"ok": true}', encoding="utf-8")
    store = MetadataStore(tmp_path / "meta")
    store.save(
        DatasetMetadata(
            dataset_name="fixture_osm",
            dataset_source="openstreetmap",
            dataset_category="urban_vector",
            city="bengaluru",
            local_file_path=str(fixture),
            file_format="json",
            file_size_bytes=fixture.stat().st_size,
            sha256_checksum=compute_sha256(fixture),
            download_status="downloaded",
            validation_status="validated",
        )
    )
    verify_resp = asyncio.run(_asgi_get(app, "/api/ingestion/verify?city=bengaluru&force_rehash=true"))
    assert verify_resp.status_code == 200
    verify_body = verify_resp.json()
    assert verify_body["all_verified"] is True
    assert verify_body["datasets"][0]["rehashed"] is True
