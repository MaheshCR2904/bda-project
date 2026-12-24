"""Phase 2 tests for multi-source ingestion, validation, metadata, CLI, and API."""

from __future__ import annotations

import asyncio
import copy
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
import requests

from backend.app.main import create_app
from config.loader import get_cities, get_settings
from ingestion.__main__ import main as ingestion_cli_main
from ingestion.downloader import StreamDownloader
from ingestion.manager import IngestionManager
from ingestion.metadata import MetadataStore
from ingestion.registry import SourceRegistry
from ingestion.reporting import build_ingestion_report, generate_and_save_report
from ingestion.schemas.dataset_metadata import DatasetMetadata, DateRange
from ingestion.validators import (
    compute_sha256,
    sanitize_filename,
    validate_downloaded_file,
)


def _mock_response(
    status_code: int = 200,
    content: bytes = b"{}",
    content_type: str = "application/json",
    content_length: str | None = None,
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    headers = {"Content-Type": content_type}
    if content_length is not None:
        headers["Content-Length"] = content_length
    resp.headers = headers
    resp.iter_content.return_value = [content]
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def test_metadata_schema_save_and_load(tmp_path: Path) -> None:
    """Verify DatasetMetadata schema validation and JSON round-trip persistence."""
    store = MetadataStore(tmp_path / "metadata")
    record = DatasetMetadata(
        dataset_name="osm_bengaluru_test",
        dataset_source="openstreetmap",
        dataset_category="urban_vector",
        product_identifier="overpass_urban_context",
        city="bengaluru",
        requested_date_range=DateRange(start_date="2020-03-01", end_date="2020-03-31"),
        file_format="json",
        file_size_bytes=128,
        sha256_checksum="a" * 64,
        download_status="downloaded",
        validation_status="validated",
    )
    saved_path = store.save(record)
    assert saved_path.is_file()

    loaded = store.load(saved_path)
    assert loaded.dataset_name == "osm_bengaluru_test"
    assert loaded.sha256_checksum == "a" * 64
    assert store.find_existing_validated("openstreetmap", "bengaluru", "osm_bengaluru_test") is not None


def test_sha256_and_safe_filename(tmp_path: Path) -> None:
    """Verify streaming SHA-256 generation and path-traversal sanitization."""
    sample = tmp_path / "sample.json"
    sample.write_bytes(b'{"city":"bengaluru"}')
    digest = compute_sha256(sample)
    assert len(digest) == 64
    assert digest == compute_sha256(sample)

    assert sanitize_filename("../../etc/passwd?token=abc") == "passwd_token_abc"
    assert sanitize_filename("...") == "downloaded_dataset.dat"


def test_validators_reject_invalid_json_html_and_zip(tmp_path: Path) -> None:
    """Verify invalid JSON, HTML error pages, and corrupt ZIP files are rejected."""
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not-json", encoding="utf-8")
    assert validate_downloaded_file(bad_json, "json").is_valid is False

    html_disguised_path = tmp_path / "html_as_json.json"
    html_disguised_path.write_text("<!DOCTYPE html><html><body>Login</body></html>", encoding="utf-8")
    res_html = validate_downloaded_file(html_disguised_path, "json")
    assert res_html.is_valid is False
    assert "HTML" in res_html.reason

    bad_zip = tmp_path / "bad.zip"
    bad_zip.write_bytes(b"not a zip")
    assert validate_downloaded_file(bad_zip, "zip").is_valid is False

    good_zip = tmp_path / "good.zip"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("data.csv", "col1,col2\n1,2\n")
    good_zip.write_bytes(buf.getvalue())
    assert validate_downloaded_file(good_zip, "zip").is_valid is True


def test_downloader_validates_duplicates_and_retries(tmp_path: Path) -> None:
    """Verify retry on transient 503, valid download, and duplicate skip."""
    downloader = StreamDownloader(
        retry_count=2,
        retry_delay_seconds=0.0,
        backoff_factor=1.0,
    )
    payload = b'{"elements": [{"id": 1}]}'
    resp_503 = _mock_response(status_code=503, content=b"busy")
    resp_200 = _mock_response(
        status_code=200,
        content=payload,
        content_type="application/json",
        content_length=str(len(payload)),
    )
    downloader.session.request = MagicMock(side_effect=[resp_503, resp_200])

    first = downloader.download(
        url="https://example.org/api",
        dest_dir=tmp_path,
        filename="osm_test.json",
        expected_format="json",
        min_interval_seconds=0.0,
    )
    assert first.status == "downloaded"
    assert first.validation_status == "validated"
    assert first.attempts == 2
    assert first.file_path is not None and first.file_path.exists()

    # Second call should skip without hitting the network again.
    downloader.session.request = MagicMock(side_effect=AssertionError("Network must not be called"))
    second = downloader.download(
        url="https://example.org/api",
        dest_dir=tmp_path,
        filename="osm_test.json",
        expected_format="json",
        min_interval_seconds=0.0,
    )
    assert second.status == "skipped"
    assert second.validation_status == "validated"
    assert second.sha256_checksum == first.sha256_checksum


def test_downloader_rejects_html_content_type_and_cleans_part(tmp_path: Path) -> None:
    """Verify HTML error response is rejected and leaves no corrupt target file."""
    downloader = StreamDownloader(retry_count=0)
    downloader.session.request = MagicMock(
        return_value=_mock_response(
            status_code=200,
            content=b"<html><body>Error</body></html>",
            content_type="text/html; charset=utf-8",
        )
    )
    result = downloader.download(
        url="https://example.org/dataset.json",
        dest_dir=tmp_path,
        filename="dataset.json",
        expected_format="json",
        min_interval_seconds=0.0,
    )
    assert result.status == "failed"
    assert not (tmp_path / "dataset.json").exists()
    assert not (tmp_path / "dataset.json.part").exists()


def test_source_registry_contains_all_five_sources() -> None:
    """Verify all required Phase 2 adapters are registered."""
    registry = SourceRegistry()
    assert registry.list_names() == [
        "landsat",
        "modis",
        "era5",
        "worldpop",
        "openstreetmap",
    ]


def test_manager_dry_run_does_not_write_files(tmp_path: Path) -> None:
    """Verify dry-run mode reports plans/blockers without creating metadata files."""
    settings = copy.deepcopy(get_settings())
    settings["ingestion"]["download_dir"] = str(tmp_path / "raw")
    settings["ingestion"]["metadata_dir"] = str(tmp_path / "metadata")
    settings["ingestion"]["report_file"] = str(tmp_path / "metadata" / "report.json")

    manager = IngestionManager(settings=settings)
    report = manager.run_all(city_id="bengaluru", dry_run=True)

    assert report["total_records"] == 5
    assert report["download_status_counts"]["dry_run"] == 5
    assert not list((tmp_path / "metadata").glob("*.metadata.json"))
    assert not (tmp_path / "metadata" / "report.json").exists()


def test_manager_isolates_failure_and_generates_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify failure in one source does not block others and generates report."""
    settings = copy.deepcopy(get_settings())
    settings["ingestion"]["download_dir"] = str(tmp_path / "raw")
    settings["ingestion"]["metadata_dir"] = str(tmp_path / "metadata")
    settings["ingestion"]["report_file"] = str(tmp_path / "metadata" / "ingestion_report.json")
    settings["ingestion"]["sources"]["openstreetmap"]["tiled_mode"] = False

    # Provide a verified test-only bounding box via mocked cities config.
    cities_payload = copy.deepcopy(get_cities())
    cities_payload["cities"]["bengaluru"]["geography"]["bounding_box"] = {
        "min_lon": 77.45,
        "min_lat": 12.85,
        "max_lon": 77.75,
        "max_lat": 13.10,
        "status": "TEST_FIXTURE_ONLY",
    }
    monkeypatch.setattr(
        "ingestion.manager.get_city_config",
        lambda city_id=None: copy.deepcopy(cities_payload["cities"]["bengaluru"]),
    )

    manager = IngestionManager(settings=settings)
    # Force openstreetmap to succeed via realistic complete offline Overpass JSON,
    # while worldpop catalog fails cleanly.
    osm_payload = {
        "version": 0.6,
        "osm3s": {"timestamp_osm_base": "2026-04-01T10:15:30Z"},
        "elements": [
            {
                "type": "way",
                "id": 1001,
                "tags": {"building": "yes"},
                "geometry": [
                    {"lon": 77.500, "lat": 12.900},
                    {"lon": 77.501, "lat": 12.900},
                    {"lon": 77.501, "lat": 12.901},
                    {"lon": 77.500, "lat": 12.901},
                    {"lon": 77.500, "lat": 12.900},
                ],
            },
            {
                "type": "way",
                "id": 1002,
                "tags": {"leisure": "park"},
                "geometry": [
                    {"lon": 77.502, "lat": 12.900},
                    {"lon": 77.503, "lat": 12.900},
                    {"lon": 77.503, "lat": 12.901},
                    {"lon": 77.502, "lat": 12.901},
                    {"lon": 77.502, "lat": 12.900},
                ],
            },
            {
                "type": "way",
                "id": 1003,
                "tags": {"natural": "water"},
                "geometry": [
                    {"lon": 77.504, "lat": 12.900},
                    {"lon": 77.505, "lat": 12.900},
                    {"lon": 77.505, "lat": 12.901},
                    {"lon": 77.504, "lat": 12.901},
                    {"lon": 77.504, "lat": 12.900},
                ],
            },
            {
                "type": "way",
                "id": 1004,
                "tags": {"highway": "residential"},
                "geometry": [
                    {"lon": 77.500, "lat": 12.902},
                    {"lon": 77.505, "lat": 12.902},
                ],
            },
        ],
    }
    osm_bytes = json.dumps(osm_payload).encode("utf-8")
    manager.downloader.session.request = MagicMock(
        return_value=_mock_response(
            status_code=200,
            content=osm_bytes,
            content_type="application/json",
            content_length=str(len(osm_bytes)),
        )
    )
    manager.downloader.session.get = MagicMock(
        side_effect=requests.ConnectionError("Simulated WorldPop outage")
    )

    report = manager.run_all(city_id="bengaluru", dry_run=False)
    assert report["total_records"] == 5
    assert report["download_status_counts"]["downloaded"] == 1
    assert report["validation_status_counts"]["validated"] == 1
    assert report["download_status_counts"]["failed"] == 1
    assert report["download_status_counts"]["unavailable"] == 3
    assert Path(settings["ingestion"]["report_file"]).is_file()
    osm_meta = [d for d in report["datasets"] if d["dataset_source"] == "openstreetmap"][0]
    assert osm_meta["observation_date"] == "2026-04-01T10:15:30Z"
    assert osm_meta["extra"]["snapshot_timestamp"] == "2026-04-01T10:15:30Z"


def test_cli_list_sources_and_dry_run(capsys: pytest.CaptureFixture[str]) -> None:
    """Verify CLI --list-sources and --source openstreetmap --dry-run execute cleanly."""
    rc_list = ingestion_cli_main(["--list-sources"])
    assert rc_list == 0
    out_list = capsys.readouterr().out
    assert "landsat" in out_list
    assert "openstreetmap" in out_list

    rc_dry = ingestion_cli_main(["--source", "openstreetmap", "--dry-run"])
    assert rc_dry == 0
    dry_json = json.loads(capsys.readouterr().out)
    assert dry_json["total_records"] == 1
    assert dry_json["datasets"][0]["download_status"] == "dry_run"


async def _asgi_get(path: str) -> httpx.Response:
    application = create_app()
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.get(path)


def test_readonly_ingestion_api_endpoints_expose_no_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify /api/ingestion/* endpoints return safe read-only data without leaking secrets."""
    monkeypatch.setenv("NASA_EARTHDATA_TOKEN", "TOP_SECRET_EARTHDATA_VALUE_XYZ")
    monkeypatch.setenv("CDS_API_KEY", "TOP_SECRET_CDS_KEY_999")

    # Point ingestion metadata to empty tmp_path so test doesn't depend on local disk state.
    base_settings = copy.deepcopy(get_settings())
    base_settings["ingestion"]["metadata_dir"] = str(tmp_path / "meta")

    async def _run() -> tuple[httpx.Response, httpx.Response, httpx.Response]:
        app = create_app(custom_settings=base_settings)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r_src = await client.get("/api/ingestion/sources")
            r_ds = await client.get("/api/ingestion/datasets")
            r_rep = await client.get("/api/ingestion/report")
            return r_src, r_ds, r_rep

    r_src, r_ds, r_rep = asyncio.run(_run())
    assert r_src.status_code == 200
    assert r_ds.status_code == 200
    assert r_rep.status_code == 200

    combined_text = r_src.text + r_ds.text + r_rep.text
    assert "TOP_SECRET_EARTHDATA_VALUE_XYZ" not in combined_text
    assert "TOP_SECRET_CDS_KEY_999" not in combined_text

    src_json = r_src.json()
    assert src_json["city"] == "bengaluru"
    assert len(src_json["sources"]) == 5
    assert r_ds.json()["count"] == 0
    assert r_rep.json()["total_records"] == 0
