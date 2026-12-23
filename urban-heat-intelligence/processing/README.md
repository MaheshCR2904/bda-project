# Processing Module (Phase 3)

Distributed storage and Big Data processing foundation using **Hadoop HDFS 3.3.6**, **Apache Spark 3.5.10**, and **PySpark 3.5.10**.

## 1. Compatibility Matrix

| Component | Environment | Version | Compatibility Notes |
| :--- | :--- | :--- | :--- |
| **Hadoop HDFS** | Ubuntu WSL2 (`/home/mahi/hadoop`) | `3.3.6` | Configured at `hdfs://localhost:9000` (`dfs.replication=1`). |
| **Java (JDK)** | Ubuntu WSL2 | OpenJDK `1.8.0_504` | Supported by Hadoop 3.3.6 and Spark 3.5.x (Spark 4.0 requires Java 17+). |
| **Apache Spark** | Ubuntu WSL2 (`/home/mahi/spark`) | `3.5.10` (`bin-hadoop3`) | Compatible with Hadoop 3.3.6 and Java 8. |
| **PySpark Venv** | Ubuntu WSL2 (`/home/mahi/.venvs/spark-py312`) | Python `3.12` + `pyspark==3.5.10` | Isolated from WSL2/Windows Python 3.14 (PySpark 3.5 supports Python 3.8–3.12). |

## 2. Module Overview

- `hdfs_client.py`: Safe CLI wrapper for HDFS connection checks, directory creation, upload (preserving local raw files & preventing duplicates), listing, metadata inspection (`-stat`), and download.
- `spark_session.py`: Config-driven `SparkSession` factory and `managed_spark_session` context manager.
- `spark_reader.py` & `spark_writer.py`: Reusable CSV, JSON, and Parquet readers/writers supporting local paths and `hdfs://` URIs, plus schema and record-count inspection.
- `data_quality.py`: Technical DataFrame quality checks (missing columns, null counts, duplicate records, type mismatches, invalid dates, empty datasets) producing JSON reports under `logs/quality/`.
- `transformations.py`: Structural column normalization, deduplication, type casting, date parsing, and technical lineage columns.
- `pipeline.py`: End-to-end Phase 2 (`data/raw/`) → validation gate → HDFS `raw/` → Spark → HDFS `staging/` & `cleaned/` pipeline.
- `benchmark.py`: Reproducible comparison framework measuring `pandas` vs. `PySpark` duration, input/output sizes, and record counts without fabricating numbers.

## 3. Running Diagnostics & Pipeline (Ubuntu WSL2)

```bash
source ~/.bashrc
source /home/mahi/.venvs/spark-py312/bin/activate
cd "/mnt/d/SEM3/bda project/urban-heat-intelligence"

# Start HDFS if stopped (do NOT run namenode -format)
start-dfs.sh
hdfs dfsadmin -safemode wait

# Run Phase 3 diagnostics & full test suite
python scripts/hdfs_check.py
python scripts/spark_check.py
python scripts/distributed_environment_check.py
python -m pytest -v
```
