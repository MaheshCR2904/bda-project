"""Metadata persistence and duplicate-lookup utilities."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ingestion.schemas.dataset_metadata import DatasetMetadata

_SAFE_KEY_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_slug(value: str) -> str:
    cleaned = _SAFE_KEY_RE.sub("_", value.strip()).strip("._-")
    return cleaned or "dataset"


class MetadataStore:
    """Manages reproducible JSON metadata records on local storage."""

    def __init__(self, metadata_dir: Path) -> None:
        self.metadata_dir = Path(metadata_dir)
        self.metadata_dir.mkdir(parents=True, exist_ok=True)

    def metadata_path_for(
        self,
        source: str,
        city: str,
        dataset_name: str,
    ) -> Path:
        """Compute a deterministic JSON metadata file path for a dataset."""
        slug = _safe_slug(f"{source}_{city}_{dataset_name}")
        return self.metadata_dir / f"{slug}.metadata.json"

    def save(self, metadata: DatasetMetadata) -> Path:
        """Validate and persist a DatasetMetadata record as formatted JSON."""
        target_path = self.metadata_path_for(
            source=metadata.dataset_source,
            city=metadata.city,
            dataset_name=metadata.dataset_name,
        )
        temp_path = target_path.with_suffix(".json.part")
        temp_path.write_text(metadata.model_dump_json(indent=2), encoding="utf-8")
        temp_path.replace(target_path)
        return target_path

    def load(self, metadata_path: Path) -> DatasetMetadata:
        """Load and validate a DatasetMetadata JSON file."""
        raw = json.loads(Path(metadata_path).read_text(encoding="utf-8"))
        return DatasetMetadata.model_validate(raw)

    def list_all(
        self,
        source: str | None = None,
        city: str | None = None,
    ) -> list[DatasetMetadata]:
        """List all persisted metadata records, optionally filtered by source/city."""
        records: list[DatasetMetadata] = []
        if not self.metadata_dir.exists():
            return records

        for path in sorted(self.metadata_dir.glob("*.metadata.json")):
            try:
                record = self.load(path)
            except Exception:
                continue
            if source and record.dataset_source.lower() != source.lower():
                continue
            if city and record.city.lower() != city.lower():
                continue
            records.append(record)
        return records

    def find_existing_validated(
        self,
        source: str,
        city: str,
        dataset_name: str,
    ) -> DatasetMetadata | None:
        """Return an existing validated metadata record if present."""
        path = self.metadata_path_for(source=source, city=city, dataset_name=dataset_name)
        if not path.exists():
            return None
        try:
            record = self.load(path)
        except Exception:
            return None
        if record.validation_status == "validated" and record.download_status in {
            "downloaded",
            "skipped",
        }:
            return record
        return None
