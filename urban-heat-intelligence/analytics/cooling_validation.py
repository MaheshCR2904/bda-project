"""Input, weight, and completeness validation for Cooling Priority Ranking (Phase 6)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

REQUIRED_CPS_WEIGHT_KEYS: tuple[str, ...] = (
    "heat_hazard",
    "population_exposure",
    "vegetation_deficit",
    "built_up_burden",
    "heat_inequality",
)


class CoolingValidationError(ValueError):
    """Raised when Cooling Priority weights or configuration parameters are invalid."""


def validate_cooling_priority_weights(weights: dict[str, Any]) -> dict[str, float]:
    """Validate that CPS weights include all 5 factors, are non-negative, and sum to 1.0."""
    if not isinstance(weights, dict):
        raise CoolingValidationError("Cooling priority weights must be provided as a dictionary.")

    missing = [k for k in REQUIRED_CPS_WEIGHT_KEYS if k not in weights]
    if missing:
        raise CoolingValidationError(f"Missing required CPS weight key(s): {missing}")

    extra = [k for k in weights if k not in REQUIRED_CPS_WEIGHT_KEYS]
    if extra:
        raise CoolingValidationError(f"Unexpected CPS weight key(s): {extra}")

    cleaned: dict[str, float] = {}
    for key in REQUIRED_CPS_WEIGHT_KEYS:
        raw_val = weights[key]
        if isinstance(raw_val, bool):
            raise CoolingValidationError(f"CPS weight '{key}' cannot be a boolean.")
        try:
            val = float(raw_val)
        except (TypeError, ValueError) as exc:
            raise CoolingValidationError(
                f"CPS weight '{key}' must be numeric; got {raw_val!r}."
            ) from exc
        if not math.isfinite(val) or val < 0.0:
            raise CoolingValidationError(
                f"CPS weight '{key}' must be finite and non-negative; got {val}."
            )
        cleaned[key] = val

    total = sum(cleaned.values())
    if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-6):
        raise CoolingValidationError(
            f"Cooling priority weights must sum to 1.0 (got {total:.6f})."
        )
    return cleaned


def _merge_phase5_hii(
    df: pd.DataFrame,
    hii_report: dict[str, Any],
    zone_id_col: str,
) -> pd.DataFrame:
    """Attach Phase 5 HII scores onto zone rows without recalculating HII."""
    hii_zones = hii_report.get("zones", [])
    if not hii_zones:
        merged = df.copy()
        merged["hii_score"] = np.nan
        merged["hii_status"] = "missing_phase5_hii"
        return merged

    hii_df = pd.DataFrame(hii_zones)
    keep_cols = [
        c
        for c in (
            zone_id_col,
            "hii_score",
            "hii_status",
            "population_sum",
            "population_exposure_metric",
            "built_up_raw",
        )
        if c in hii_df.columns
    ]
    hii_sub = hii_df[keep_cols].drop_duplicates(subset=[zone_id_col])
    base = df.copy()
    for col in keep_cols:
        if col != zone_id_col and col in base.columns:
            base = base.drop(columns=[col])
    return base.merge(hii_sub, on=zone_id_col, how="left")


def validate_cooling_priority_inputs(
    df: pd.DataFrame,
    hii_report: dict[str, Any] | None = None,
    lst_col: str = "landsat_lst_mean",
    pop_col: str = "population_sum",
    ndvi_col: str = "ndvi_mean",
    building_col: str = "building_footprint_ratio",
    hii_col: str = "hii_score",
    zone_id_col: str = "zone_id",
    area_col: str = "cell_area_m2",
) -> tuple[pd.DataFrame, list[dict[str, Any]], list[str]]:
    """Validate per-zone CPS inputs and strictly exclude incomplete zones.

    Never replaces missing values with zero. Incomplete zones are returned with
    `status = "insufficient_data"`, `cooling_priority_score = None`, and
    `priority_rank = None`.
    """
    input_issues: list[str] = []
    if df is None or df.empty:
        return pd.DataFrame(), [], ["Input zone table is empty (0 zones)."]

    work_df = df.copy()
    if hii_report is not None:
        if hii_report.get("status") != "completed":
            input_issues.append(
                f"Phase 5 HII report is not completed (status={hii_report.get('status')})."
            )
        work_df = _merge_phase5_hii(work_df, hii_report=hii_report, zone_id_col=zone_id_col)

    required_cols = (zone_id_col, lst_col, pop_col, ndvi_col, building_col, hii_col)
    missing_cols = [c for c in required_cols if c not in work_df.columns]
    if missing_cols:
        input_issues.append(f"Missing required CPS column(s): {missing_cols}")
        excluded_all = [
            {
                zone_id_col: row[zone_id_col] if zone_id_col in work_df.columns else f"row_{idx}",
                "status": "insufficient_data",
                "cooling_priority_score": None,
                "priority_rank": None,
                "priority_category": None,
                "exclusion_reasons": [f"missing_column:{c}" for c in missing_cols],
            }
            for idx, row in work_df.iterrows()
        ]
        return pd.DataFrame(), excluded_all, input_issues

    use_area_density = area_col in work_df.columns
    has_hii_status = "hii_status" in work_df.columns
    valid_rows: list[dict[str, Any]] = []
    excluded_rows: list[dict[str, Any]] = []

    for idx, row in work_df.iterrows():
        raw_zid = row[zone_id_col]
        zid = str(raw_zid).strip() if pd.notna(raw_zid) else ""
        reasons: list[str] = []

        if not zid:
            reasons.append("missing_zone_id")

        lst_val = pd.to_numeric(pd.Series([row[lst_col]]), errors="coerce").iloc[0]
        pop_val = pd.to_numeric(pd.Series([row[pop_col]]), errors="coerce").iloc[0]
        ndvi_val = pd.to_numeric(pd.Series([row[ndvi_col]]), errors="coerce").iloc[0]
        built_val = pd.to_numeric(pd.Series([row[building_col]]), errors="coerce").iloc[0]
        hii_val = pd.to_numeric(pd.Series([row[hii_col]]), errors="coerce").iloc[0]

        if pd.isna(lst_val) or not np.isfinite(float(lst_val)):
            reasons.append("missing_or_invalid_lst")
        if pd.isna(pop_val) or not np.isfinite(float(pop_val)):
            reasons.append("missing_or_invalid_population")
        elif float(pop_val) < 0.0:
            reasons.append("negative_population")
        if pd.isna(ndvi_val) or not np.isfinite(float(ndvi_val)):
            reasons.append("missing_or_invalid_ndvi")
        elif not (-1.0 <= float(ndvi_val) <= 1.0):
            reasons.append("out_of_range_ndvi")
        if pd.isna(built_val) or not np.isfinite(float(built_val)):
            reasons.append("missing_or_invalid_built_up")
        elif float(built_val) < 0.0 or float(built_val) > 1.0:
            reasons.append("out_of_range_built_up")
        if pd.isna(hii_val) or not np.isfinite(float(hii_val)):
            reasons.append("missing_or_invalid_hii")
        elif not (0.0 <= float(hii_val) <= 1.0):
            reasons.append("out_of_range_hii")

        if has_hii_status and str(row["hii_status"]) != "computed":
            reasons.append("phase5_hii_not_computed")

        pop_exposure_metric: float | None = None
        if "missing_or_invalid_population" not in reasons and "negative_population" not in reasons:
            pop_f = float(pop_val)
            if "population_exposure_metric" in work_df.columns and pd.notna(
                row["population_exposure_metric"]
            ):
                pem = float(row["population_exposure_metric"])
                if np.isfinite(pem) and pem >= 0.0:
                    pop_exposure_metric = pem
            if pop_exposure_metric is None:
                if use_area_density:
                    area_val = pd.to_numeric(pd.Series([row[area_col]]), errors="coerce").iloc[0]
                    if pd.isna(area_val) or not np.isfinite(float(area_val)) or float(area_val) <= 0.0:
                        reasons.append("invalid_zone_area")
                    else:
                        pop_exposure_metric = pop_f / (float(area_val) / 1_000_000.0)
                else:
                    pop_exposure_metric = pop_f

        if reasons:
            excluded_rows.append(
                {
                    zone_id_col: zid or f"row_{idx}",
                    "status": "insufficient_data",
                    "cooling_priority_score": None,
                    "priority_rank": None,
                    "priority_category": None,
                    "exclusion_reasons": reasons,
                }
            )
            continue

        valid_rows.append(
            {
                zone_id_col: zid,
                "lst_c": float(lst_val),
                "population_sum": float(pop_val),
                "population_exposure_metric": float(pop_exposure_metric),
                "ndvi_mean": float(ndvi_val),
                "built_up_ratio": float(built_val),
                "hii_score": float(hii_val),
            }
        )

    valid_df = pd.DataFrame(valid_rows)
    return valid_df, excluded_rows, input_issues


def summarize_cooling_priority_completeness(
    total_zones: int,
    valid_zones: int,
    excluded_records: list[dict[str, Any]],
    min_completeness_ratio: float,
    min_valid_zones: int,
) -> dict[str, Any]:
    """Build a structured completeness and exclusion summary for CPS."""
    completeness_ratio = float(valid_zones / total_zones) if total_zones > 0 else 0.0
    return {
        "total_zones": int(total_zones),
        "valid_zones": int(valid_zones),
        "excluded_zones": int(len(excluded_records)),
        "completeness_ratio": completeness_ratio,
        "completeness_percentage": round(completeness_ratio * 100.0, 2),
        "min_required_completeness_ratio": float(min_completeness_ratio),
        "min_required_valid_zones": int(min_valid_zones),
    }
