"""Urban heat spatial, temporal, exposure, and inequality analytics package."""

from analytics.cooling_priority import (
    classify_cooling_priority,
    compute_cooling_priority_score,
    normalize_priority_components,
    rank_cooling_zones,
)
from analytics.cooling_recommendations import generate_cooling_recommendations
from analytics.cooling_validation import (
    CoolingValidationError,
    summarize_cooling_priority_completeness,
    validate_cooling_priority_inputs,
    validate_cooling_priority_weights,
)
from analytics.exposure import assign_temperature_band, compute_population_exposure
from analytics.hotspots import classify_gi_star, compute_getis_ord_gi_star
from analytics.inequality import classify_hii_tier, compute_heat_inequality_index
from analytics.phase5_pipeline import (
    load_persisted_phase5_results,
    run_phase5_inequality_analytics,
)
from analytics.phase6_pipeline import (
    load_persisted_cooling_priority_results,
    run_phase6_cooling_priority,
)
from analytics.pipeline import run_phase4_geospatial_analytics
from analytics.temporal import (
    compare_landsat_vs_modis_coverage,
    compare_lst_vs_era5_air_context,
    compare_periods,
    compute_temporal_summary,
)

__all__ = [
    "CoolingValidationError",
    "assign_temperature_band",
    "classify_cooling_priority",
    "classify_gi_star",
    "classify_hii_tier",
    "compare_landsat_vs_modis_coverage",
    "compare_lst_vs_era5_air_context",
    "compare_periods",
    "compute_cooling_priority_score",
    "compute_getis_ord_gi_star",
    "compute_heat_inequality_index",
    "compute_population_exposure",
    "compute_temporal_summary",
    "generate_cooling_recommendations",
    "load_persisted_cooling_priority_results",
    "load_persisted_phase5_results",
    "normalize_priority_components",
    "rank_cooling_zones",
    "run_phase4_geospatial_analytics",
    "run_phase5_inequality_analytics",
    "run_phase6_cooling_priority",
    "summarize_cooling_priority_completeness",
    "validate_cooling_priority_inputs",
    "validate_cooling_priority_weights",
]
