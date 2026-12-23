"""Source adapter registry for Phase 2 ingestion."""

from __future__ import annotations

from ingestion.base import BaseSourceAdapter
from ingestion.sources import (
    ERA5SourceAdapter,
    LandsatSourceAdapter,
    MODISSourceAdapter,
    OpenStreetMapSourceAdapter,
    WorldPopSourceAdapter,
)


class SourceRegistry:
    """Registry mapping configured source identifiers to adapter classes."""

    def __init__(self) -> None:
        self._adapters: dict[str, type[BaseSourceAdapter]] = {}
        self.register_defaults()

    def register_defaults(self) -> None:
        """Register all built-in Phase 2 data source adapters."""
        for adapter_cls in (
            LandsatSourceAdapter,
            MODISSourceAdapter,
            ERA5SourceAdapter,
            WorldPopSourceAdapter,
            OpenStreetMapSourceAdapter,
        ):
            self.register(adapter_cls)

    def register(self, adapter_cls: type[BaseSourceAdapter]) -> None:
        """Register a source adapter class by its source_name."""
        key = adapter_cls.source_name.strip().lower()
        if not key:
            raise ValueError("Source adapter must define a non-empty source_name.")
        self._adapters[key] = adapter_cls

    def list_names(self) -> list[str]:
        """Return all registered source identifiers in registration order."""
        return list(self._adapters.keys())

    def get(self, source_name: str) -> BaseSourceAdapter:
        """Instantiate and return the requested source adapter."""
        key = source_name.strip().lower()
        adapter_cls = self._adapters.get(key)
        if adapter_cls is None:
            available = ", ".join(self.list_names())
            raise KeyError(
                f"Unknown ingestion source '{source_name}'. Available sources: {available}"
            )
        return adapter_cls()
