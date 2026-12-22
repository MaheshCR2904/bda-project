# Processing Module

Planned for **Phase 3: Distributed Big Data Processing (Apache Spark & PySpark)**.

## Responsibilities
- Read staged multi-source datasets from Hadoop HDFS.
- Standardize temporal keys, units (e.g., Kelvin to Celsius conversions), quality flags, and cloud masks using PySpark and Spark SQL.
- Perform distributed joins, aggregations, and schema normalization into Parquet tables under HDFS (`cleaned/` and `processed/` zones).
