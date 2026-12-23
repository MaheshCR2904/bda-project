"""Temporal aggregation and cross-sensor comparison helpers (Phase 4)."""

from __future__ import annotations

from typing import Any

import pandas as pd


def compute_temporal_summary(
    df: pd.DataFrame,
    date_col: str,
    value_col: str,
    sensor_name: str,
    temperature_domain: str = "land_surface_temperature",
) -> dict[str, Any]:
    """Summarize observations ordered by date without conflating sensor domains."""
    if df.empty or date_col not in df.columns or value_col not in df.columns:
        return {
            "sensor": sensor_name,
            "temperature_domain": temperature_domain,
            "observation_count": 0,
            "series": [],
        }

    work = df[[date_col, value_col]].dropna().copy()
    work[date_col] = pd.to_datetime(work[date_col]).dt.strftime("%Y-%m-%d")
    grouped = (
        work.groupby(date_col, as_index=False)[value_col]
        .agg(["mean", "min", "max", "count"])
        .reset_index()
        .sort_values(date_col)
    )
    series = [
        {
            "date": row[date_col],
            "mean": float(row["mean"]),
            "min": float(row["min"]),
            "max": float(row["max"]),
            "count": int(row["count"]),
        }
        for _, row in grouped.iterrows()
    ]
    return {
        "sensor": sensor_name,
        "temperature_domain": temperature_domain,
        "observation_count": int(len(work)),
        "overall_mean": float(work[value_col].mean()) if len(work) > 0 else None,
        "series": series,
    }


def compare_periods(
    baseline_values: list[float] | pd.Series,
    comparison_values: list[float] | pd.Series,
    baseline_label: str = "baseline",
    comparison_label: str = "comparison",
) -> dict[str, Any]:
    """Compute descriptive delta statistics between two observation periods."""
    base_s = pd.Series(baseline_values, dtype="float64").dropna()
    comp_s = pd.Series(comparison_values, dtype="float64").dropna()
    if base_s.empty or comp_s.empty:
        return {
            "status": "insufficient_data",
            "baseline_label": baseline_label,
            "comparison_label": comparison_label,
            "delta_mean": None,
        }

    base_mean = float(base_s.mean())
    comp_mean = float(comp_s.mean())
    delta = comp_mean - base_mean
    pct = (delta / abs(base_mean) * 100.0) if abs(base_mean) > 1e-12 else None
    return {
        "status": "ok",
        "baseline_label": baseline_label,
        "comparison_label": comparison_label,
        "baseline_mean": base_mean,
        "comparison_mean": comp_mean,
        "delta_mean": delta,
        "percent_change": pct,
        "baseline_n": int(len(base_s)),
        "comparison_n": int(len(comp_s)),
    }


def compare_landsat_vs_modis_coverage(
    landsat_df: pd.DataFrame,
    modis_df: pd.DataFrame,
    date_col: str = "observation_date",
) -> dict[str, Any]:
    """Compare temporal coverage and descriptive summaries keeping 30m Landsat & 1000m MODIS distinct."""
    ls_dates = set(landsat_df[date_col].dropna().astype(str)) if not landsat_df.empty else set()
    md_dates = set(modis_df[date_col].dropna().astype(str)) if not modis_df.empty else set()
    return {
        "landsat_resolution_m": 30,
        "modis_resolution_m": 1000,
        "resolution_equivalent": False,
        "landsat_unique_dates": len(ls_dates),
        "modis_unique_dates": len(md_dates),
        "overlapping_dates": sorted(ls_dates & md_dates),
    }


def compare_lst_vs_era5_air_context(
    lst_series: list[dict[str, Any]],
    era5_series: list[dict[str, Any]],
    lst_sensor: str,
) -> dict[str, Any]:
    """Align satellite LST and ERA5 2m air temperature by date while keeping domains separate."""
    era5_by_date = {str(item["date"]): item for item in era5_series if "date" in item}
    paired: list[dict[str, Any]] = []
    for item in lst_series:
        dt = str(item.get("date"))
        if dt in era5_by_date:
            lst_mean = item.get("mean")
            air_mean = era5_by_date[dt].get("mean")
            paired.append(
                {
                    "date": dt,
                    "lst_sensor": lst_sensor,
                    "lst_mean_c": lst_mean,
                    "era5_air_temp_2m_mean_c": air_mean,
                    "surface_minus_air_diff_c": (
                        float(lst_mean) - float(air_mean)
                        if lst_mean is not None and air_mean is not None
                        else None
                    ),
                }
            )
    return {
        "lst_sensor": lst_sensor,
        "temperature_comparison_note": (
            "Satellite radiometric LST and ERA5 2m air temperature are physically distinct quantities."
        ),
        "paired_observations": paired,
    }
