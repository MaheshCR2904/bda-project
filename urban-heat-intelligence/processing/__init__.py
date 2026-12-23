"""Distributed storage and Big Data processing package (Phase 3)."""

from processing.hdfs_client import HDFSClient, HDFSClientError
from processing.spark_session import (
    SparkUnavailableError,
    create_spark_session,
    is_pyspark_available,
    managed_spark_session,
)

__all__ = [
    "HDFSClient",
    "HDFSClientError",
    "SparkUnavailableError",
    "create_spark_session",
    "is_pyspark_available",
    "managed_spark_session",
]
