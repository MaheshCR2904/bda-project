"""File integrity, format plausibility, and filename safety validators."""

from __future__ import annotations

import csv
import hashlib
import importlib
import importlib.util
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_HTML_MARKERS = (b"<!doctype html", b"<html", b"<head>", b"<title>", b"<body")
_TIFF_MAGICS = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
_NETCDF_MAGICS = (b"CDF\x01", b"CDF\x02", b"\x89HDF\r\n\x1a\n")


@dataclass
class ValidationResult:
    """Outcome of validating a downloaded file."""

    is_valid: bool
    status: str  # "validated" | "failed"
    reason: str
    details: dict[str, Any] = field(default_factory=dict)


def sanitize_filename(raw_name: str) -> str:
    """Convert an arbitrary filename into a safe basename with no path traversal."""
    base = Path(raw_name).name.replace("..", "_")
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        return "downloaded_dataset.dat"
    return cleaned[:180]


def compute_sha256(file_path: Path, chunk_size: int = 65536) -> str:
    """Compute SHA-256 hex digest using streaming reads."""
    digest = hashlib.sha256()
    with Path(file_path).open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def is_html_error_payload(file_path: Path, sniff_bytes: int = 1024) -> bool:
    """Detect HTML error/login pages masquerading as dataset files."""
    with Path(file_path).open("rb") as handle:
        head = handle.read(sniff_bytes).lstrip().lower()
    return any(head.startswith(marker) or marker in head[:256] for marker in _HTML_MARKERS)


def validate_file_size(
    file_path: Path,
    expected_content_length: int | None = None,
    max_file_size_bytes: int | None = None,
) -> ValidationResult:
    """Verify file exists, is non-empty, matches Content-Length, and respects max limit."""
    path = Path(file_path)
    if not path.is_file():
        return ValidationResult(False, "failed", f"File does not exist: {path}")

    size = path.stat().st_size
    if size <= 0:
        return ValidationResult(False, "failed", "Downloaded file is empty (0 bytes).")

    if max_file_size_bytes is not None and size > max_file_size_bytes:
        return ValidationResult(
            False,
            "failed",
            f"File size ({size} bytes) exceeds maximum allowed ({max_file_size_bytes} bytes).",
        )

    if expected_content_length is not None and expected_content_length > 0:
        if size != expected_content_length:
            return ValidationResult(
                False,
                "failed",
                f"Downloaded size ({size} bytes) does not match Content-Length ({expected_content_length} bytes).",
            )

    return ValidationResult(True, "validated", "File size verified.", {"file_size_bytes": size})


def validate_json_file(file_path: Path) -> ValidationResult:
    """Verify file is valid non-HTML JSON."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of JSON.")
    try:
        parsed = json.loads(Path(file_path).read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return ValidationResult(False, "failed", f"Invalid JSON content: {exc}")

    if not isinstance(parsed, (dict, list)):
        return ValidationResult(False, "failed", "JSON root must be an object or array.")
    return ValidationResult(True, "validated", "Valid JSON payload.")


def validate_csv_file(file_path: Path) -> ValidationResult:
    """Verify file is readable non-HTML CSV with at least one row."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of CSV.")
    try:
        with Path(file_path).open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle)
            rows = []
            for idx, row in enumerate(reader):
                rows.append(row)
                if idx >= 4:
                    break
    except (UnicodeDecodeError, csv.Error) as exc:
        return ValidationResult(False, "failed", f"Invalid CSV content: {exc}")

    if not rows or all(not any(cell.strip() for cell in row) for row in rows):
        return ValidationResult(False, "failed", "CSV file contains no readable rows.")
    return ValidationResult(True, "validated", "Valid CSV structure.")


