"""Reusable Apache Spark / PySpark session factory for Urban Heat Intelligence."""

from __future__ import annotations

import importlib
import importlib.util
import logging
from contextlib import contextmanager
from typing import Any, Iterator

from config.loader import get_hdfs_settings, get_spark_settings, resolve_project_path
from config.logging_config import setup_logging


class SparkUnavailableError(RuntimeError):
    """Raised when PySpark cannot be imported or initialized in the current Python."""


def is_pyspark_available() -> bool:
    """Return True if `pyspark` can be located in the active Python environment."""
    return importlib.util.find_spec("pyspark") is not None


def build_spark_conf_dict(
    spark_settings: dict[str, Any] | None = None,
    hdfs_settings: dict[str, Any] | None = None,
    app_name: str | None = None,
    master: str | None = None,
) -> dict[str, str]:
    """Assemble Spark configuration key-value pairs from YAML/.env settings."""
    spark_cfg = spark_settings or get_spark_settings()
    hdfs_cfg = hdfs_settings or get_hdfs_settings()

    local_dir = resolve_project_path(spark_cfg.get("local_dir", "data/processed/spark_tmp"))
    local_dir.mkdir(parents=True, exist_ok=True)

    conf: dict[str, str] = {
        "spark.app.name": str(app_name or spark_cfg.get("app_name", "UrbanHeatIntelligence")),
        "spark.master": str(master or spark_cfg.get("master", "local[*]")),
        "spark.driver.memory": str(spark_cfg.get("driver_memory", "2g")),
        "spark.executor.memory": str(spark_cfg.get("executor_memory", "2g")),
        "spark.sql.shuffle.partitions": str(spark_cfg.get("shuffle_partitions", 8)),
        "spark.sql.session.timeZone": str(spark_cfg.get("timezone", "UTC")),
        "spark.sql.parquet.compression.codec": str(
            spark_cfg.get("parquet_compression", "snappy")
        ),
        "spark.local.dir": str(local_dir),
    }

    default_fs = str(hdfs_cfg.get("default_fs", "")).strip()
    if hdfs_cfg.get("enabled", True) and default_fs:
        conf["spark.hadoop.fs.defaultFS"] = default_fs

    return conf


def create_spark_session(
    app_name: str | None = None,
    master: str | None = None,
    spark_settings: dict[str, Any] | None = None,
    hdfs_settings: dict[str, Any] | None = None,
    extra_conf: dict[str, str] | None = None,
    logger: logging.Logger | None = None,
) -> Any:
    """Create and configure a SparkSession backed by project YAML settings."""
    log = logger or setup_logging("urban_heat_intelligence.spark")
    if not is_pyspark_available():
        raise SparkUnavailableError(
            "PySpark is not installed in the active Python environment. "
            "On Ubuntu WSL2, activate /home/mahi/.venvs/spark-py312 (Python 3.12 + PySpark 3.5.10)."
        )

    spark_cfg = spark_settings or get_spark_settings()
    conf_dict = build_spark_conf_dict(
        spark_settings=spark_cfg,
        hdfs_settings=hdfs_settings,
        app_name=app_name,
        master=master,
    )
    if extra_conf:
        conf_dict.update(extra_conf)

    pyspark_sql = importlib.import_module("pyspark.sql")
    SparkSession = pyspark_sql.SparkSession

    builder = SparkSession.builder
    for key, val in conf_dict.items():
        builder = builder.config(key, val)

    try:
        spark = builder.getOrCreate()
    except Exception as exc:
        raise SparkUnavailableError(
            f"Failed to start SparkSession (check JAVA_HOME and SPARK_HOME): {exc}"
        ) from exc

    log_level = str(spark_cfg.get("log_level", "WARN")).upper()
    spark.sparkContext.setLogLevel(log_level)
    log.info(
        "SparkSession active | app=%s | master=%s | version=%s",
        conf_dict["spark.app.name"],
        conf_dict["spark.master"],
        spark.version,
    )
    return spark


def stop_spark_session(spark: Any, logger: logging.Logger | None = None) -> None:
    """Gracefully stop a SparkSession if active."""
    if spark is None:
        return
    log = logger or setup_logging("urban_heat_intelligence.spark")
    try:
        spark.stop()
        log.info("SparkSession stopped cleanly.")
    except Exception as exc:
        log.warning("Error while stopping SparkSession: %s", exc)


@contextmanager
def managed_spark_session(
    app_name: str | None = None,
    master: str | None = None,
    spark_settings: dict[str, Any] | None = None,
    hdfs_settings: dict[str, Any] | None = None,
    extra_conf: dict[str, str] | None = None,
    logger: logging.Logger | None = None,
) -> Iterator[Any]:
    """Context manager ensuring SparkSession shuts down cleanly on exit."""
    spark = create_spark_session(
        app_name=app_name,
        master=master,
        spark_settings=spark_settings,
        hdfs_settings=hdfs_settings,
        extra_conf=extra_conf,
        logger=logger,
    )
    try:
        yield spark
    finally:
        stop_spark_session(spark, logger=logger)
