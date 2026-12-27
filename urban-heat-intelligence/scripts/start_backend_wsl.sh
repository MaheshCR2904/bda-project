#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
VENV_ACTIVATE="/home/mahi/.venvs/spark-py312/bin/activate"

if [[ ! -f "${VENV_ACTIVATE}" ]]; then
  echo "ERROR: Expected WSL Python 3.12 venv not found at ${VENV_ACTIVATE}" >&2
  exit 1
fi

# shellcheck disable=SC1090
source "${VENV_ACTIVATE}"

if [[ -d "/home/mahi/hadoop/bin" ]]; then
  export HADOOP_HOME="/home/mahi/hadoop"
  export PATH="${HADOOP_HOME}/bin:${HADOOP_HOME}/sbin:${PATH}"
fi
if [[ -d "/home/mahi/spark/bin" ]]; then
  export SPARK_HOME="/home/mahi/spark"
  export PATH="${SPARK_HOME}/bin:${PATH}"
fi
if [[ -d "/usr/lib/jvm/java-8-openjdk-amd64" ]]; then
  export JAVA_HOME="/usr/lib/jvm/java-8-openjdk-amd64"
fi

cd "${PROJECT_ROOT}"
echo "Starting Urban Heat Intelligence FastAPI backend with $(python -c 'import sys; print(sys.executable, sys.version.split()[0])')"
exec python run.py "$@"
