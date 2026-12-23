"""Population heat exposure analysis across temperature zones (Phase 5)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence

import numpy as np
import pandas as pd


def assign_temperature_band(
    temp_c: float,
    band_edges_c: Sequence[float] = (25.0, 30.0, 35.0, 40.0),
) -> str:
    """Assign a Celsius temperature value to a descriptive exposure band label."""
    edges = sorted(float(e) for e in band_edges_c)
    if not edges:
        return "all_valid"
    if temp_c < edges[0]:
        return f"<{edges[0]:.1f}C"
    for low, high in zip(edges[:-1], edges[1:]):
        if low <= temp_c < high:
            return f"{low:.1f}-{high:.1f}C"
    return f">={edges[-1]:.1f}C"


def _ordered_band_labels(band_edges_c: Sequence[float]) -> list[str]:
    edges = sorted(float(e) for e in band_edges_c)
    if not edges:
        return ["all_valid"]
    labels = [f"<{edges[0]:.1f}C"]
    labels.extend(f"{low:.1f}-{high:.1f}C" for low, high in zip(edges[:-1], edges[1:]))
    labels.append(f">={edges[-1]:.1f}C")
    return labels


def compute_population_exposure(
    df: pd.DataFrame,
    lst_col: str = "landsat_lst_mean",
    pop_col: str = "population_sum",
    zone_id_col: str = "zone_id",
    lst_sensor: str = "landsat_c2l2",
    band_edges_c: Sequence[float] = (25.0, 30.0, 35.0, 40.0),
    min_completeness_ratio: float = 0.5,
) -> dict[str, Any]:
    """Compute population-weighted LST exposure and temperature-band distribution.

    Strictly excludes any zone missing temperature or population (never zero-imputes).
    Returns `status="insufficient_data"` if completeness falls below
    `min_completeness_ratio` or total valid population is not positive.
    """
    timestamp_utc = datetime.now(timezone.utc).isoformat()
    total_zones = int(len(df))

    missing_cols = [c for c in (zone_id_col, lst_col, pop_col) if c not in df.columns]
    if missing_cols or total_zones == 0:
        return {
            "status": "insufficient_data",
            "computed_at_utc": timestamp_utc,
            "lst_sensor": lst_sensor,
            "lst_column": lst_col,
            "population_column": pop_col,
            "reason": (
                f"Missing required columns: {missing_cols}"
                if missing_cols
                else "Input zone table is empty (0 zones)."
            ),
            "completeness": {
                "total_zones": total_zones,
                "valid_zones": 0,
                "excluded_zones": total_zones,
                "completeness_ratio": 0.0,
                "min_required_completeness_ratio": float(min_completeness_ratio),
            },
            "population_weighted_lst_c": None,
            "unweighted_mean_lst_c": None,
            "exposure_delta_c": None,
            "total_exposed_population": None,
            "temperature_bands": [],
            "excluded_zones_detail": [],
        }

    valid_rows: list[dict[str, Any]] = []
    excluded_rows: list[dict[str, Any]] = []

    for _, row in df.iterrows():
        zid = row[zone_id_col]
        raw_lst = row[lst_col]
        raw_pop = row[pop_col]

        reasons: list[str] = []
        lst_val = pd.to_numeric(pd.Series([raw_lst]), errors="coerce").iloc[0]
        pop_val = pd.to_numeric(pd.Series([raw_pop]), errors="coerce").iloc[0]

        if pd.isna(lst_val) or not np.isfinite(float(lst_val)):
            reasons.append("missing_lst")
        if pd.isna(pop_val) or not np.isfinite(float(pop_val)):
            reasons.append("missing_population")
        elif float(pop_val) < 0.0:
            reasons.append("negative_population")

        if reasons:
            excluded_rows.append(
                {
                    zone_id_col: zid,
                    "exclusion_reasons": reasons,
                }
            )
            continue

        lst_f = float(lst_val)
        pop_f = float(pop_val)
        band = assign_temperature_band(lst_f, band_edges_c=band_edges_c)
        valid_rows.append(
            {
                zone_id_col: zid,
                "lst_c": lst_f,
                "population": pop_f,
                "temperature_band": band,
            }
        )

    valid_count = len(valid_rows)
    excluded_count = len(excluded_rows)
    completeness_ratio = float(valid_count / total_zones) if total_zones > 0 else 0.0

    completeness_info = {
        "total_zones": total_zones,
        "valid_zones": valid_count,
        "excluded_zones": excluded_count,
        "completeness_ratio": completeness_ratio,
        "min_required_completeness_ratio": float(min_completeness_ratio),
    }

    if valid_count == 0 or completeness_ratio < min_completeness_ratio:
        reason = (
            "No zones have both valid LST and valid population."
            if valid_count == 0
            else (
                f"Completeness ratio ({completeness_ratio:.2%}) is below required "
                f"threshold ({min_completeness_ratio:.2%})."
            )
        )
        return {
            "status": "insufficient_data",
            "computed_at_utc": timestamp_utc,
            "lst_sensor": lst_sensor,
            "lst_column": lst_col,
            "population_column": pop_col,
            "reason": reason,
            "completeness": completeness_info,
            "population_weighted_lst_c": None,
            "unweighted_mean_lst_c": None,
            "exposure_delta_c": None,
            "total_exposed_population": None,
            "temperature_bands": [],
            "excluded_zones_detail": excluded_rows,
        }

    valid_df = pd.DataFrame(valid_rows)
    total_pop = float(valid_df["population"].sum())
    if total_pop <= 0.0:
        return {
            "status": "insufficient_data",
            "computed_at_utc": timestamp_utc,
            "lst_sensor": lst_sensor,
            "lst_column": lst_col,
            "population_column": pop_col,
            "reason": "Total valid population across included zones is zero; cannot compute population-weighted LST.",
            "completeness": completeness_info,
            "population_weighted_lst_c": None,
            "unweighted_mean_lst_c": float(valid_df["lst_c"].mean()),
            "exposure_delta_c": None,
            "total_exposed_population": 0.0,
            "temperature_bands": [],
            "excluded_zones_detail": excluded_rows,
        }

    pop_weighted_lst = float((valid_df["lst_c"] * valid_df["population"]).sum() / total_pop)
    unweighted_mean_lst = float(valid_df["lst_c"].mean())

    band_summaries: list[dict[str, Any]] = []
    for label in _ordered_band_labels(band_edges_c):
        subset = valid_df[valid_df["temperature_band"] == label]
        band_pop = float(subset["population"].sum()) if not subset.empty else 0.0
        band_summaries.append(
            {
                "band": label,
                "zone_count": int(len(subset)),
                "population_sum": band_pop,
                "population_share_pct": float((band_pop / total_pop) * 100.0),
            }
        )

    return {
        "status": "completed",
        "computed_at_utc": timestamp_utc,
        "lst_sensor": lst_sensor,
        "lst_column": lst_col,
        "population_column": pop_col,
        "completeness": completeness_info,
        "population_weighted_lst_c": pop_weighted_lst,
        "unweighted_mean_lst_c": unweighted_mean_lst,
        "exposure_delta_c": pop_weighted_lst - unweighted_mean_lst,
        "total_exposed_population": total_pop,
        "temperature_bands": band_summaries,
        "excluded_zones_detail": excluded_rows,
    }
