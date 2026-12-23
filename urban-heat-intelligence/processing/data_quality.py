"""Reusable Spark DataFrame data-quality validation framework."""

from __future__ import annotations

import importlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence


@dataclass
class DataQualityReport:
    """Structured technical data-quality report for a Spark DataFrame."""

    dataset_name: str
    checked_at_utc: str
    passed: bool
    row_count: int
    column_count: int
    missing_columns: list[str] = field(default_factory=list)
    type_mismatches: dict[str, dict[str, str]] = field(default_factory=dict)
    null_counts: dict[str, int] = field(default_factory=dict)
    duplicate_count: int = 0
    invalid_date_counts: dict[str, int] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save_json(self, output_path: Path) -> Path:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path


def _type_matches(actual_type: str, expected_type: str) -> bool:
    actual = actual_type.strip().lower()
    expected = expected_type.strip().lower()
    aliases = {
        "int": {"int", "integer", "bigint", "long", "smallint", "tinyint"},
        "integer": {"int", "integer", "bigint", "long"},
        "long": {"bigint", "long", "int"},
        "float": {"float", "double", "decimal"},
        "double": {"double", "float", "decimal"},
        "string": {"string", "varchar"},
        "str": {"string", "varchar"},
        "bool": {"boolean", "bool"},
        "boolean": {"boolean", "bool"},
        "date": {"date"},
        "timestamp": {"timestamp"},
    }
    if actual == expected:
        return True
    return actual in aliases.get(expected, {expected})


def run_quality_checks(
    df: Any,
    dataset_name: str,
    required_columns: Sequence[str] = (),
    expected_types: dict[str, str] | None = None,
    date_columns: Sequence[str] = (),
    date_format: str = "yyyy-MM-dd",
    duplicate_subset: Sequence[str] | None = None,
    allow_empty: bool = False,
) -> DataQualityReport:
    """Execute technical data-quality checks on a Spark DataFrame."""
    F = importlib.import_module("pyspark.sql.functions")

    actual_columns = list(df.columns)
    actual_types = {field.name: field.dataType.simpleString() for field in df.schema.fields}
    row_count = int(df.count())
    issues: list[str] = []

    if row_count == 0 and not allow_empty:
        issues.append("Dataset is empty (0 rows).")

    missing_columns = [col for col in required_columns if col not in actual_columns]
    if missing_columns:
        issues.append(f"Missing required columns: {missing_columns}")

    type_mismatches: dict[str, dict[str, str]] = {}
    if expected_types:
        for col, expected in expected_types.items():
            if col not in actual_types:
                continue
            actual = actual_types[col]
            if not _type_matches(actual, expected):
                type_mismatches[col] = {"expected": expected, "actual": actual}
        if type_mismatches:
            issues.append(f"Column type mismatches detected: {list(type_mismatches.keys())}")

    null_counts: dict[str, int] = {}
    if actual_columns and row_count > 0:
        agg_exprs = [
            F.sum(F.when(F.col(c).isNull(), 1).otherwise(0)).alias(c)
            for c in actual_columns
        ]
        null_row = df.agg(*agg_exprs).collect()[0]
        for c in actual_columns:
            cnt = int(null_row[c] or 0)
            null_counts[c] = cnt
            if c in required_columns and cnt > 0:
                issues.append(f"Required column '{c}' contains {cnt} null value(s).")
    else:
        null_counts = {c: 0 for c in actual_columns}

    duplicate_count = 0
    if row_count > 0:
        if duplicate_subset:
            valid_subset = [c for c in duplicate_subset if c in actual_columns]
            if valid_subset:
                distinct_count = int(df.select(*valid_subset).distinct().count())
                duplicate_count = row_count - distinct_count
        else:
            distinct_count = int(df.distinct().count())
            duplicate_count = row_count - distinct_count
        if duplicate_count > 0:
            issues.append(f"Detected {duplicate_count} duplicate record(s).")

    invalid_date_counts: dict[str, int] = {}
    for dcol in date_columns:
        if dcol not in actual_columns or row_count == 0:
            continue
        parsed = F.to_date(F.col(dcol).cast("string"), date_format)
        invalid_cnt = int(
            df.filter(F.col(dcol).isNotNull() & parsed.isNull()).count()
        )
        invalid_date_counts[dcol] = invalid_cnt
        if invalid_cnt > 0:
            issues.append(
                f"Column '{dcol}' has {invalid_cnt} invalid date value(s) for format '{date_format}'."
            )

    passed = (
        (row_count > 0 or allow_empty)
        and len(missing_columns) == 0
        and len(type_mismatches) == 0
        and all(v == 0 for v in invalid_date_counts.values())
    )

    return DataQualityReport(
        dataset_name=dataset_name,
        checked_at_utc=datetime.now(timezone.utc).isoformat(),
        passed=passed,
        row_count=row_count,
        column_count=len(actual_columns),
        missing_columns=missing_columns,
        type_mismatches=type_mismatches,
        null_counts=null_counts,
        duplicate_count=duplicate_count,
        invalid_date_counts=invalid_date_counts,
        issues=issues,
    )
