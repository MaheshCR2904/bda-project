"""Structural Spark DataFrame cleaning and standardization helpers (Phase 3)."""

from __future__ import annotations

import importlib
import re
from datetime import datetime, timezone
from typing import Any, Sequence

_COL_CLEAN_RE = re.compile(r"[^a-z0-9_]+")


def standardize_column_names(df: Any) -> Any:
    """Normalize DataFrame column names to lowercase snake_case."""
    renamed = df
    for col_name in df.columns:
        normalized = _COL_CLEAN_RE.sub("_", col_name.strip().lower()).strip("_")
        if normalized and normalized != col_name:
            renamed = renamed.withColumnRenamed(col_name, normalized)
    return renamed


def drop_exact_duplicates(df: Any, subset: Sequence[str] | None = None) -> Any:
    """Remove duplicate records globally or over a key column subset."""
    if subset:
        valid = [c for c in subset if c in df.columns]
        return df.dropDuplicates(valid) if valid else df.dropDuplicates()
    return df.dropDuplicates()


def cast_columns(df: Any, type_map: dict[str, str]) -> Any:
    """Cast existing columns to target Spark SQL types."""
    F = importlib.import_module("pyspark.sql.functions")
    result = df
    for col_name, target_type in type_map.items():
        if col_name in result.columns:
            result = result.withColumn(col_name, F.col(col_name).cast(target_type))
    return result


def parse_date_columns(
    df: Any,
    date_columns: Sequence[str],
    date_format: str = "yyyy-MM-dd",
) -> Any:
    """Parse string date columns into Spark DateType using `date_format`."""
    F = importlib.import_module("pyspark.sql.functions")
    result = df
    for col_name in date_columns:
        if col_name in result.columns:
            result = result.withColumn(
                col_name, F.to_date(F.col(col_name).cast("string"), date_format)
            )
    return result


def add_lineage_columns(df: Any, source_name: str, city_id: str) -> Any:
    """Attach technical lineage metadata columns without altering scientific values."""
    F = importlib.import_module("pyspark.sql.functions")
    ts = datetime.now(timezone.utc).isoformat()
    return (
        df.withColumn("_dataset_source", F.lit(source_name))
        .withColumn("_city_id", F.lit(city_id))
        .withColumn("_staged_at_utc", F.lit(ts))
    )
