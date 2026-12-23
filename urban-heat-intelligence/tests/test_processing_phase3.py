"""Phase 3 tests for HDFS utilities, Spark I/O, quality checks, pipeline, and benchmarks."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from config.loader import (
    get_hdfs_settings,
    get_processing_settings,
    get_settings,
    get_spark_settings,
)
from ingestion.metadata import MetadataStore
from ingestion.schemas.dataset_metadata import DatasetMetadata, DateRange
from ingestion.validators import compute_sha256
from processing.benchmark import run_benchmark
from processing.data_quality import run_quality_checks
from processing.hdfs_client import HDFSClient, HDFSClientError
from processing.pipeline import process_staged_dataset, sync_validated_to_hdfs
from processing.spark_reader import (
    SparkReadError,
    inspect_record_count,
    inspect_schema,
    read_csv,
    read_json,
    read_parquet,
)
from processing.spark_session import (
    SparkUnavailableError,
    build_spark_conf_dict,
    create_spark_session,
    is_pyspark_available,
    managed_spark_session,
)
from processing.spark_writer import write_parquet
from processing.transformations import (
    add_lineage_columns,
    drop_exact_duplicates,
    standardize_column_names,
)

requires_pyspark = pytest.mark.skipif(
    not is_pyspark_available(),
    reason="PySpark is not installed in active Python; run inside WSL2 spark-py312 venv.",
)


def test_phase3_hdfs_and_spark_configuration_loads() -> None:
    """Verify HDFS, Spark, and processing settings load with expected keys."""
    hdfs_cfg = get_hdfs_settings()
    spark_cfg = get_spark_settings()
    proc_cfg = get_processing_settings()

    assert hdfs_cfg["default_fs"] == "hdfs://localhost:9000"
    assert hdfs_cfg["base_path"] == "/user/urban_heat_intelligence"
    assert hdfs_cfg["directories"]["raw"] == "/user/urban_heat_intelligence/raw"
    assert hdfs_cfg["directories"]["cleaned"] == "/user/urban_heat_intelligence/cleaned"
    assert spark_cfg["app_name"] == "UrbanHeatIntelligence"
    assert spark_cfg["master"] == "local[*]"
    assert int(spark_cfg["shuffle_partitions"]) == 8
    assert proc_cfg["working_dir"] == "data/processed"

    conf = build_spark_conf_dict(spark_settings=spark_cfg, hdfs_settings=hdfs_cfg)
    assert conf["spark.hadoop.fs.defaultFS"] == "hdfs://localhost:9000"
    assert conf["spark.app.name"] == "UrbanHeatIntelligence"


def test_hdfs_client_handles_missing_cli_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify HDFSClient reports unavailable status instead of crashing when CLI is absent."""
    monkeypatch.setattr(HDFSClient, "resolve_hdfs_executable", staticmethod(lambda: None))
    client = HDFSClient()
    monkeypatch.setattr(client, "is_namenode_reachable", lambda timeout_seconds=2.0: False)

    res = client.check_connection()
    assert res.success is False
    assert res.status == "unavailable"

    with pytest.raises(HDFSClientError):
        client.list_files("/user/urban_heat_intelligence")


