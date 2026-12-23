"""Apache Spark and PySpark runtime verification script."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.loader import get_spark_settings  # noqa: E402
from config.logging_config import setup_logging  # noqa: E402
from processing.spark_session import is_pyspark_available, managed_spark_session  # noqa: E402


def run_spark_check(run_smoke_test: bool = True) -> int:
    """Validate SPARK_HOME, spark-submit, PySpark, and optional local SparkSession."""
    logger = setup_logging("urban_heat_intelligence.spark_check", log_file="logs/spark_check.log")
    spark_cfg = get_spark_settings()

    print("=" * 72)
    print("Urban Heat Intelligence - Apache Spark & PySpark Diagnostics")
    print("=" * 72)
    print(f"Python      : {platform.python_version()} ({sys.executable})")
    print(f"JAVA_HOME   : {os.getenv('JAVA_HOME') or 'UNSET'}")
    print(f"SPARK_HOME  : {os.getenv('SPARK_HOME') or 'UNSET'}")
    print(f"Master      : {spark_cfg.get('master', 'local[*]')}")

    spark_submit = shutil.which("spark-submit")
    if not spark_submit and os.getenv("SPARK_HOME"):
        candidate = Path(os.getenv("SPARK_HOME", "")) / "bin" / "spark-submit"
        if candidate.is_file():
            spark_submit = str(candidate)

    if spark_submit:
        proc = subprocess.run(
            [spark_submit, "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
        )
        ver_lines = [
            line.strip()
            for line in (proc.stderr or proc.stdout).splitlines()
            if "version" in line.lower()
        ]
        summary = ver_lines[0] if ver_lines else "spark-submit executed"
        print(f"[PASS   ] spark-submit: {summary}")
    else:
        print(
            "[WARNING] spark-submit: Not found in current OS shell "
            f"(WSL2 Spark venv configured at {spark_cfg.get('wsl_venv_python')})."
        )

    if is_pyspark_available():
        import pyspark

        print(f"[PASS   ] PySpark     : {pyspark.__version__}")
        if run_smoke_test:
            try:
                with managed_spark_session(
                    app_name="SparkCheckSmokeTest",
                    hdfs_settings={"enabled": False, "default_fs": ""},
                    logger=logger,
                ) as spark:
                    cnt = spark.range(5).count()
                print(f"[PASS   ] Smoke Test  : Local SparkSession ran spark.range(5).count() == {cnt}")
            except Exception as exc:
                print(f"[FAIL   ] Smoke Test  : {exc}")
                print("=" * 72)
                return 1
    else:
        print("[WARNING] PySpark     : Not installed in the current Python environment.")

    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(run_spark_check())
