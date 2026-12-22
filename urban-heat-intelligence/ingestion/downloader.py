"""Streaming HTTP downloader with retry, rate limiting, and integrity verification."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from ingestion.validators import (
    compute_sha256,
    sanitize_filename,
    validate_downloaded_file,
)

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


@dataclass
class DownloadResult:
    """Structured result of a single HTTP download or duplicate-skip."""

    status: str  # "downloaded" | "skipped" | "failed"
    validation_status: str  # "validated" | "failed" | "not_run"
    file_path: Path | None = None
    file_size_bytes: int | None = None
    sha256_checksum: str | None = None
    content_type: str | None = None
    attempts: int = 0
    error_message: str | None = None
    validation_details: dict[str, Any] = field(default_factory=dict)


class StreamDownloader:
    """Reusable streaming HTTP downloader with backoff and post-download validation."""

    def __init__(
        self,
        timeout_seconds: int = 30,
        retry_count: int = 3,
        retry_delay_seconds: float = 2.0,
        backoff_factor: float = 2.0,
        chunk_size_bytes: int = 65536,
        max_file_size_bytes: int = 104857600,
        user_agent: str = "UrbanHeatIntelligence/0.2",
        logger: logging.Logger | None = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.retry_count = max(0, retry_count)
        self.retry_delay_seconds = max(0.0, retry_delay_seconds)
        self.backoff_factor = max(1.0, backoff_factor)
        self.chunk_size_bytes = max(1024, chunk_size_bytes)
        self.max_file_size_bytes = max_file_size_bytes
        self.user_agent = user_agent
        self.logger = logger or logging.getLogger("urban_heat_intelligence.downloader")
        self._last_request_by_host: dict[str, float] = {}
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": self.user_agent})

    def _respect_rate_limit(self, url: str, min_interval_seconds: float) -> None:
        """Sleep if needed to respect per-host minimum request interval."""
        if min_interval_seconds <= 0:
            return
        host = urlparse(url).netloc.lower()
        last_ts = self._last_request_by_host.get(host)
        if last_ts is not None:
            elapsed = time.monotonic() - last_ts
            remaining = min_interval_seconds - elapsed
            if remaining > 0:
                time.sleep(remaining)
        self._last_request_by_host[host] = time.monotonic()

    @staticmethod
    def _cleanup_part_file(part_path: Path) -> None:
        if part_path.exists():
            try:
                part_path.unlink()
            except OSError:
                pass

    def download(
        self,
        url: str,
        dest_dir: Path,
        filename: str,
        expected_format: str,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        data: Any = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        expected_sha256: str | None = None,
        overwrite: bool = False,
        min_interval_seconds: float = 1.0,
        max_file_size_bytes: int | None = None,
    ) -> DownloadResult:
        """Stream a dataset to disk, verify integrity, and prevent duplicate downloads."""
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        safe_name = sanitize_filename(filename)
        target_path = dest_dir / safe_name
        part_path = dest_dir / f"{safe_name}.part"
        effective_max_size = (
            max_file_size_bytes if max_file_size_bytes is not None else self.max_file_size_bytes
        )

        # Duplicate prevention: reuse existing validated local file if present.
        if target_path.exists() and not overwrite:
            existing_validation = validate_downloaded_file(
                file_path=target_path,
                expected_format=expected_format,
                max_file_size_bytes=effective_max_size,
            )
            if existing_validation.is_valid:
                existing_sha = compute_sha256(target_path, chunk_size=self.chunk_size_bytes)
                if expected_sha256 is None or existing_sha == expected_sha256:
                    self.logger.info(
                        "Skipping duplicate download; valid file already exists: %s",
                        target_path.name,
                    )
                    return DownloadResult(
                        status="skipped",
                        validation_status="validated",
                        file_path=target_path,
                        file_size_bytes=target_path.stat().st_size,
                        sha256_checksum=existing_sha,
                        attempts=0,
                        validation_details=existing_validation.details,
                    )

        total_attempts = self.retry_count + 1
        last_error = "Unknown download error."

        for attempt in range(1, total_attempts + 1):
            self._cleanup_part_file(part_path)
            self._respect_rate_limit(url, min_interval_seconds=min_interval_seconds)

            try:
                self.logger.info(
                    "Downloading %s (attempt %d/%d) -> %s",
                    url,
                    attempt,
                    total_attempts,
                    target_path.name,
                )
                with self.session.request(
                    method=method.upper(),
                    url=url,
                    params=params,
                    data=data,
                    json=json_body,
                    headers=headers,
                    stream=True,
                    timeout=self.timeout_seconds,
                ) as response:
                    status_code = response.status_code
                    if status_code in _RETRYABLE_STATUS_CODES:
                        last_error = f"HTTP {status_code} (retryable) from {url}"
                        self.logger.warning(last_error)
                        if attempt < total_attempts:
                            delay = self.retry_delay_seconds * (
                                self.backoff_factor ** (attempt - 1)
                            )
                            time.sleep(delay)
                            continue
                        return DownloadResult(
                            status="failed",
                            validation_status="not_run",
                            attempts=attempt,
                            error_message=last_error,
                        )

                    if status_code >= 400:
                        last_error = f"HTTP {status_code} error from {url}"
                        self.logger.error(last_error)
                        return DownloadResult(
                            status="failed",
                            validation_status="not_run",
                            attempts=attempt,
                            error_message=last_error,
                        )

                    content_type = response.headers.get("Content-Type", "").lower()
                    if "text/html" in content_type and expected_format.lower() != "html":
                        last_error = (
                            f"Unexpected Content-Type '{content_type}' when expecting {expected_format}."
                        )
                        self.logger.error(last_error)
                        return DownloadResult(
                            status="failed",
                            validation_status="failed",
                            content_type=content_type,
                            attempts=attempt,
                            error_message=last_error,
                        )

                    raw_len = response.headers.get("Content-Length")
                    expected_len: int | None = None
                    if raw_len is not None:
                        try:
                            expected_len = int(raw_len)
                        except ValueError:
                            expected_len = None

                    if expected_len is not None and expected_len > effective_max_size:
                        last_error = (
                            f"Remote Content-Length ({expected_len} bytes) exceeds maximum "
                            f"permitted file size ({effective_max_size} bytes)."
                        )
                        self.logger.error(last_error)
                        return DownloadResult(
                            status="failed",
                            validation_status="not_run",
                            content_type=content_type,
                            attempts=attempt,
                            error_message=last_error,
                        )

                    bytes_written = 0
                    with part_path.open("wb") as out_handle:
                        for chunk in response.iter_content(chunk_size=self.chunk_size_bytes):
                            if not chunk:
                                continue
                            bytes_written += len(chunk)
                            if bytes_written > effective_max_size:
                                raise ValueError(
                                    f"Stream exceeded max permitted size ({effective_max_size} bytes)."
                                )
                            out_handle.write(chunk)

                    validation = validate_downloaded_file(
                        file_path=part_path,
                        expected_format=expected_format,
                        expected_content_length=expected_len,
                        max_file_size_bytes=effective_max_size,
                    )
                    if not validation.is_valid:
                        self._cleanup_part_file(part_path)
                        return DownloadResult(
                            status="failed",
                            validation_status="failed",
                            content_type=content_type,
                            attempts=attempt,
                            error_message=validation.reason,
                            validation_details=validation.details,
                        )

                    sha256 = compute_sha256(part_path, chunk_size=self.chunk_size_bytes)
                    if expected_sha256 and sha256 != expected_sha256:
                        self._cleanup_part_file(part_path)
                        return DownloadResult(
                            status="failed",
                            validation_status="failed",
                            content_type=content_type,
                            attempts=attempt,
                            error_message=(
                                f"SHA-256 mismatch: expected {expected_sha256}, got {sha256}."
                            ),
                        )

                    part_path.replace(target_path)
                    self.logger.info(
                        "Validated %s (%d bytes, sha256=%s...)",
                        target_path.name,
                        bytes_written,
                        sha256[:12],
                    )
                    return DownloadResult(
                        status="downloaded",
                        validation_status="validated",
                        file_path=target_path,
                        file_size_bytes=bytes_written,
                        sha256_checksum=sha256,
                        content_type=content_type,
                        attempts=attempt,
                        validation_details=validation.details,
                    )

            except ValueError as exc:
                self._cleanup_part_file(part_path)
                return DownloadResult(
                    status="failed",
                    validation_status="failed",
                    attempts=attempt,
                    error_message=str(exc),
                )
            except requests.RequestException as exc:
                self._cleanup_part_file(part_path)
                last_error = f"Network/HTTP error ({type(exc).__name__}): {exc}"
                self.logger.warning("%s (attempt %d/%d)", last_error, attempt, total_attempts)
                if attempt < total_attempts:
                    delay = self.retry_delay_seconds * (self.backoff_factor ** (attempt - 1))
                    time.sleep(delay)
                    continue

        return DownloadResult(
            status="failed",
            validation_status="not_run",
            attempts=total_attempts,
            error_message=last_error,
        )