def test_hdfs_client_list_stat_and_upload_mocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify HDFSClient parses listings/metadata and prevents duplicate uploads."""
    sample = tmp_path / "fixture_sample.csv"
    sample.write_text("id,val\n1,10\n", encoding="utf-8")
    size = sample.stat().st_size

    client = HDFSClient()
    monkeypatch.setattr(HDFSClient, "resolve_hdfs_executable", staticmethod(lambda: "/usr/bin/hdfs"))

    ls_output = (
        "Found 1 items\n"
        f"drwxr-xr-x   - mahi supergroup          0 2026-12-22 10:00 /user/urban_heat_intelligence/raw\n"
        f"-rw-r--r--   1 mahi supergroup        {size} 2026-12-22 10:01 /user/urban_heat_intelligence/raw/fixture_sample.csv\n"
    )

    def _fake_run(cmd, **_kwargs):
        args = cmd[1:]
        if args[:2] == ["dfs", "-ls"]:
            return SimpleNamespace(returncode=0, stdout=ls_output, stderr="")
        if args[:2] == ["dfs", "-test"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if args[:2] == ["dfs", "-stat"]:
            return SimpleNamespace(
                returncode=0,
                stdout=f"{size}|134217728|1|1700000000000|fixture_sample.csv",
                stderr="",
            )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("processing.hdfs_client.subprocess.run", _fake_run)

    entries = client.list_files("/user/urban_heat_intelligence")
    assert len(entries) == 2
    assert entries[0].is_dir is True
    assert entries[1].size_bytes == size

    upload_res = client.upload_file(sample, "/user/urban_heat_intelligence/raw/fixture_sample.csv")
    assert upload_res.success is True
    assert upload_res.status == "skipped"
    assert sample.is_file()  # Original local file preserved.


def test_sync_validated_to_hdfs_enforces_validation_and_preserves_checksum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify only validated Phase 2 files upload to HDFS and local files stay intact."""
    store = MetadataStore(tmp_path / "metadata")
    raw_file = tmp_path / "raw" / "osm_fixture.json"
    raw_file.parent.mkdir(parents=True, exist_ok=True)
    raw_file.write_text('{"elements": [{"id": 1}]}', encoding="utf-8")
    digest = compute_sha256(raw_file)

    valid_rec = DatasetMetadata(
        dataset_name="osm_fixture",
        dataset_source="openstreetmap",
        dataset_category="urban_vector",
        city="bengaluru",
        local_file_path=str(raw_file),
        file_format="json",
        file_size_bytes=raw_file.stat().st_size,
        sha256_checksum=digest,
        download_status="downloaded",
        validation_status="validated",
    )
    invalid_rec = DatasetMetadata(
        dataset_name="bad_fixture",
        dataset_source="landsat",
        dataset_category="satellite_lst",
        city="bengaluru",
        download_status="failed",
        validation_status="failed",
        error_message="HTTP 401",
    )
    store.save(valid_rec)
    store.save(invalid_rec)

    mock_hdfs = MagicMock(spec=HDFSClient)
    mock_hdfs.to_uri.side_effect = lambda p: f"hdfs://localhost:9000{p}"
    mock_hdfs.upload_file.return_value = SimpleNamespace(
        success=True,
        status="ok",
        path="/user/urban_heat_intelligence/raw/openstreetmap/bengaluru/osm_fixture.json",
        message="Uploaded",
        details={"size_bytes": raw_file.stat().st_size},
    )

    results = sync_validated_to_hdfs(metadata_store=store, hdfs_client=mock_hdfs)
    by_name = {r.dataset_name: r for r in results}

    assert by_name["bad_fixture"].hdfs_upload_status == "rejected"
    assert by_name["osm_fixture"].hdfs_upload_status == "uploaded"
    assert raw_file.is_file()  # Local raw file must never be deleted.

    updated = store.load(store.metadata_path_for("openstreetmap", "bengaluru", "osm_fixture"))
    assert updated.sha256_checksum == digest
    assert updated.extra["hdfs_upload"]["status"] == "uploaded"


def test_benchmark_report_structure_pandas_only(tmp_path: Path) -> None:
    """Verify benchmark produces structured metrics without fabricating Spark timings."""
    input_csv = tmp_path / "test_fixture_bench.csv"
    input_csv.write_text(
        "ward_id,metric_val\nw1,10\nw2,20\nw1,10\nw3,30\n",
        encoding="utf-8",
    )
    report = run_benchmark(
        input_csv=input_csv,
        work_dir=tmp_path / "bench_out",
        benchmark_name="fixture_benchmark",
        group_by_col="ward_id",
        include_pyspark=not is_pyspark_available(),  # Tests unavailable path cleanly when absent
    )
    saved = report.save_json(tmp_path / "bench_report.json")
    assert saved.is_file()

    payload = json.loads(saved.read_text(encoding="utf-8"))
    assert payload["benchmark_name"] == "fixture_benchmark"
    pandas_res = next(r for r in payload["results"] if r["engine"] == "pandas")
    assert pandas_res["status"] == "completed"
    assert pandas_res["record_count"] == 4
    assert pandas_res["duration_seconds"] >= 0.0


