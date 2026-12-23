"""Geospatial infrastructure package (Phase 4)."""

from geospatial.gates import (
    ActivationGateResult,
    GeospatialDependencyError,
    are_core_geospatial_libs_available,
    check_real_data_activation,
    get_geospatial_dependency_status,
)
from geospatial.lst_processor import (
    ERA5_AIR_TEMP_SCHEMA,
    LANDSAT_LST_SCHEMA,
    MODIS_LST_SCHEMA,
    convert_landsat_dn_to_celsius,
    convert_modis_dn_to_celsius,
)
from geospatial.ndvi_processor import (
    NDVIValidationError,
    compute_ndvi_from_surface_reflectance,
)
from geospatial.population import (
    extract_worldpop_zone_population,
    summarize_population_completeness,
)

__all__ = [
    "ActivationGateResult",
    "ERA5_AIR_TEMP_SCHEMA",
    "GeospatialDependencyError",
    "LANDSAT_LST_SCHEMA",
    "MODIS_LST_SCHEMA",
    "NDVIValidationError",
    "are_core_geospatial_libs_available",
    "check_real_data_activation",
    "compute_ndvi_from_surface_reflectance",
    "convert_landsat_dn_to_celsius",
    "convert_modis_dn_to_celsius",
    "extract_worldpop_zone_population",
    "get_geospatial_dependency_status",
    "summarize_population_completeness",
]
