"""Hadoop HDFS health and project directory verification script."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.loader import get_hdfs_settings  # noqa: E402
from config.logging_config import setup_logging  # noqa: E402
from processing.hdfs_client import HDFSClient, HDFSClientError  # noqa: E402


def run_hdfs_check() -> int:
    """Validate HDFS connectivity and `/user/urban_heat_intelligence/` directories."""
    logger = setup_logging("urban_heat_intelligence.hdfs_check", log_file="logs/hdfs_check.log")
    hdfs_cfg = get_hdfs_settings()
    client = HDFSClient(hdfs_config=hdfs_cfg, logger=logger)

    print("=" * 72)
    print("Urban Heat Intelligence - HDFS Diagnostics")
    print("=" * 72)
    print(f"JAVA_HOME   : {os.getenv('JAVA_HOME') or 'UNSET'}")
    print(f"HADOOP_HOME : {os.getenv('HADOOP_HOME') or 'UNSET'}")
    print(f"Default FS  : {client.default_fs}")
    print(f"Base Path   : {client.base_path}")

    conn = client.check_connection()
    status_tag = "PASS" if conn.success else "WARNING"
    print(f"[{status_tag}] Connection : {conn.message}")

    if not conn.success:
        print("=" * 72)
        return 0

    try:
        entries = client.list_files(client.base_path)
        print(f"[PASS   ] Project Root ({client.base_path}) contains {len(entries)} item(s):")
        for entry in entries:
            kind = "DIR " if entry.is_dir else "FILE"
            print(f"          - [{kind}] {entry.path}")
    except HDFSClientError as exc:
        print(f"[WARNING] Could not list {client.base_path}: {exc}")

    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(run_hdfs_check())
