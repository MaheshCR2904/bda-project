"""Safe, non-destructive Hadoop HDFS CLI wrapper for Urban Heat Intelligence."""

from __future__ import annotations

import logging
import os
import platform
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from config.loader import get_hdfs_settings
from config.logging_config import setup_logging


class HDFSClientError(RuntimeError):
    """Raised when an HDFS operation fails or the HDFS CLI is unavailable."""


@dataclass
class HDFSFileEntry:
    """Parsed directory/file listing entry from `hdfs dfs -ls`."""

    permissions: str
    replication: str
    owner: str
    group: str
    size_bytes: int
    modified_date: str
    modified_time: str
    path: str
    is_dir: bool


@dataclass
class HDFSOperationResult:
    """Structured result for HDFS operations."""

    success: bool
    status: str  # "ok" | "skipped" | "unavailable" | "failed"
    path: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)


class HDFSClient:
    """Reusable HDFS client wrapping standard Hadoop `hdfs dfs` commands safely."""

    def __init__(
        self,
        hdfs_config: dict[str, Any] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.config = hdfs_config or get_hdfs_settings()
        self.default_fs = str(self.config.get("default_fs", "hdfs://localhost:9000")).rstrip("/")
        self.base_path = str(
            self.config.get("base_path", "/user/urban_heat_intelligence")
        ).rstrip("/")
        self.namenode_host = str(self.config.get("namenode_host", "localhost"))
        self.namenode_port = int(self.config.get("namenode_port", 9000))
        self.timeout_seconds = int(self.config.get("command_timeout_seconds", 30))
        self.upload_retries = max(0, int(self.config.get("upload_retries", 2)))
        self.retry_delay_seconds = max(0.0, float(self.config.get("retry_delay_seconds", 2.0)))
        self.logger = logger or setup_logging("urban_heat_intelligence.hdfs")

    @staticmethod
    def resolve_hdfs_executable() -> str | None:
        """Locate the `hdfs` executable on PATH or under $HADOOP_HOME/bin."""
        on_path = shutil.which("hdfs")
        if on_path:
            return on_path
        hadoop_home = os.getenv("HADOOP_HOME", "").strip()
        if hadoop_home:
            bin_dir = Path(hadoop_home) / "bin"
            candidates = (
                [bin_dir / "hdfs.cmd", bin_dir / "hdfs"]
                if platform.system() == "Windows"
                else [bin_dir / "hdfs"]
            )
            for candidate in candidates:
                if candidate.is_file():
                    return str(candidate)
        return None

    def normalize_hdfs_path(self, path: str) -> str:
        """Normalize an HDFS path so it begins with `/` (or `hdfs://...`)."""
        cleaned = path.strip()
        if cleaned.startswith("hdfs://"):
            return cleaned
        if not cleaned.startswith("/"):
            return f"{self.base_path}/{cleaned}"
        return cleaned

    def to_uri(self, hdfs_path: str) -> str:
        """Return a full `hdfs://host:port/path` URI."""
        if hdfs_path.startswith("hdfs://"):
            return hdfs_path
        normalized = self.normalize_hdfs_path(hdfs_path)
        return f"{self.default_fs}{normalized}"

    def is_namenode_reachable(self, timeout_seconds: float = 2.0) -> bool:
        """Check whether the configured NameNode TCP port is listening."""
        try:
            with socket.create_connection(
                (self.namenode_host, self.namenode_port), timeout=timeout_seconds
            ):
                return True
        except OSError:
            return False

    def _run_hdfs(self, args: Sequence[str]) -> tuple[bool, int | None, str, str]:
        """Execute an `hdfs` command safely without shell=True."""
        hdfs_exe = self.resolve_hdfs_executable()
        if not hdfs_exe:
            return (
                False,
                None,
                "",
                "hdfs command is not installed or not on PATH in this environment.",
            )
        cmd = [hdfs_exe, *args]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                shell=False,
                check=False,
            )
            return True, proc.returncode, proc.stdout.strip(), proc.stderr.strip()
        except subprocess.TimeoutExpired:
            return True, None, "", f"HDFS command timed out after {self.timeout_seconds}s."
        except OSError as exc:
            return False, None, "", f"Failed to execute hdfs command: {exc}"

    def check_connection(self) -> HDFSOperationResult:
        """Verify HDFS CLI availability and NameNode/filesystem connectivity."""
        hdfs_exe = self.resolve_hdfs_executable()
        if not hdfs_exe:
            tcp_open = self.is_namenode_reachable()
            msg = (
                f"HDFS CLI not found in current OS shell; NameNode {self.namenode_host}:"
                f"{self.namenode_port} TCP reachable={tcp_open}."
            )
            return HDFSOperationResult(
                success=False,
                status="unavailable",
                path="/",
                message=msg,
                details={"hdfs_cli_found": False, "tcp_reachable": tcp_open},
            )

        found, rc, _, stderr = self._run_hdfs(["dfs", "-ls", "/"])
        if found and rc == 0:
            return HDFSOperationResult(
                success=True,
                status="ok",
                path="/",
                message=f"Connected to HDFS at {self.default_fs}",
                details={"hdfs_cli_found": True, "executable": hdfs_exe},
            )

        detail = (stderr or "Unknown HDFS connection error").splitlines()[0]
        status = "unavailable" if "Connection refused" in (stderr or "") else "failed"
        return HDFSOperationResult(
            success=False,
            status=status,
            path="/",
            message=f"HDFS unreachable at {self.default_fs}: {detail}",
            details={"hdfs_cli_found": True, "executable": hdfs_exe},
        )

    def ensure_directory(self, hdfs_path: str) -> HDFSOperationResult:
        """Create an HDFS directory using `hdfs dfs -mkdir -p`."""
        target = self.normalize_hdfs_path(hdfs_path)
        found, rc, _, stderr = self._run_hdfs(["dfs", "-mkdir", "-p", target])
        if not found:
            return HDFSOperationResult(False, "unavailable", target, stderr)
        if rc != 0:
            return HDFSOperationResult(
                False, "failed", target, stderr or f"Failed to create HDFS directory {target}"
            )
        return HDFSOperationResult(True, "ok", target, f"Ensured HDFS directory: {target}")

    def ensure_project_directories(self) -> list[HDFSOperationResult]:
        """Create the configured project zone directories under `base_path`."""
        configured_dirs = self.config.get("directories", {})
        targets = (
            list(configured_dirs.values())
            if isinstance(configured_dirs, dict) and configured_dirs
            else [
                f"{self.base_path}/{sub}"
                for sub in ("raw", "staging", "cleaned", "processed", "metadata", "logs")
            ]
        )
        return [self.ensure_directory(str(path)) for path in targets]

    def exists(self, hdfs_path: str) -> bool:
        """Return True if `hdfs_path` exists in HDFS."""
        target = self.normalize_hdfs_path(hdfs_path)
        found, rc, _, _ = self._run_hdfs(["dfs", "-test", "-e", target])
        return found and rc == 0

    def list_files(self, hdfs_path: str) -> list[HDFSFileEntry]:
        """List files and subdirectories at `hdfs_path`."""
        target = self.normalize_hdfs_path(hdfs_path)
        found, rc, stdout, stderr = self._run_hdfs(["dfs", "-ls", target])
        if not found:
            raise HDFSClientError(stderr)
        if rc != 0:
            raise HDFSClientError(stderr or f"Unable to list HDFS path: {target}")

        entries: list[HDFSFileEntry] = []
        for line in stdout.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("Found "):
                continue
            parts = stripped.split(None, 7)
            if len(parts) < 8:
                continue
            perms, repl, owner, group, size_str, mod_date, mod_time, entry_path = parts
            try:
                size_bytes = int(size_str)
            except ValueError:
                size_bytes = 0
            entries.append(
                HDFSFileEntry(
                    permissions=perms,
                    replication=repl,
                    owner=owner,
                    group=group,
                    size_bytes=size_bytes,
                    modified_date=mod_date,
                    modified_time=mod_time,
                    path=entry_path,
                    is_dir=perms.startswith("d"),
                )
            )
        return entries

    def get_metadata(self, hdfs_path: str) -> dict[str, Any]:
        """Inspect HDFS file metadata via `hdfs dfs -stat`."""
        target = self.normalize_hdfs_path(hdfs_path)
        found, rc, stdout, stderr = self._run_hdfs(
            ["dfs", "-stat", "%b|%o|%r|%Y|%n", target]
        )
        if not found:
            raise HDFSClientError(stderr)
        if rc != 0:
            raise HDFSClientError(stderr or f"Failed to inspect metadata for {target}")

        parts = stdout.splitlines()[0].split("|")
        if len(parts) != 5:
            raise HDFSClientError(f"Unexpected stat output for {target}: {stdout}")
        return {
            "path": target,
            "uri": self.to_uri(target),
            "size_bytes": int(parts[0]),
            "block_size_bytes": int(parts[1]),
            "replication": int(parts[2]),
            "modified_epoch_ms": int(parts[3]),
            "name": parts[4],
        }

    def upload_file(
        self,
        local_path: str | Path,
        hdfs_path: str,
        overwrite: bool = False,
    ) -> HDFSOperationResult:
        """Upload a local file to HDFS while preserving the local original."""
        src = Path(local_path)
        if not src.is_file():
            return HDFSOperationResult(
                False,
                "failed",
                hdfs_path,
                f"Local file does not exist: {src}",
            )

        target = self.normalize_hdfs_path(hdfs_path)
        local_size = src.stat().st_size

        # Duplicate upload prevention when target already exists with identical size.
        if not overwrite and self.exists(target):
            try:
                meta = self.get_metadata(target)
                if meta["size_bytes"] == local_size:
                    self.logger.info(
                        "Skipping duplicate HDFS upload; %s already exists (%d bytes).",
                        target,
                        local_size,
                    )
                    return HDFSOperationResult(
                        True,
                        "skipped",
                        target,
                        f"Already present in HDFS with matching size ({local_size} bytes).",
                        details={"hdfs_uri": self.to_uri(target), "size_bytes": local_size},
                    )
            except HDFSClientError:
                pass

        parent_dir = target.rsplit("/", 1)[0] or "/"
        mkdir_res = self.ensure_directory(parent_dir)
        if not mkdir_res.success:
            return mkdir_res

        put_args = ["dfs", "-put"]
        if overwrite:
            put_args.append("-f")
        put_args.extend([src.resolve().as_uri(), target])

        attempts = self.upload_retries + 1
        last_err = "Unknown HDFS upload error."
        for attempt in range(1, attempts + 1):
            found, rc, _, stderr = self._run_hdfs(put_args)
            if not found:
                return HDFSOperationResult(False, "unavailable", target, stderr)
            if rc == 0:
                self.logger.info("Uploaded %s -> %s (%d bytes)", src.name, target, local_size)
                return HDFSOperationResult(
                    True,
                    "ok",
                    target,
                    f"Uploaded {src.name} to {target}",
                    details={
                        "hdfs_uri": self.to_uri(target),
                        "size_bytes": local_size,
                        "attempts": attempt,
                    },
                )
            last_err = stderr or f"hdfs dfs -put exited with code {rc}"
            if attempt < attempts:
                time.sleep(self.retry_delay_seconds)

        return HDFSOperationResult(False, "failed", target, last_err, details={"attempts": attempts})

    def download_file(
        self,
        hdfs_path: str,
        local_path: str | Path,
        overwrite: bool = False,
    ) -> HDFSOperationResult:
        """Download a file from HDFS to local storage safely via a .part temp file."""
        target_hdfs = self.normalize_hdfs_path(hdfs_path)
        dest = Path(local_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and not overwrite:
            return HDFSOperationResult(
                True,
                "skipped",
                target_hdfs,
                f"Local destination already exists: {dest}",
                details={"local_path": str(dest)},
            )

        part_dest = dest.with_name(dest.name + ".part")
        if part_dest.exists():
            part_dest.unlink()

        found, rc, _, stderr = self._run_hdfs(["dfs", "-get", target_hdfs, str(part_dest)])
        if not found:
            return HDFSOperationResult(False, "unavailable", target_hdfs, stderr)
        if rc != 0:
            if part_dest.exists():
                part_dest.unlink()
            return HDFSOperationResult(
                False,
                "failed",
                target_hdfs,
                stderr or f"Failed to download {target_hdfs}",
            )

        part_dest.replace(dest)
        return HDFSOperationResult(
            True,
            "ok",
            target_hdfs,
            f"Downloaded {target_hdfs} to {dest}",
            details={"local_path": str(dest), "size_bytes": dest.stat().st_size},
        )
