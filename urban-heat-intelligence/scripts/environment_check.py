"""Environment validation utility for Urban Heat Intelligence.

Safely checks Python, Java, Hadoop, HDFS, Spark, PySpark, and key environment
variables without modifying any system configuration.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import os
import platform
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.loader import ConfigurationError, get_settings  # noqa: E402
from config.logging_config import setup_logging  # noqa: E402

STATUS_PASS = "PASS"
STATUS_WARNING = "WARNING"
STATUS_FAIL = "FAIL"


@dataclass
class CheckResult:
    """Structured result for a single environment check."""

    name: str
    status: str
    detail: str
    recommendation: str = ""


def _run_command_safe(
    command: Sequence[str],
    timeout_seconds: int = 10,
) -> tuple[bool, int | None, str, str]:
    """Execute a command safely without shell=True and return (found, rc, stdout, stderr)."""
    try:
        completed = subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            shell=False,
            check=False,
        )
        return True, completed.returncode, completed.stdout.strip(), completed.stderr.strip()
    except FileNotFoundError:
        return False, None, "", "Command not found on system PATH."
    except PermissionError as exc:
        return False, None, "", f"Permission error executing command: {exc}"
    except subprocess.TimeoutExpired:
        return True, None, "", f"Command timed out after {timeout_seconds}s."
    except OSError as exc:
        return False, None, "", f"OS error executing command: {exc}"


def _resolve_executable(cmd_name: str, home_env_var: str | None = None) -> str | None:
    """Locate an executable on PATH or inside <HOME_ENV_VAR>/bin."""
    on_path = shutil.which(cmd_name)
    if on_path:
        return on_path

    if home_env_var:
        home_val = os.getenv(home_env_var)
        if home_val:
            bin_dir = Path(home_val) / "bin"
            candidates = (
                [bin_dir / f"{cmd_name}.cmd", bin_dir / f"{cmd_name}.exe", bin_dir / cmd_name]
                if platform.system() == "Windows"
                else [bin_dir / cmd_name]
            )
            for candidate in candidates:
                if candidate.is_file():
                    return str(candidate)
    return None


def check_python() -> CheckResult:
    """Check Python interpreter version and PySpark version compatibility notes."""
    version_str = platform.python_version()
    major, minor = sys.version_info[:2]
    if (major, minor) < (3, 10):
        return CheckResult(
            name="Python Version",
            status=STATUS_FAIL,
            detail=f"Python {version_str} detected (< 3.10).",
            recommendation="Install Python 3.11 or 3.12 for backend and PySpark compatibility.",
        )
    if (major, minor) >= (3, 14):
        return CheckResult(
            name="Python Version",
            status=STATUS_WARNING,
            detail=(
                f"Python {version_str} detected ({sys.executable}). "
                "Compatible with Phase 1 FastAPI/core tools, but newer than PySpark 3.5.x (3.8-3.12)."
            ),
            recommendation="Use Python 3.11/3.12 in the WSL2 Spark virtual environment for Phase 3.",
        )
    return CheckResult(
        name="Python Version",
        status=STATUS_PASS,
        detail=f"Python {version_str} ({sys.executable}).",
    )


def check_java() -> CheckResult:
    """Check Java availability and version."""
    java_exe = _resolve_executable("java", "JAVA_HOME")
    if not java_exe:
        return CheckResult(
            name="Java (JDK)",
            status=STATUS_FAIL,
            detail="Java executable not found on PATH or in JAVA_HOME/bin.",
            recommendation="Install OpenJDK 8/11/17 (JDK 8 or 11/17 in WSL2 for Hadoop/Spark).",
        )

    found, rc, stdout, stderr = _run_command_safe([java_exe, "-version"], timeout_seconds=10)
    output = stderr or stdout
    first_line = output.splitlines()[0] if output else "Unknown version output"
    if not found or rc != 0:
        return CheckResult(
            name="Java (JDK)",
            status=STATUS_FAIL,
            detail=f"Java found at {java_exe} but failed to run: {first_line}",
            recommendation="Verify JAVA_HOME and Java installation permissions.",
        )
    return CheckResult(
        name="Java (JDK)",
        status=STATUS_PASS,
        detail=f"{first_line} ({java_exe})",
    )


def check_env_variable(var_name: str, wsl_hint: bool = False) -> CheckResult:
    """Check whether an environment variable is set and points to an existing directory."""
    value = os.getenv(var_name)
    if not value:
        note = (
            f"{var_name} is not set in the current shell."
            + (" (Expected if configured inside Ubuntu WSL2 rather than Windows.)" if wsl_hint else "")
        )
        return CheckResult(
            name=f"Env: {var_name}",
            status=STATUS_WARNING,
            detail=note,
            recommendation=f"Set {var_name} in your active Big Data shell (~/.bashrc in WSL2) or .env.",
        )

    path_obj = Path(value)
    if not path_obj.exists():
        return CheckResult(
            name=f"Env: {var_name}",
            status=STATUS_FAIL,
            detail=f"{var_name}={value}, but directory does not exist.",
            recommendation=f"Update {var_name} to point to a valid installation directory.",
        )
    return CheckResult(
        name=f"Env: {var_name}",
        status=STATUS_PASS,
        detail=f"{var_name}={value}",
    )


def check_hadoop_and_hdfs(namenode_host: str, namenode_port: int) -> list[CheckResult]:
    """Check Hadoop CLI, version, HDFS CLI, and HDFS service connectivity."""
    results: list[CheckResult] = []
    is_windows = platform.system() == "Windows"

    hadoop_exe = _resolve_executable("hadoop", "HADOOP_HOME")
    if not hadoop_exe:
        results.append(
            CheckResult(
                name="Hadoop Command",
                status=STATUS_WARNING if is_windows else STATUS_FAIL,
                detail="hadoop command not installed or not on PATH in this OS shell.",
                recommendation=(
                    "Run this check inside Ubuntu WSL2 if Hadoop is installed there, "
                    "or install Hadoop 3.3.x and add $HADOOP_HOME/bin to PATH."
                ),
            )
        )
        results.append(
            CheckResult(
                name="Hadoop Version",
                status=STATUS_WARNING,
                detail="Skipped because hadoop command is unavailable in this shell.",
            )
        )
    else:
        results.append(
            CheckResult(
                name="Hadoop Command",
                status=STATUS_PASS,
                detail=f"Found at {hadoop_exe}",
            )
        )
        _, rc, stdout, stderr = _run_command_safe([hadoop_exe, "version"], timeout_seconds=15)
        version_line = (stdout or stderr).splitlines()[0] if (stdout or stderr) else "Unknown"
        results.append(
            CheckResult(
                name="Hadoop Version",
                status=STATUS_PASS if rc == 0 else STATUS_FAIL,
                detail=version_line,
                recommendation="" if rc == 0 else "Check HADOOP_HOME and JAVA_HOME configuration.",
            )
        )

    hdfs_exe = _resolve_executable("hdfs", "HADOOP_HOME")
    if not hdfs_exe:
        results.append(
            CheckResult(
                name="HDFS Command",
                status=STATUS_WARNING if is_windows else STATUS_FAIL,
                detail="hdfs command not installed or not on PATH in this OS shell.",
                recommendation="Run inside Ubuntu WSL2 or configure HADOOP_HOME.",
            )
        )
        # Distinguish software absence from TCP port reachability if HDFS is running in WSL2.
        tcp_open = _is_tcp_port_open(namenode_host, namenode_port, timeout_seconds=2.0)
        if tcp_open:
            results.append(
                CheckResult(
                    name="HDFS Connectivity",
                    status=STATUS_WARNING,
                    detail=(
                        f"HDFS CLI is unavailable in this shell, but NameNode TCP port "
                        f"{namenode_host}:{namenode_port} is reachable."
                    ),
                    recommendation="Run environment_check.py inside Ubuntu WSL2 to test `hdfs dfs -ls /`.",
                )
            )
        else:
            results.append(
                CheckResult(
                    name="HDFS Connectivity",
                    status=STATUS_WARNING,
                    detail=(
                        f"HDFS CLI unavailable in this shell and {namenode_host}:{namenode_port} "
                        "is not listening (HDFS service not running or lives in stopped WSL2)."
                    ),
                    recommendation="Start HDFS in Ubuntu WSL2 (`start-dfs.sh`) before Phase 2 ingestion.",
                )
            )
        return results

    results.append(
        CheckResult(
            name="HDFS Command",
            status=STATUS_PASS,
            detail=f"Found at {hdfs_exe}",
        )
    )

    _, rc, stdout, stderr = _run_command_safe([hdfs_exe, "dfs", "-ls", "/"], timeout_seconds=15)
    if rc == 0:
        entries = len(stdout.splitlines())
        results.append(
            CheckResult(
                name="HDFS Connectivity",
                status=STATUS_PASS,
                detail=f"HDFS is running and accessible at {namenode_host}:{namenode_port} ({entries} lines returned).",
            )
        )
    else:
        err_summary = (stderr or stdout or "Unknown error").splitlines()[0]
        is_conn_refused = any(
            marker in (stderr or stdout)
            for marker in ("Connection refused", "Call From", "Retrying connect to server")
        )
        detail = (
            f"HDFS CLI is installed, but HDFS service is not running at {namenode_host}:{namenode_port} ({err_summary})."
            if is_conn_refused
            else f"HDFS CLI is installed, but `hdfs dfs -ls /` failed: {err_summary}"
        )
        results.append(
            CheckResult(
                name="HDFS Connectivity",
                status=STATUS_WARNING,
                detail=detail,
                recommendation="Start HDFS daemons (`start-dfs.sh`) when using distributed storage.",
            )
        )

    return results


def _is_tcp_port_open(host: str, port: int, timeout_seconds: float = 2.0) -> bool:
    """Safely probe whether a TCP socket is listening."""
    try:
        with socket.create_connection((host, port), timeout=timeout_seconds):
            return True
    except OSError:
        return False


def check_spark() -> CheckResult:
    """Check Apache Spark CLI availability."""
    spark_submit = _resolve_executable("spark-submit", "SPARK_HOME")
    if not spark_submit:
        return CheckResult(
            name="Apache Spark",
            status=STATUS_WARNING,
            detail="spark-submit not installed or not on PATH in this environment.",
            recommendation=(
                "Install Apache Spark 3.5.x (prebuilt for Hadoop 3) in Ubuntu WSL2 and set SPARK_HOME before Phase 3."
            ),
        )

    _, rc, stdout, stderr = _run_command_safe([spark_submit, "--version"], timeout_seconds=15)
    combined = stderr or stdout
    version_lines = [line.strip() for line in combined.splitlines() if "version" in line.lower()]
    summary = version_lines[0] if version_lines else (combined.splitlines()[0] if combined else "Detected")
    if rc != 0:
        return CheckResult(
            name="Apache Spark",
            status=STATUS_FAIL,
            detail=f"spark-submit found at {spark_submit} but failed: {summary}",
            recommendation="Verify SPARK_HOME, JAVA_HOME, and Hadoop compatibility.",
        )
    return CheckResult(
        name="Apache Spark",
        status=STATUS_PASS,
        detail=f"{summary} ({spark_submit})",
    )


def check_pyspark() -> CheckResult:
    """Check whether PySpark is installed in the current Python environment."""
    spec = importlib.util.find_spec("pyspark")
    if spec is None:
        return CheckResult(
            name="PySpark",
            status=STATUS_WARNING,
            detail="pyspark Python package is not installed in the active Python environment.",
            recommendation=(
                "Deferred until Phase 3; install PySpark in a compatible Python 3.11/3.12 WSL2 venv matching Spark."
            ),
        )
    try:
        module = importlib.import_module("pyspark")
        version = getattr(module, "__version__", "unknown")
        return CheckResult(
            name="PySpark",
            status=STATUS_PASS,
            detail=f"pyspark {version} installed.",
        )
    except Exception as exc:  # pragma: no cover - defensive guard
        return CheckResult(
            name="PySpark",
            status=STATUS_FAIL,
            detail=f"pyspark is present but failed to import: {exc}",
            recommendation="Reinstall a version of pyspark compatible with your Python and JDK versions.",
        )


def run_all_checks() -> list[CheckResult]:
    """Execute all environment validation checks without mutating system state."""
    try:
        settings = get_settings()
        hdfs_cfg = settings.get("hdfs", {})
        namenode_host = str(hdfs_cfg.get("namenode_host", "localhost"))
        namenode_port = int(hdfs_cfg.get("namenode_port", 9000))
    except ConfigurationError:
        namenode_host = "localhost"
        namenode_port = 9000

    is_windows = platform.system() == "Windows"
    results: list[CheckResult] = [
        check_python(),
        check_java(),
        check_env_variable("JAVA_HOME", wsl_hint=False),
        check_env_variable("HADOOP_HOME", wsl_hint=is_windows),
        check_env_variable("SPARK_HOME", wsl_hint=is_windows),
    ]
    results.extend(check_hadoop_and_hdfs(namenode_host=namenode_host, namenode_port=namenode_port))
    results.append(check_spark())
    results.append(check_pyspark())
    return results


def format_report(results: list[CheckResult]) -> str:
    """Format validation results as a readable terminal report."""
    lines = [
        "=" * 78,
        "Urban Heat Intelligence - Environment Validation Report",
        f"OS: {platform.system()} {platform.release()} ({platform.machine()})",
        "=" * 78,
    ]
    for item in results:
        lines.append(f"[{item.status:<7}] {item.name}: {item.detail}")
        if item.recommendation:
            lines.append(f"          -> Recommendation: {item.recommendation}")

    pass_count = sum(1 for r in results if r.status == STATUS_PASS)
    warn_count = sum(1 for r in results if r.status == STATUS_WARNING)
    fail_count = sum(1 for r in results if r.status == STATUS_FAIL)
    lines.extend(
        [
            "-" * 78,
            f"Summary: {pass_count} PASS | {warn_count} WARNING | {fail_count} FAIL",
            "=" * 78,
        ]
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for environment validation."""
    parser = argparse.ArgumentParser(
        description="Validate Python, Java, Hadoop, HDFS, Spark, and PySpark setup."
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return non-zero exit code if any FAIL status is recorded.",
    )
    args = parser.parse_args(argv)

    logger = setup_logging(
        logger_name="urban_heat_intelligence.env_check",
        log_file="logs/environment_check.log",
    )
    logger.info("Starting environment validation check.")

    results = run_all_checks()
    for item in results:
        log_msg = f"[{item.status}] {item.name}: {item.detail}"
        if item.status == STATUS_FAIL:
            logger.error(log_msg)
        elif item.status == STATUS_WARNING:
            logger.warning(log_msg)
        else:
            logger.info(log_msg)

    report = format_report(results)
    print(report)

    has_failures = any(r.status == STATUS_FAIL for r in results)
    logger.info("Environment validation completed (failures=%s).", has_failures)
    return 1 if (args.strict and has_failures) else 0


if __name__ == "__main__":
    raise SystemExit(main())
