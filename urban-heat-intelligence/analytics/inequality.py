"""Transparent, project-defined Heat Inequality Index (HII v1.0) implementation."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

DEFAULT_HII_WEIGHTS: dict[str, float] = {
    "heat_hazard_lst": 0.45,
    "population_exposure": 0.30,
    "vegetation_deficit": 0.15,
    "built_up_burden": 0.10,
}

HII_LIMITATIONS: list[str] = [
    "HII v1.0 is a project-defined relative intra-city composite index normalized via min-max scaling across valid zones; scores are not directly comparable across different cities or dates without joint normalization.",
    "Index values depend on spatial unit definition (Modifiable Areal Unit Problem / grid size).",
    "Built-up burden relies on OpenStreetMap coverage, which can vary across neighborhoods.",
    "WorldPop 100m grids represent top-down census disaggregation rather than direct household enumeration.",
    "Cooling Priority ranking is intentionally excluded in Phase 5 and deferred to Phase 6.",
]


def _min_max_normalize(series: pd.Series) -> tuple[pd.Series, bool]:
    """Min-max normalize a numeric series to [0, 1]; returns (normalized, zero_variance)."""
    s_min = float(series.min())
    s_max = float(series.max())
    span = s_max - s_min
    if span <= 1e-12:
        return pd.Series(np.zeros(len(series), dtype=np.float64), index=series.index), True
    return ((series - s_min) / span).astype(np.float64), False


def classify_hii_tier(score: float | None) -> str:
    """Assign a descriptive relative tier to a valid HII score in [0, 1]."""
    if score is None or not np.isfinite(score):
        return "excluded_incomplete_data"
    if score >= 0.75:
        return "very_high"
    if score >= 0.50:
        return "high"
    if score >= 0.25:
        return "moderate"
    return "low"


def compute_heat_inequality_index(
    df: pd.DataFrame,
    lst_col: str = "landsat_lst_mean",
    pop_col: str = "population_sum",
    ndvi_col: str = "ndvi_mean",
    area_col: str = "cell_area_m2",
    building_col: str = "building_footprint_ratio",
    green_col: str = "green_space_ratio",
    zone_id_col: str = "zone_id",
    lst_sensor: str = "landsat_c2l2",
    weights: dict[str, float] | None = None,
    min_valid_zones: int = 2,
    min_completeness_ratio: float = 0.5,
) -> dict[str, Any]:
    """Calculate the composite Heat Inequality Index (HII v1.0) on complete zones only.

    Formula (for valid zones with complete required inputs):
        HII = w_lst * norm(LST)
            + w_pop * norm(PopulationDensity_or_Count)
            + w_veg * (1 - norm(NDVI))
            + w_built * norm(BuiltUpRatio)

    Strict Safeguards:
    - Never replaces missing LST, population, or NDVI values with zero.
    - Excludes incomplete zones from both min-max scaling and HII scoring.
    - Returns `status="insufficient_data"` if valid zone count or completeness ratio
      is below configured thresholds.
    """
    timestamp_utc = datetime.now(timezone.utc).isoformat()
    total_zones = int(len(df))
    base_weights = dict(weights or DEFAULT_HII_WEIGHTS)

    missing_required_cols = [
        c for c in (zone_id_col, lst_col, pop_col, ndvi_col) if c not in df.columns
    ]
    if missing_required_cols or total_zones == 0:
        return {
            "status": "insufficient_data",
            "computed_at_utc": timestamp_utc,
            "lst_sensor": lst_sensor,
            "reason": (
                f"Missing required columns for HII: {missing_required_cols}"
                if missing_required_cols
                else "Input zone table is empty (0 zones)."
            ),
            "completeness": {
                "total_zones": total_zones,
                "valid_zones": 0,
                "excluded_zones": total_zones,
                "completeness_ratio": 0.0,
                "min_required_completeness_ratio": float(min_completeness_ratio),
                "min_required_valid_zones": int(min_valid_zones),
            },
            "methodology": {
                "name": "Composite Heat Inequality Index (HII v1.0)",
                "normalization": "min_max",
                "configured_weights": base_weights,
                "limitations": HII_LIMITATIONS,
            },
            "summary": None,
            "zones": [],
            "excluded_zones_detail": [],
        }

    has_building = building_col in df.columns
    has_green = green_col in df.columns
    built_up_active = has_building or has_green

    if built_up_active:
        effective_weights = dict(base_weights)
    else:
        # Transparently re-normalize weights across the 3 available core dimensions.
        core_keys = ("heat_hazard_lst", "population_exposure", "vegetation_deficit")
        core_sum = sum(float(base_weights.get(k, 0.0)) for k in core_keys)
        effective_weights = {
            k: (float(base_weights.get(k, 0.0)) / core_sum if core_sum > 0 else 1.0 / 3.0)
            for k in core_keys
        }
        effective_weights["built_up_burden"] = 0.0

    use_area_density = area_col in df.columns
    valid_records: list[dict[str, Any]] = []
    excluded_records: list[dict[str, Any]] = []

    for _, row in df.iterrows():
        zid = row[zone_id_col]
        lst_val = pd.to_numeric(pd.Series([row[lst_col]]), errors="coerce").iloc[0]
        pop_val = pd.to_numeric(pd.Series([row[pop_col]]), errors="coerce").iloc[0]
        ndvi_val = pd.to_numeric(pd.Series([row[ndvi_col]]), errors="coerce").iloc[0]

        reasons: list[str] = []
        if pd.isna(lst_val) or not np.isfinite(float(lst_val)):
            reasons.append("missing_lst")
        if pd.isna(pop_val) or not np.isfinite(float(pop_val)):
            reasons.append("missing_population")
        elif float(pop_val) < 0.0:
            reasons.append("negative_population")
        if pd.isna(ndvi_val) or not np.isfinite(float(ndvi_val)):
            reasons.append("missing_ndvi")
        elif not (-1.0 <= float(ndvi_val) <= 1.0):
            reasons.append("out_of_range_ndvi")

        pop_metric: float | None = None
        if "missing_population" not in reasons and "negative_population" not in reasons:
            pop_f = float(pop_val)
            if use_area_density:
                area_val = pd.to_numeric(pd.Series([row[area_col]]), errors="coerce").iloc[0]
                if pd.isna(area_val) or float(area_val) <= 0.0:
                    reasons.append("invalid_zone_area")
                else:
                    pop_metric = pop_f / (float(area_val) / 1_000_000.0)
            else:
                pop_metric = pop_f

        built_val: float | None = None
        if built_up_active:
            if has_building:
                b_raw = pd.to_numeric(pd.Series([row[building_col]]), errors="coerce").iloc[0]
                if pd.notna(b_raw) and np.isfinite(float(b_raw)) and float(b_raw) >= 0.0:
                    built_val = float(b_raw)
            if built_val is None and has_green:
                g_raw = pd.to_numeric(pd.Series([row[green_col]]), errors="coerce").iloc[0]
                if pd.notna(g_raw) and np.isfinite(float(g_raw)) and 0.0 <= float(g_raw) <= 1.0:
                    built_val = 1.0 - float(g_raw)
            if built_val is None:
                reasons.append("missing_land_use_indicator")

        if reasons:
            excluded_records.append(
                {
                    zone_id_col: zid,
                    "hii_score": None,
                    "hii_tier": "excluded_incomplete_data",
                    "hii_status": "excluded_incomplete_data",
                    "exclusion_reasons": reasons,
                }
            )
            continue

        valid_records.append(
            {
                zone_id_col: zid,
                "lst_c": float(lst_val),
                "population_sum": float(pop_val),
                "population_exposure_metric": float(pop_metric),
                "ndvi_mean": float(ndvi_val),
                "built_up_raw": float(built_val) if built_val is not None else 0.0,
            }
        )

    valid_count = len(valid_records)
    excluded_count = len(excluded_records)
    completeness_ratio = float(valid_count / total_zones) if total_zones > 0 else 0.0

    completeness_info = {
        "total_zones": total_zones,
        "valid_zones": valid_count,
        "excluded_zones": excluded_count,
        "completeness_ratio": completeness_ratio,
        "min_required_completeness_ratio": float(min_completeness_ratio),
        "min_required_valid_zones": int(min_valid_zones),
    }

    methodology_info = {
        "name": "Composite Heat Inequality Index (HII v1.0)",
        "formula": (
            "HII = w_lst * norm(LST) + w_pop * norm(PopMetric) "
            "+ w_veg * (1 - norm(NDVI)) + w_built * norm(BuiltUp)"
        ),
        "normalization": "min_max",
        "population_metric_basis": (
            "population_density_per_km2" if use_area_density else "population_sum"
        ),
        "built_up_source": (
            building_col
            if has_building
            else (f"1 - {green_col}" if has_green else "unavailable_renormalized")
        ),
        "configured_weights": base_weights,
        "effective_weights": effective_weights,
        "limitations": HII_LIMITATIONS,
    }

    if valid_count < min_valid_zones or completeness_ratio < min_completeness_ratio:
        reason = (
            f"Only {valid_count} valid zone(s) available; minimum {min_valid_zones} required for min-max normalization."
            if valid_count < min_valid_zones
            else (
                f"Completeness ratio ({completeness_ratio:.2%}) is below required "
                f"threshold ({min_completeness_ratio:.2%})."
            )
        )
        return {
            "status": "insufficient_data",
            "computed_at_utc": timestamp_utc,
            "lst_sensor": lst_sensor,
            "reason": reason,
            "completeness": completeness_info,
            "methodology": methodology_info,
            "summary": None,
            "zones": excluded_records,
            "excluded_zones_detail": excluded_records,
        }

    vdf = pd.DataFrame(valid_records)
    norm_lst, zv_lst = _min_max_normalize(vdf["lst_c"])
    norm_pop, zv_pop = _min_max_normalize(vdf["population_exposure_metric"])
    norm_ndvi, zv_ndvi = _min_max_normalize(vdf["ndvi_mean"])
    veg_deficit = 1.0 - norm_ndvi
    if built_up_active:
        norm_built, zv_built = _min_max_normalize(vdf["built_up_raw"])
    else:
        norm_built, zv_built = pd.Series(np.zeros(len(vdf))), True

    if zv_lst and zv_pop and zv_ndvi:
        return {
            "status": "insufficient_data",
            "computed_at_utc": timestamp_utc,
            "lst_sensor": lst_sensor,
            "reason": "Zero spatial variance across all core HII components; cannot compute meaningful relative inequality index.",
            "completeness": completeness_info,
            "methodology": methodology_info,
            "summary": None,
            "zones": excluded_records,
            "excluded_zones_detail": excluded_records,
        }

    hii_series = (
        effective_weights["heat_hazard_lst"] * norm_lst
        + effective_weights["population_exposure"] * norm_pop
        + effective_weights["vegetation_deficit"] * veg_deficit
        + effective_weights["built_up_burden"] * norm_built
    ).clip(0.0, 1.0)

    vdf["norm_heat_hazard_lst"] = norm_lst
    vdf["norm_population_exposure"] = norm_pop
    vdf["norm_vegetation_deficit"] = veg_deficit
    vdf["norm_built_up_burden"] = norm_built
    vdf["hii_score"] = hii_series
    vdf["hii_tier"] = [classify_hii_tier(float(s)) for s in hii_series]
    vdf["hii_status"] = "computed"
    vdf["exclusion_reasons"] = [[] for _ in range(len(vdf))]

    scored_records = vdf.to_dict(orient="records")
    all_zones = scored_records + excluded_records

    tier_counts = vdf["hii_tier"].value_counts().to_dict()
    summary = {
        "mean_hii_score": float(hii_series.mean()),
        "median_hii_score": float(hii_series.median()),
        "min_hii_score": float(hii_series.min()),
        "max_hii_score": float(hii_series.max()),
        "std_hii_score": float(hii_series.std(ddof=0)),
        "tier_counts": {str(k): int(v) for k, v in tier_counts.items()},
        "zero_variance_components": [
            name
            for name, zv in (
                ("heat_hazard_lst", zv_lst),
                ("population_exposure", zv_pop),
                ("vegetation_deficit", zv_ndvi),
                ("built_up_burden", zv_built),
            )
            if zv
        ],
    }

    return {
        "status": "completed",
        "computed_at_utc": timestamp_utc,
        "lst_sensor": lst_sensor,
        "completeness": completeness_info,
        "methodology": methodology_info,
        "summary": summary,
        "zones": all_zones,
        "excluded_zones_detail": excluded_records,
    }
