"""Combined Phase 3 distributed environment validation script."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.environment_check import main as base_env_main  # noqa: E402
from scripts.hdfs_check import run_hdfs_check  # noqa: E402
from scripts.spark_check import run_spark_check  # noqa: E402


def main() -> int:
    """Run base environment checks, HDFS diagnostics, and Spark diagnostics."""
    rc_env = base_env_main([])
    rc_hdfs = run_hdfs_check()
    rc_spark = run_spark_check(run_smoke_test=True)
    return max(rc_env, rc_hdfs, rc_spark)


if __name__ == "__main__":
    raise SystemExit(main())
