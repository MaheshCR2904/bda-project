"""Project-defined Cooling Priority Score (CPS v1.0) calculation and zone ranking."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from analytics.cooling_validation import (
    summarize_cooling_priority_completeness,
    validate_cooling_priority_inputs,
    validate_cooling_priority_weights,
)

DEFAULT_CPS_WEIGHTS: dict[str, float] = {
    "heat_hazard": 0.30,
    "population_exposure": 0.25,
    "vegetation_deficit": 0.20,
    "built_up_burden": 0.10,
    "heat_inequality": 0.15,
}

DEFAULT_CPS_THRESHOLDS: dict[str, float] = {
    "very_high": 80.0,
    "high": 60.0,
    "medium": 40.0,
}

CPS_SENSITIVITY_SCENARIOS: dict[str, dict[str, float]] = {
    "hazard_focused": {
        "heat_hazard": 0.45,
        "population_exposure": 0.20,
        "vegetation_deficit": 0.15,
        "built_up_burden": 0.10,
        "heat_inequality": 0.10,
    },
    "equity_focused": {
        "heat_hazard": 0.20,
        "population_exposure": 0.25,
        "vegetation_deficit": 0.15,
        "built_up_burden": 0.10,
        "heat_inequality": 0.30,
    },
    "greening_focused": {
        "heat_hazard": 0.25,
        "population_exposure": 0.20,
        "vegetation_deficit": 0.35,
        "built_up_burden": 0.10,
        "heat_inequality": 0.10,
    },
}

CPS_LIMITATIONS: list[str] = [
    "CPS v1.0 and its priority tiers are project-defined analytical planning aids, NOT official municipal or government risk classifications.",
    "Because Phase 5 HII v1.0 already synthesizes LST, population exposure, NDVI, and built-up ratio, including both individual components and HII introduces deliberate multi-factor co-occurrence weighting; sensitivity analysis is reported alongside primary scores.",
    "Min-max normalization is relative to eligible zones in the study area and period; scores cannot be compared directly across cities without joint normalization.",
    "Population density and population exposure differ: density divides WorldPop count by zone area (people/km^2), whereas population exposure in Phase 5 measures total people experiencing elevated LST.",
    "Spatial unit boundaries (Modifiable Areal Unit Problem) and OSM completeness affect built-up indicator fidelity.",
]


def _normalize_series(series: pd.Series, method: str = "min_max") -> tuple[pd.Series, bool]:
    """Normalize a finite numeric Series to [0, 1] and flag zero-variance constants."""
    arr = series.astype(float)
    span = float(arr.max() - arr.min())
    if span <= 1e-12:
        return pd.Series(np.zeros(len(arr), dtype=np.float64), index=series.index), True

    norm_method = method.strip().lower()
    if norm_method == "min_max":
        return ((arr - float(arr.min())) / span).astype(np.float64), False
    if norm_method == "rank_percentile":
        ranks = arr.rank(method="average", ascending=True)
        return ((ranks - 1.0) / max(1, len(arr) - 1)).astype(np.float64), False
    raise ValueError(f"Unsupported CPS normalization method: '{method}'")


def normalize_priority_components(
    valid_df: pd.DataFrame,
    method: str = "min_max",
) -> tuple[pd.DataFrame, list[str]]:
    """Normalize the 5 CPS components over eligible complete zones only."""
    norm_df = valid_df.copy()
    zero_var: list[str] = []

    norm_hh, zv_hh = _normalize_series(norm_df["lst_c"], method=method)
    norm_pe, zv_pe = _normalize_series(norm_df["population_exposure_metric"], method=method)
    norm_ndvi, zv_ndvi = _normalize_series(norm_df["ndvi_mean"], method=method)
    # Constant NDVI yields zero vegetation deficit variation (consistent 0.0) rather than 1.0 artifact.
    norm_vd = pd.Series(np.zeros(len(norm_df), dtype=np.float64), index=norm_df.index) if zv_ndvi else (1.0 - norm_ndvi)
    norm_bu, zv_bu = _normalize_series(norm_df["built_up_ratio"], method=method)
    norm_hi, zv_hi = _normalize_series(norm_df["hii_score"], method=method)

    for label, flag in (
        ("heat_hazard", zv_hh),
        ("population_exposure", zv_pe),
        ("vegetation_deficit", zv_ndvi),
        ("built_up_burden", zv_bu),
        ("heat_inequality", zv_hi),
    ):
        if flag:
            zero_var.append(label)

    norm_df["norm_heat_hazard"] = norm_hh
    norm_df["norm_population_exposure"] = norm_pe
    norm_df["norm_vegetation_deficit"] = norm_vd
    norm_df["norm_built_up_burden"] = norm_bu
    norm_df["norm_heat_inequality"] = norm_hi
    return norm_df, zero_var


def classify_cooling_priority(
    score: float | None,
    thresholds: dict[str, float] | None = None,
) -> str:
    """Classify an eligible CPS score (0-100) into planning priority categories."""
    if score is None or not np.isfinite(score):
        return "insufficient_data"
    t = thresholds or DEFAULT_CPS_THRESHOLDS
    if score >= float(t.get("very_high", 80.0)):
        return "Very High Priority"
    if score >= float(t.get("high", 60.0)):
        return "High Priority"
    if score >= float(t.get("medium", 40.0)):
        return "Medium Priority"
    return "Low Priority"


def rank_cooling_zones(
    scored_df: pd.DataFrame,
    zone_id_col: str = "zone_id",
) -> pd.DataFrame:
    """Assign deterministic integer ranks (1 = highest CPS) with stable tie-breaking."""
    if scored_df.empty:
        return scored_df
    ordered = scored_df.sort_values(
        by=["cooling_priority_score", "hii_score", "lst_c", zone_id_col],
        ascending=[False, False, False, True],
        kind="mergesort",
    ).reset_index(drop=True)
    ordered["priority_rank"] = np.arange(1, len(ordered) + 1, dtype=int)
    return ordered


def _compute_sensitivity_analysis(
    ranked_df: pd.DataFrame,
    scale_max: float,
    zone_id_col: str = "zone_id",
) -> dict[str, Any]:
    """Compare primary CPS rankings against alternative documented weight profiles."""
    if len(ranked_df) < 3:
        return {
            "status": "skipped_too_few_zones",
            "note": "At least 3 valid zones are required for rank sensitivity comparison.",
            "scenarios": {},
        }

    scenarios_out: dict[str, Any] = {}
    base_ranks = ranked_df.set_index(zone_id_col)["priority_rank"]
    top_k = min(3, len(ranked_df))
    base_top_ids = set(ranked_df.head(top_k)[zone_id_col].tolist())

    for name, w_map in CPS_SENSITIVITY_SCENARIOS.items():
        alt_score = scale_max * (
            w_map["heat_hazard"] * ranked_df["norm_heat_hazard"]
            + w_map["population_exposure"] * ranked_df["norm_population_exposure"]
            + w_map["vegetation_deficit"] * ranked_df["norm_vegetation_deficit"]
            + w_map["built_up_burden"] * ranked_df["norm_built_up_burden"]
            + w_map["heat_inequality"] * ranked_df["norm_heat_inequality"]
        )
        alt_df = ranked_df[[zone_id_col, "hii_score", "lst_c"]].copy()
        alt_df["cooling_priority_score"] = alt_score
        alt_ranked = rank_cooling_zones(alt_df, zone_id_col=zone_id_col)
        alt_ranks = alt_ranked.set_index(zone_id_col)["priority_rank"].reindex(base_ranks.index)

        corr = float(base_ranks.corr(alt_ranks, method="spearman"))
        alt_top_ids = set(alt_ranked.head(top_k)[zone_id_col].tolist())
        scenarios_out[name] = {
            "weights": w_map,
            "spearman_rank_correlation": round(corr, 4) if np.isfinite(corr) else None,
            "top_k_overlap_count": len(base_top_ids & alt_top_ids),
            "top_k": top_k,
        }

    return {
        "status": "completed",
        "scenarios": scenarios_out,
    }


def compute_cooling_priority_score(
    df: pd.DataFrame,
    hii_report: dict[str, Any] | None = None,
    lst_col: str = "landsat_lst_mean",
    pop_col: str = "population_sum",
    ndvi_col: str = "ndvi_mean",
    building_col: str = "building_footprint_ratio",
    hii_col: str = "hii_score",
    zone_id_col: str = "zone_id",
    area_col: str = "cell_area_m2",
    lst_sensor: str = "landsat_c2l2",
    weights: dict[str, Any] | None = None,
    thresholds: dict[str, float] | None = None,
    normalization: str = "min_max",
    scale_max: float = 100.0,
    min_valid_zones: int = 2,
    min_completeness_ratio: float = 0.5,
) -> dict[str, Any]:
    """Calculate Cooling Priority Score (CPS v1.0) and deterministic ranks on eligible zones."""
    timestamp_utc = datetime.now(timezone.utc).isoformat()
    validated_weights = validate_cooling_priority_weights(
        dict(weights) if weights is not None else dict(DEFAULT_CPS_WEIGHTS)
    )
    resolved_thresholds = dict(thresholds or DEFAULT_CPS_THRESHOLDS)
    total_zones = int(len(df)) if df is not None else 0

    valid_df, excluded_records, input_issues = validate_cooling_priority_inputs(
        df=df,
        hii_report=hii_report,
        lst_col=lst_col,
        pop_col=pop_col,
        ndvi_col=ndvi_col,
        building_col=building_col,
        hii_col=hii_col,
        zone_id_col=zone_id_col,
        area_col=area_col,
    )

    completeness = summarize_cooling_priority_completeness(
        total_zones=total_zones,
        valid_zones=len(valid_df),
        excluded_records=excluded_records,
        min_completeness_ratio=min_completeness_ratio,
        min_valid_zones=min_valid_zones,
    )

    methodology = {
        "name": "Project-Defined Cooling Priority Score (CPS v1.0)",
        "methodology_version": "1.0",
        "formula": (
            f"CPS = {scale_max:.0f} * ("
            "w_hh * norm(HeatHazard) + "
            "w_pe * norm(PopExposure) + "
            "w_vd * (1 - norm(NDVI)) + "
            "w_bu * norm(BuiltUp) + "
            "w_hi * norm(HII))"
        ),
        "scale": f"0-{scale_max:.0f}",
        "normalization_method": normalization,
        "weights": validated_weights,
        "classification_thresholds": resolved_thresholds,
        "official_standard": False,
        "limitations": CPS_LIMITATIONS,
    }

    if (
        input_issues
        or len(valid_df) < min_valid_zones
        or completeness["completeness_ratio"] < min_completeness_ratio
    ):
        reason = (
            "; ".join(input_issues)
            if input_issues
            else (
                f"Only {len(valid_df)} eligible zone(s) available; minimum {min_valid_zones} required."
                if len(valid_df) < min_valid_zones
                else (
                    f"Completeness ratio ({completeness['completeness_ratio']:.2%}) is below "
                    f"required threshold ({min_completeness_ratio:.2%})."
                )
            )
        )
        return {
            "status": "insufficient_data",
            "computed_at_utc": timestamp_utc,
            "lst_sensor": lst_sensor,
            "reason": reason,
            "completeness": completeness,
            "methodology": methodology,
            "summary": None,
            "sensitivity_analysis": None,
            "ranked_zones": [],
            "excluded_zones_detail": excluded_records,
        }

    norm_df, zero_var_components = normalize_priority_components(valid_df, method=normalization)
    if len(zero_var_components) == 5:
        return {
            "status": "insufficient_data",
            "computed_at_utc": timestamp_utc,
            "lst_sensor": lst_sensor,
            "reason": "Zero spatial variance across all 5 CPS components; meaningful ranking cannot be produced.",
            "completeness": completeness,
            "methodology": methodology,
            "summary": None,
            "sensitivity_analysis": None,
            "ranked_zones": [],
            "excluded_zones_detail": excluded_records,
        }

    cps_series = (
        scale_max
        * (
            validated_weights["heat_hazard"] * norm_df["norm_heat_hazard"]
            + validated_weights["population_exposure"] * norm_df["norm_population_exposure"]
            + validated_weights["vegetation_deficit"] * norm_df["norm_vegetation_deficit"]
            + validated_weights["built_up_burden"] * norm_df["norm_built_up_burden"]
            + validated_weights["heat_inequality"] * norm_df["norm_heat_inequality"]
        )
    ).clip(0.0, scale_max)

    norm_df["cooling_priority_score"] = cps_series
    norm_df["priority_category"] = [
        classify_cooling_priority(float(s), thresholds=resolved_thresholds) for s in cps_series
    ]
    norm_df["status"] = "computed"
    norm_df["exclusion_reasons"] = [[] for _ in range(len(norm_df))]

    ranked_df = rank_cooling_zones(norm_df, zone_id_col=zone_id_col)
    sensitivity = _compute_sensitivity_analysis(
        ranked_df, scale_max=scale_max, zone_id_col=zone_id_col
    )

    category_counts = ranked_df["priority_category"].value_counts().to_dict()
    summary = {
        "eligible_zones_ranked": int(len(ranked_df)),
        "excluded_zones_count": int(len(excluded_records)),
        "mean_cps": float(ranked_df["cooling_priority_score"].mean()),
        "median_cps": float(ranked_df["cooling_priority_score"].median()),
        "min_cps": float(ranked_df["cooling_priority_score"].min()),
        "max_cps": float(ranked_df["cooling_priority_score"].max()),
        "category_counts": {str(k): int(v) for k, v in category_counts.items()},
        "zero_variance_components": zero_var_components,
        "top_priority_zone_id": str(ranked_df.iloc[0][zone_id_col]),
    }

    return {
        "status": "completed",
        "computed_at_utc": timestamp_utc,
        "lst_sensor": lst_sensor,
        "completeness": completeness,
        "methodology": methodology,
        "summary": summary,
        "sensitivity_analysis": sensitivity,
        "ranked_zones": ranked_df.to_dict(orient="records"),
        "excluded_zones_detail": excluded_records,
    }