def test_create_spark_session_raises_clear_error_when_missing() -> None:
    """Verify informative SparkUnavailableError when PySpark is not installed."""
    if is_pyspark_available():
        pytest.skip("PySpark is installed in this environment.")
    with pytest.raises(SparkUnavailableError):
        create_spark_session()


# ---------------------------------------------------------------------------
# Spark Runtime Integration Tests (Executed inside WSL2 spark-py312 venv)
# ---------------------------------------------------------------------------


@requires_pyspark
def test_spark_csv_json_parquet_and_quality_pipeline(tmp_path: Path) -> None:
    """Verify Spark CSV/JSON/Parquet I/O, schema inspection, quality checks, and benchmark."""
    csv_fixture = tmp_path / "test_fixture_obs.csv"
    csv_fixture.write_text(
        "station_id,obs_date,reading_val\n"
        "s1,2020-03-01,25.5\n"
        "s1,2020-03-01,25.5\n"
        "s2,invalid-date,30.1\n"
        "s3,,28.0\n",
        encoding="utf-8",
    )
    json_fixture = tmp_path / "test_fixture_meta.json"
    json_fixture.write_text(
        json.dumps([{"city": "bengaluru", "source": "test_fixture"}]),
        encoding="utf-8",
    )

    with managed_spark_session(
        app_name="Phase3IntegrationTest",
        master="local[1]",
        hdfs_settings={"enabled": False, "default_fs": ""},
    ) as spark:
        df_csv = read_csv(spark, csv_fixture)
        assert inspect_record_count(df_csv) == 4
        schema_info = inspect_schema(df_csv)
        assert [c["name"] for c in schema_info] == ["station_id", "obs_date", "reading_val"]

        df_json = read_json(spark, json_fixture)
        assert inspect_record_count(df_json) == 1

        quality = run_quality_checks(
            df=df_csv,
            dataset_name="test_fixture_obs",
            required_columns=("station_id", "obs_date", "missing_col"),
            expected_types={"reading_val": "double"},
            date_columns=("obs_date",),
        )
        assert quality.passed is False
        assert "missing_col" in quality.missing_columns
        assert quality.duplicate_count == 1
        assert quality.invalid_date_counts["obs_date"] == 1
        assert quality.null_counts["obs_date"] == 1

        cleaned = add_lineage_columns(
            drop_exact_duplicates(standardize_column_names(df_csv)),
            source_name="test_fixture",
            city_id="bengaluru",
        )
        parquet_dir = tmp_path / "out.parquet"
        write_parquet(cleaned, parquet_dir)
        df_pq = read_parquet(spark, parquet_dir)
        assert inspect_record_count(df_pq) == 3

        # Verify staging helper end-to-end on explicit local filesystem URIs.
        staging_local = tmp_path / "staging.parquet"
        cleaned_local = tmp_path / "cleaned.parquet"
        report, staged_uri, cleaned_uri = process_staged_dataset(
            spark=spark,
            input_uri=str(csv_fixture),
            file_format="csv",
            dataset_name="test_fixture_staged",
            source_name="test_fixture",
            city_id="bengaluru",
            staging_uri=staging_local.as_uri(),
            cleaned_uri=cleaned_local.as_uri(),
            quality_report_dir=tmp_path / "quality",
        )
        assert staged_uri == staging_local.as_uri()
        assert cleaned_uri == cleaned_local.as_uri()
        assert staging_local.exists()
        assert cleaned_local.exists()
        assert (tmp_path / "quality" / "test_fixture_staged_quality.json").is_file()
        assert report.row_count == 4

        with pytest.raises(SparkReadError):
            read_csv(spark, tmp_path / "does_not_exist.csv")

    bench = run_benchmark(
        input_csv=csv_fixture,
        work_dir=tmp_path / "bench_spark",
        benchmark_name="fixture_pandas_vs_pyspark",
        group_by_col="station_id",
        include_pyspark=True,
    )
    assert all(r.status == "completed" for r in bench.results)
