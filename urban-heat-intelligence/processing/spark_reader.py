"""Reusable Spark DataFrame readers and schema/count inspection helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from config.loader import get_hdfs_settings


class SparkReadError(RuntimeError):
    """Raised when a Spark dataset read fails due to missing files or invalid schema."""


def normalize_source_uri(source_path: str | Path, default_fs: str | None = None) -> str:
    """Normalize local paths and HDFS URIs for Spark readers."""
    raw = str(source_path).strip()
    if raw.startswith(("hdfs://", "file://", "s3a://")):
        return raw
    hdfs_cfg = get_hdfs_settings()
    base_path = str(hdfs_cfg.get("base_path", "/user/urban_heat_intelligence")).rstrip("/")
    if raw.startswith(base_path) or raw.startswith("/user/"):
        fs = (default_fs or str(hdfs_cfg.get("default_fs", "hdfs://localhost:9000"))).rstrip("/")
        return f"{fs}{raw}"
    return Path(raw).resolve().as_uri()


def _ensure_local_exists_if_local(source_path: str | Path) -> None:
    raw = str(source_path).strip()
    if raw.startswith(("hdfs://", "file://", "s3a://")):
        return
    base_path = str(get_hdfs_settings().get("base_path", "/user/urban_heat_intelligence")).rstrip("/")
    if raw.startswith(base_path) or raw.startswith("/user/"):
        return
    candidate = Path(raw)
    if not candidate.exists():
        raise SparkReadError(f"Local input path does not exist: {candidate}")


def read_csv(
    spark: Any,
    path: str | Path,
    header: bool = True,
    infer_schema: bool = True,
    schema: Any = None,
    **options: Any,
) -> Any:
    """Read a CSV file or directory into a Spark DataFrame."""
    _ensure_local_exists_if_local(path)
    uri = normalize_source_uri(path)
    reader = spark.read.option("header", str(header).lower())
    if schema is not None:
        reader = reader.schema(schema)
    else:
        reader = reader.option("inferSchema", str(infer_schema).lower())
    for key, val in options.items():
        reader = reader.option(key, val)
    try:
        return reader.csv(uri)
    except Exception as exc:
        raise SparkReadError(f"Failed to read CSV from '{uri}': {exc}") from exc


def read_json(
    spark: Any,
    path: str | Path,
    multiline: bool = True,
    schema: Any = None,
    **options: Any,
) -> Any:
    """Read a JSON/NDJSON file or directory into a Spark DataFrame."""
    _ensure_local_exists_if_local(path)
    uri = normalize_source_uri(path)
    reader = spark.read.option("multiLine", str(multiline).lower())
    if schema is not None:
        reader = reader.schema(schema)
    for key, val in options.items():
        reader = reader.option(key, val)
    try:
        return reader.json(uri)
    except Exception as exc:
        raise SparkReadError(f"Failed to read JSON from '{uri}': {exc}") from exc


def read_parquet(spark: Any, path: str | Path, **options: Any) -> Any:
    """Read a Parquet dataset from local storage or HDFS."""
    _ensure_local_exists_if_local(path)
    uri = normalize_source_uri(path)
    reader = spark.read
    for key, val in options.items():
        reader = reader.option(key, val)
    try:
        return reader.parquet(uri)
    except Exception as exc:
        raise SparkReadError(f"Failed to read Parquet from '{uri}': {exc}") from exc


def read_dataset(
    spark: Any,
    path: str | Path,
    file_format: str,
    **options: Any,
) -> Any:
    """Dispatch Spark DataFrame reading based on format (`csv`, `json`, `parquet`)."""
    fmt = file_format.strip().lower()
    if fmt == "csv":
        return read_csv(spark, path, **options)
    if fmt in {"json", "geojson"}:
        return read_json(spark, path, **options)
    if fmt == "parquet":
        return read_parquet(spark, path, **options)
    raise SparkReadError(f"Unsupported Spark reader format: '{file_format}'")


def inspect_schema(df: Any) -> list[dict[str, Any]]:
    """Return a JSON-serializable summary of DataFrame columns and Spark types."""
    return [
        {
            "name": field.name,
            "data_type": field.dataType.simpleString(),
            "nullable": bool(field.nullable),
        }
        for field in df.schema.fields
    ]


def inspect_record_count(df: Any) -> int:
    """Return the exact record count of a Spark DataFrame."""
    return int(df.count())
