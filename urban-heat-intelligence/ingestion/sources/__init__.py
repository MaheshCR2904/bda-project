"""Source adapter implementations for Urban Heat Intelligence."""

from ingestion.sources.era5 import ERA5SourceAdapter
from ingestion.sources.landsat import LandsatSourceAdapter
from ingestion.sources.modis import MODISSourceAdapter
from ingestion.sources.openstreetmap import OpenStreetMapSourceAdapter
from ingestion.sources.worldpop import WorldPopSourceAdapter

__all__ = [
    "LandsatSourceAdapter",
    "MODISSourceAdapter",
    "ERA5SourceAdapter",
    "WorldPopSourceAdapter",
    "OpenStreetMapSourceAdapter",
]
