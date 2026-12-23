"""Ingestion inventory reporting utilities."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ingestion.metadata import MetadataStore
from ingestion.schemas.dataset_metadata import DatasetMetadata


def build_ingestion_report(
    records: list[DatasetMetadata],
    city_filter: str | None = None,
) -> dict[str, Any]:
    """Aggregate dataset metadata records into an inventory and status summary."""
    download_counts = {
        "downloaded": 0,
        "skipped": 0,
        "failed": 0,
        "unavailable": 0,
        "dry_run": 0,
    }
    validation_counts = {
        "validated": 0,
        "failed": 0,
        "skipped": 0,
        "unavailable": 0,
        "not_run": 0,
    }
    by_source: dict[str, dict[str, int]] = {}

    for rec in records:
        download_counts[rec.download_status] = download_counts.get(rec.download_status, 0) + 1
        validation_counts[rec.validation_status] = (
            validation_counts.get(rec.validation_status, 0) + 1
        )
        src_bucket = by_source.setdefault(
            rec.dataset_source,
            {
                "total": 0,
                "downloaded": 0,
                "validated": 0,
                "skipped": 0,
                "failed": 0,
                "unavailable": 0,
            },
        )
        src_bucket["total"] += 1
        if rec.download_status in src_bucket:
            src_bucket[rec.download_status] += 1
        if rec.validation_status == "validated":
            src_bucket["validated"] += 1

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "city_filter": city_filter,
        "total_records": len(records),
        "download_status_counts": download_counts,
        "validation_status_counts": validation_counts,
        "sources_summary": by_source,
        "datasets": [rec.model_dump() for rec in records],
    }


def generate_and_save_report(
    metadata_store: MetadataStore,
    report_path: Path | None = None,
    city_filter: str | None = None,
    save: bool = True,
) -> dict[str, Any]:
    """Build an ingestion report from stored metadata and optionally write it to JSON."""
    records = metadata_store.list_all(city=city_filter)
    report = build_ingestion_report(records=records, city_filter=city_filter)
    if save and report_path is not None:
        report_path = Path(report_path)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = report_path.with_suffix(".json.part")
        temp_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        temp_path.replace(report_path)
    return report


def format_report_text(report: dict[str, Any]) -> str:
    """Format an ingestion report dictionary for readable CLI output."""
    dl_counts = report.get("download_status_counts", {})
    val_counts = report.get("validation_status_counts", {})
    lines = [
        "=" * 78,
        "Urban Heat Intelligence - Dataset Ingestion Inventory Report",
        f"Generated (UTC): {report.get('generated_at_utc')}",
        f"City Filter    : {report.get('city_filter') or 'all'}",
        f"Total Records  : {report.get('total_records', 0)}",
        "-" * 78,
        (
            "Download Status   -> "
            f"downloaded={dl_counts.get('downloaded', 0)} | "
            f"skipped={dl_counts.get('skipped', 0)} | "
            f"failed={dl_counts.get('failed', 0)} | "
            f"unavailable={dl_counts.get('unavailable', 0)}"
        ),
        (
            "Validation Status -> "
            f"validated={val_counts.get('validated', 0)} | "
            f"failed={val_counts.get('failed', 0)} | "
            f"unavailable={val_counts.get('unavailable', 0)} | "
            f"not_run={val_counts.get('not_run', 0)}"
        ),
        "-" * 78,
    ]
    datasets = report.get("datasets", [])
    if not datasets:
        lines.append("No dataset metadata records found yet.")
    else:
        for item in datasets:
            lines.append(
                f"[{item.get('dataset_source'):<13}] {item.get('dataset_name')} | "
                f"dl={item.get('download_status')} | val={item.get('validation_status')}"
            )
            if item.get("error_message"):
                lines.append(f"                -> {item.get('error_message')}")
    lines.append("=" * 78)
    return "\n".join(lines)
