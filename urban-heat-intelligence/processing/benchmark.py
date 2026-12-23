"""Reproducible benchmark framework comparing pandas vs. PySpark processing."""

from __future__ import annotations

import json
import platform
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from config.loader import get_spark_settings
from processing.spark_session import is_pyspark_available, managed_spark_session


@dataclass
class EngineBenchmarkResult:
    """Measured execution metrics for a single processing engine."""

    engine: str  # "pandas" | "pyspark"
    status: str  # "completed" | "unavailable" | "failed"
    duration_seconds: float | None = None
    input_size_bytes: int = 0
    record_count: int | None = None
    output_size_bytes: int | None = None
    error_message: str | None = None
    configuration_used: dict[str, Any] = field(default_factory=dict)


@dataclass
class BenchmarkReport:
    """Structured comparison report between single-machine pandas and PySpark."""

    benchmark_name: str
    input_path: str
    executed_at_utc: str
    results: list[EngineBenchmarkResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save_json(self, output_path: Path) -> Path:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return target


def _dir_or_file_size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    if path.is_dir():
        return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return 0


def benchmark_pandas_csv(
    input_csv: Path,
    output_csv: Path,
    group_by_col: str | None = None,
) -> EngineBenchmarkResult:
    """Measure pandas CSV read, deduplication, optional grouping, and write."""
    src = Path(input_csv)
    input_bytes = src.stat().st_size
    cfg = {
        "python_version": platform.python_version(),
        "pandas_version": pd.__version__,
    }
    start = time.perf_counter()
    try:
        df = pd.read_csv(src)
        record_count = int(len(df))
        df_clean = df.drop_duplicates()
        if group_by_col and group_by_col in df_clean.columns:
            out_df = df_clean.groupby(group_by_col, as_index=False).size()
        else:
            out_df = df_clean
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        out_df.to_csv(output_csv, index=False)
        duration = round(time.perf_counter() - start, 6)
        return EngineBenchmarkResult(
            engine="pandas",
            status="completed",
            duration_seconds=duration,
            input_size_bytes=input_bytes,
            record_count=record_count,
            output_size_bytes=_dir_or_file_size(output_csv),
            configuration_used=cfg,
        )
    except Exception as exc:
        return EngineBenchmarkResult(
            engine="pandas",
            status="failed",
            input_size_bytes=input_bytes,
            error_message=str(exc),
            configuration_used=cfg,
        )


def benchmark_pyspark_csv(
    input_csv: Path,
    output_parquet_dir: Path,
    group_by_col: str | None = None,
    master: str | None = None,
) -> EngineBenchmarkResult:
    """Measure PySpark CSV read, deduplication, optional grouping, and Parquet write."""
    src = Path(input_csv)
    input_bytes = src.stat().st_size
    spark_cfg = get_spark_settings()
    base_cfg = {
        "python_version": platform.python_version(),
        "spark_master": master or spark_cfg.get("master", "local[*]"),
        "shuffle_partitions": spark_cfg.get("shuffle_partitions", 8),
        "driver_memory": spark_cfg.get("driver_memory", "2g"),
    }

    if not is_pyspark_available():
        return EngineBenchmarkResult(
            engine="pyspark",
            status="unavailable",
            input_size_bytes=input_bytes,
            error_message="PySpark is not installed in the active Python environment.",
            configuration_used=base_cfg,
        )

    start = time.perf_counter()
    try:
        with managed_spark_session(
            app_name="UrbanHeatBenchmark",
            master=master,
            hdfs_settings={"enabled": False, "default_fs": ""},
        ) as spark:
            base_cfg["spark_version"] = spark.version
            df = spark.read.option("header", "true").option("inferSchema", "true").csv(
                src.resolve().as_uri()
            )
            record_count = int(df.count())
            df_clean = df.dropDuplicates()
            if group_by_col and group_by_col in df_clean.columns:
                out_df = df_clean.groupBy(group_by_col).count()
            else:
                out_df = df_clean
            out_dir = Path(output_parquet_dir).resolve()
            out_dir.parent.mkdir(parents=True, exist_ok=True)
            out_df.write.mode("overwrite").parquet(out_dir.as_uri())
            duration = round(time.perf_counter() - start, 6)
            return EngineBenchmarkResult(
                engine="pyspark",
                status="completed",
                duration_seconds=duration,
                input_size_bytes=input_bytes,
                record_count=record_count,
                output_size_bytes=_dir_or_file_size(out_dir),
                configuration_used=base_cfg,
            )
    except Exception as exc:
        return EngineBenchmarkResult(
            engine="pyspark",
            status="failed",
            input_size_bytes=input_bytes,
            error_message=str(exc),
            configuration_used=base_cfg,
        )


def run_benchmark(
    input_csv: Path,
    work_dir: Path,
    benchmark_name: str = "csv_processing_comparison",
    group_by_col: str | None = None,
    include_pyspark: bool = True,
) -> BenchmarkReport:
    """Run reproducible pandas and PySpark benchmarks and return a BenchmarkReport."""
    work = Path(work_dir)
    results = [
        benchmark_pandas_csv(
            input_csv=input_csv,
            output_csv=work / "pandas_out.csv",
            group_by_col=group_by_col,
        )
    ]
    if include_pyspark:
        results.append(
            benchmark_pyspark_csv(
                input_csv=input_csv,
                output_parquet_dir=work / "pyspark_out.parquet",
                group_by_col=group_by_col,
            )
        )
    return BenchmarkReport(
        benchmark_name=benchmark_name,
        input_path=str(input_csv),
        executed_at_utc=datetime.now(timezone.utc).isoformat(),
        results=results,
    )
