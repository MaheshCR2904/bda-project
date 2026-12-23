"""Multi-source data ingestion package for Urban Heat Intelligence (Phase 2)."""

from ingestion.manager import IngestionManager
from ingestion.registry import SourceRegistry

__all__ = [
    "IngestionManager",
    "SourceRegistry",
]
