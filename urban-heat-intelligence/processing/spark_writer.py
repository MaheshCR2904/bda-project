"""Reusable Spark DataFrame writers for local storage and Hadoop HDFS."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from config.loader import get_hdfs_settings, get_spark_settings


class SparkWriteError(RuntimeError):
    """Raised when writing a Spark DataFrame fails."""


def normalize_target_uri(
    target_path: str | Path,
    default_fs: str | None = None,
    force_hdfs: bool = False,
) -> str:
    """Normalize local output paths (creating parent dirs) or HDFS URIs."""
    raw = str(target_path).strip()
    if raw.startswith(("hdfs://", "file://", "s3a://")):
        return raw
    hdfs_cfg = get_hdfs_settings()
    base_path = str(hdfs_cfg.get("base_path", "/user/urban_heat_intelligence")).rstrip("/")
    if force_hdfs or raw.startswith(base_path) or raw.startswith("/user/"):
        fs = (default_fs or str(hdfs_cfg.get("default_fs", "hdfs://localhost:9000"))).rstrip("/")
        rel = raw if raw.startswith("/") else f"{base_path}/{raw}"
        return f"{fs}{rel}"
    resolved = Path(raw).resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved.as_uri()


def write_parquet(
    df: Any,
    output_path: str | Path,
    mode: str = "overwrite",
    partition_by: Sequence[str] | None = None,
    compression: str | None = None,
    default_fs: str | None = None,
) -> str:
    """Write a Spark DataFrame in Parquet format and return the target URI."""
    codec = compression or str(get_spark_settings().get("parquet_compression", "snappy"))
    uri = normalize_target_uri(output_path, default_fs=default_fs)
    try:
        writer = df.write.mode(mode).option("compression", codec)
        if partition_by:
            writer = writer.partitionBy(*partition_by)
        writer.parquet(uri)
        return uri
    except Exception as exc:
        raise SparkWriteError(f"Failed to write Parquet to '{uri}': {exc}") from exc


def write_csv(
    df: Any,
    output_path: str | Path,
    mode: str = "overwrite",
    header: bool = True,
    default_fs: str | None = None,
) -> str:
    """Write a Spark DataFrame in CSV format and return the target URI."""
    uri = normalize_target_uri(output_path, default_fs=default_fs)
    try:
        df.write.mode(mode).option("header", str(header).lower()).csv(uri)
        return uri
    except Exception as exc:
        raise SparkWriteError(f"Failed to write CSV to '{uri}': {exc}") from exc


def write_json(
    df: Any,
    output_path: str | Path,
    mode: str = "overwrite",
    default_fs: str | None = None,
) -> str:
    """Write a Spark DataFrame in JSON format and return the target URI."""
    uri = normalize_target_uri(output_path, default_fs=default_fs)
    try:
        df.write.mode(mode).json(uri)
        return uri
    except Exception as exc:
        raise SparkWriteError(f"Failed to write JSON to '{uri}': {exc}") from exc


def write_to_hdfs(
    df: Any,
    hdfs_path: str,
    file_format: str = "parquet",
    mode: str = "overwrite",
    partition_by: Sequence[str] | None = None,
    default_fs: str | None = None,
) -> str:
    """Write a Spark DataFrame to an HDFS path (or explicit file:// URI) in the requested format."""
    target_uri = normalize_target_uri(
        hdfs_path,
        default_fs=default_fs,
        force_hdfs=not str(hdfs_path).strip().startswith(("file://", "/tmp/", "/mnt/")),
    )

    fmt = file_format.strip().lower()
    if fmt == "parquet":
        return write_parquet(
            df, target_uri, mode=mode, partition_by=partition_by, default_fs=default_fs
        )
    if fmt == "csv":
        return write_csv(df, target_uri, mode=mode, default_fs=default_fs)
    if fmt == "json":
        return write_json(df, target_uri, mode=mode, default_fs=default_fs)
    raise SparkWriteError(f"Unsupported HDFS output format: '{file_format}'")