def validate_zip_file(file_path: Path) -> ValidationResult:
    """Verify ZIP archive integrity and non-empty contents."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of ZIP archive.")
    path = Path(file_path)
    if not zipfile.is_zipfile(path):
        return ValidationResult(False, "failed", "File is not a valid ZIP archive.")
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            if not names:
                return ValidationResult(False, "failed", "ZIP archive contains no files.")
            bad_member = zf.testzip()
            if bad_member is not None:
                return ValidationResult(
                    False, "failed", f"Corrupt member in ZIP archive: {bad_member}"
                )
    except zipfile.BadZipFile as exc:
        return ValidationResult(False, "failed", f"Corrupt ZIP archive: {exc}")

    return ValidationResult(
        True,
        "validated",
        "ZIP archive integrity verified.",
        {"member_count": len(names)},
    )


def validate_geotiff_file(file_path: Path) -> ValidationResult:
    """Validate GeoTIFF using rasterio when installed; otherwise verify TIFF magic bytes."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of GeoTIFF.")

    with Path(file_path).open("rb") as handle:
        magic = handle.read(4)
    if magic not in _TIFF_MAGICS:
        return ValidationResult(False, "failed", "File does not start with a valid TIFF magic header.")

    if importlib.util.find_spec("rasterio") is None:
        return ValidationResult(
            True,
            "validated",
            "TIFF header verified (full GeoTIFF band/CRS check skipped because rasterio is not installed).",
            {"rasterio_installed": False},
        )

    rasterio = importlib.import_module("rasterio")
    try:
        with rasterio.open(file_path) as dataset:
            if dataset.count < 1 or dataset.width <= 0 or dataset.height <= 0:
                return ValidationResult(False, "failed", "GeoTIFF has empty raster dimensions.")
            return ValidationResult(
                True,
                "validated",
                "GeoTIFF validated with rasterio.",
                {
                    "rasterio_installed": True,
                    "bands": dataset.count,
                    "width": dataset.width,
                    "height": dataset.height,
                    "crs": str(dataset.crs) if dataset.crs else None,
                },
            )
    except Exception as exc:
        return ValidationResult(False, "failed", f"GeoTIFF validation via rasterio failed: {exc}")


def validate_netcdf_file(file_path: Path) -> ValidationResult:
    """Validate NetCDF classic or NetCDF4/HDF5 magic bytes and reject HTML."""
    if is_html_error_payload(file_path):
        return ValidationResult(False, "failed", "Received HTML payload instead of NetCDF.")
    with Path(file_path).open("rb") as handle:
        magic = handle.read(8)
    if not any(magic.startswith(sig) for sig in _NETCDF_MAGICS):
        return ValidationResult(
            False, "failed", "File does not match NetCDF/HDF5 binary signature."
        )
    return ValidationResult(True, "validated", "NetCDF binary signature verified.")


def validate_downloaded_file(
    file_path: Path,
    expected_format: str,
    expected_content_length: int | None = None,
    max_file_size_bytes: int | None = None,
) -> ValidationResult:
    """Run size, HTML-rejection, and format plausibility checks on a downloaded file."""
    size_check = validate_file_size(
        file_path=file_path,
        expected_content_length=expected_content_length,
        max_file_size_bytes=max_file_size_bytes,
    )
    if not size_check.is_valid:
        return size_check

    fmt = expected_format.strip().lower()
    if fmt in {"json", "geojson"}:
        fmt_check = validate_json_file(file_path)
    elif fmt == "csv":
        fmt_check = validate_csv_file(file_path)
    elif fmt == "zip":
        fmt_check = validate_zip_file(file_path)
    elif fmt in {"tif", "tiff", "geotiff"}:
        fmt_check = validate_geotiff_file(file_path)
    elif fmt in {"nc", "netcdf", "hdf", "hdf5"}:
        fmt_check = validate_netcdf_file(file_path)
    else:
        if is_html_error_payload(file_path):
            return ValidationResult(
                False, "failed", f"Received HTML error page instead of {expected_format}."
            )
        fmt_check = ValidationResult(True, "validated", f"Non-HTML binary/text check passed for {fmt}.")

    if not fmt_check.is_valid:
        return fmt_check

    merged_details = {**size_check.details, **fmt_check.details}
    return ValidationResult(True, "validated", fmt_check.reason, merged_details)
