"""Phase 2 Ingestion-to-HDFS and Phase 3 Spark staging/cleaning pipeline."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.loader import (
    get_hdfs_settings,
    get_ingestion_settings,
    get_processing_settings,
    get_spark_settings,
    resolve_project_path,
)
from config.logging_config import setup_logging
from ingestion.metadata import MetadataStore
from ingestion.schemas.dataset_metadata import DatasetMetadata
from ingestion.validators import compute_sha256
from processing.data_quality import DataQualityReport, run_quality_checks
from processing.hdfs_client import HDFSClient
from processing.spark_reader import read_dataset
from processing.spark_session import managed_spark_session
from processing.spark_writer import write_to_hdfs
from processing.transformations import (
    add_lineage_columns,
    drop_exact_duplicates,
    standardize_column_names,
)


@dataclass
class PipelineDatasetResult:
    """Outcome of syncing and processing a single validated Phase 2 dataset."""

    dataset_name: str
    dataset_source: str
    city: str
    hdfs_upload_status: str  # "uploaded" | "skipped_duplicate" | "rejected" | "failed" | "unavailable"
    hdfs_raw_path: str | None = None
    hdfs_staging_path: str | None = None
    hdfs_cleaned_path: str | None = None
    quality_passed: bool | None = None
    row_count: int | None = None
    error_message: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def sync_validated_to_hdfs(
    metadata_store: MetadataStore | None = None,
    hdfs_client: HDFSClient | None = None,
    source_filter: str | None = None,
    city_filter: str | None = None,
    overwrite: bool = False,
    logger: logging.Logger | None = None,
) -> list[PipelineDatasetResult]:
    """Upload validated Phase 2 raw files to HDFS `raw/` while preserving local originals.

    Unvalidated or failed downloads are rejected and never uploaded as valid raw datasets.
    """
    log = logger or setup_logging("urban_heat_intelligence.pipeline")
    ingestion_cfg = get_ingestion_settings()
    hdfs_cfg = get_hdfs_settings()
    store = metadata_store or MetadataStore(
        resolve_project_path(ingestion_cfg.get("metadata_dir", "data/raw/metadata"))
    )
    client = hdfs_client or HDFSClient(hdfs_config=hdfs_cfg, logger=log)
    raw_base = str(
        hdfs_cfg.get("directories", {}).get("raw", "/user/urban_heat_intelligence/raw")
    ).rstrip("/")

    records = store.list_all(source=source_filter, city=city_filter)
    results: list[PipelineDatasetResult] = []

    for rec in records:
        if rec.validation_status != "validated" or rec.download_status not in {
            "downloaded",
            "skipped",
        }:
            log.warning(
                "Skipping unvalidated dataset '%s' (dl=%s, val=%s).",
                rec.dataset_name,
                rec.download_status,
                rec.validation_status,
            )
            results.append(
                PipelineDatasetResult(
                    dataset_name=rec.dataset_name,
                    dataset_source=rec.dataset_source,
                    city=rec.city,
                    hdfs_upload_status="rejected",
                    error_message=(
                        f"Dataset not validated (download={rec.download_status}, "
                        f"validation={rec.validation_status})."
                    ),
                )
            )
            continue

        local_file = (
            resolve_project_path(rec.local_file_path) if rec.local_file_path else None
        )
        if local_file is None or not local_file.is_file():
            results.append(
                PipelineDatasetResult(
                    dataset_name=rec.dataset_name,
                    dataset_source=rec.dataset_source,
                    city=rec.city,
                    hdfs_upload_status="failed",
                    error_message=f"Local file missing: {rec.local_file_path}",
                )
            )
            continue

        if rec.sha256_checksum:
            actual_sha = compute_sha256(local_file)
            if actual_sha != rec.sha256_checksum:
                results.append(
                    PipelineDatasetResult(
                        dataset_name=rec.dataset_name,
                        dataset_source=rec.dataset_source,
                        city=rec.city,
                        hdfs_upload_status="rejected",
                        error_message="Local file SHA-256 checksum mismatch against Phase 2 metadata.",
                    )
                )
                continue

        hdfs_target = f"{raw_base}/{rec.dataset_source}/{rec.city}/{local_file.name}"
        upload_res = client.upload_file(
            local_path=local_file,
            hdfs_path=hdfs_target,
            overwrite=overwrite,
        )

        if upload_res.success:
            status_label = "skipped_duplicate" if upload_res.status == "skipped" else "uploaded"
            updated_extra = dict(rec.extra)
            updated_extra["hdfs_upload"] = {
                "status": status_label,
                "hdfs_path": upload_res.path,
                "hdfs_uri": client.to_uri(upload_res.path),
                "sha256_checksum": rec.sha256_checksum,
                "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            }
            updated_rec = rec.model_copy(update={"extra": updated_extra})
            store.save(updated_rec)

            results.append(
                PipelineDatasetResult(
                    dataset_name=rec.dataset_name,
                    dataset_source=rec.dataset_source,
                    city=rec.city,
                    hdfs_upload_status=status_label,
                    hdfs_raw_path=upload_res.path,
                    details=upload_res.details,
                )
            )
        else:
            results.append(
                PipelineDatasetResult(
                    dataset_name=rec.dataset_name,
                    dataset_source=rec.dataset_source,
                    city=rec.city,
                    hdfs_upload_status="unavailable"
                    if upload_res.status == "unavailable"
                    else "failed",
                    hdfs_raw_path=hdfs_target,
                    error_message=upload_res.message,
                )
            )

    return results


def process_staged_dataset(
    spark: Any,
    input_uri: str,
    file_format: str,
    dataset_name: str,
    source_name: str,
    city_id: str,
    staging_uri: str,
    cleaned_uri: str,
    required_columns: tuple[str, ...] = (),
    date_columns: tuple[str, ...] = (),
    quality_report_dir: Path | None = None,
) -> tuple[DataQualityReport, str, str]:
    """Read raw data in Spark, run quality checks, write staging/cleaned Parquet."""
    df = read_dataset(spark, input_uri, file_format=file_format)
    df_std = standardize_column_names(df)

    report = run_quality_checks(
        df=df_std,
        dataset_name=dataset_name,
        required_columns=required_columns,
        date_columns=date_columns,
    )
    if quality_report_dir is not None:
        report.save_json(Path(quality_report_dir) / f"{dataset_name}_quality.json")

    staged_df = add_lineage_columns(df_std, source_name=source_name, city_id=city_id)
    staged_out = write_to_hdfs(staged_df, staging_uri, file_format="parquet")

    cleaned_df = drop_exact_duplicates(staged_df)
    cleaned_out = write_to_hdfs(cleaned_df, cleaned_uri, file_format="parquet")
    return report, staged_out, cleaned_out


def run_phase3_pipeline(
    source_filter: str | None = None,
    city_filter: str | None = None,
    overwrite_hdfs: bool = False,
) -> dict[str, Any]:
    """Execute end-to-end Phase 3 sync (Phase 2 -> HDFS raw -> Spark -> staging/cleaned)."""
    log = setup_logging("urban_heat_intelligence.pipeline")
    hdfs_cfg = get_hdfs_settings()
    spark_cfg = get_spark_settings()
    proc_cfg = get_processing_settings()
    quality_dir = resolve_project_path(proc_cfg.get("quality_reports_dir", "logs/quality"))

    sync_results = sync_validated_to_hdfs(
        source_filter=source_filter,
        city_filter=city_filter,
        overwrite=overwrite_hdfs,
        logger=log,
    )

    tabular_results: list[dict[str, Any]] = []
    tabular_candidates = [
        r
        for r in sync_results
        if r.hdfs_upload_status in {"uploaded", "skipped_duplicate"} and r.hdfs_raw_path
    ]

    if tabular_candidates:
        store = MetadataStore(
            resolve_project_path(
                get_ingestion_settings().get("metadata_dir", "data/raw/metadata")
            )
        )
        records_by_name: dict[str, DatasetMetadata] = {
            m.dataset_name: m for m in store.list_all(source=source_filter, city=city_filter)
        }
        staging_base = str(
            hdfs_cfg.get("directories", {}).get(
                "staging", "/user/urban_heat_intelligence/staging"
            )
        ).rstrip("/")
        cleaned_base = str(
            hdfs_cfg.get("directories", {}).get(
                "cleaned", "/user/urban_heat_intelligence/cleaned"
            )
        ).rstrip("/")

        with managed_spark_session(spark_settings=spark_cfg, hdfs_settings=hdfs_cfg, logger=log) as spark:
            for item in tabular_candidates:
                meta = records_by_name.get(item.dataset_name)
                fmt = (meta.file_format if meta and meta.file_format else "").lower()
                if fmt not in {"csv", "json", "geojson", "parquet"}:
                    continue
                staging_path = f"{staging_base}/{item.dataset_source}/{item.city}/{item.dataset_name}.parquet"
                cleaned_path = f"{cleaned_base}/{item.dataset_source}/{item.city}/{item.dataset_name}.parquet"
                report, staged_uri, cleaned_uri = process_staged_dataset(
                    spark=spark,
                    input_uri=item.hdfs_raw_path or "",
                    file_format=fmt,
                    dataset_name=item.dataset_name,
                    source_name=item.dataset_source,
                    city_id=item.city,
                    staging_uri=staging_path,
                    cleaned_uri=cleaned_path,
                    quality_report_dir=quality_dir,
                )
                tabular_results.append(
                    {
                        "dataset_name": item.dataset_name,
                        "quality_passed": report.passed,
                        "row_count": report.row_count,
                        "staging_uri": staged_uri,
                        "cleaned_uri": cleaned_uri,
                    }
                )

    return {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "hdfs_sync_count": len(sync_results),
        "hdfs_sync_results": [asdict(r) for r in sync_results],
        "spark_processed_count": len(tabular_results),
        "spark_processed_results": tabular_results,
    }
