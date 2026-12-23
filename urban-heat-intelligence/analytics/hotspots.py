"""Spatial hotspot analysis infrastructure (Getis-Ord Gi* local statistic)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd


def _standard_normal_two_sided_p(z: float) -> float:
    """Compute exact two-sided p-value for a standard normal z-score using erfc."""
    return float(math.erfc(abs(z) / math.sqrt(2.0)))


def classify_gi_star(z_score: float | None, p_value: float | None, alpha: float = 0.05) -> str:
    """Classify local Getis-Ord Gi* z-score and p-value into hotspot categories."""
    if z_score is None or p_value is None or not math.isfinite(z_score):
        return "insufficient_neighbors"
    if p_value <= 0.01:
        return "hotspot_99" if z_score > 0 else "coldspot_99"
    if p_value <= alpha:
        return "hotspot_95" if z_score > 0 else "coldspot_95"
    return "not_significant"


def compute_getis_ord_gi_star(
    df: pd.DataFrame,
    value_col: str,
    x_col: str = "centroid_x_m",
    y_col: str = "centroid_y_m",
    distance_band_meters: float = 1500.0,
    min_neighbors: int = 3,
    alpha: float = 0.05,
    include_self: bool = True,
) -> pd.DataFrame:
    """Compute local Getis-Ord Gi* z-scores and p-values over metric centroids.

    Follows Ord & Getis (1995) local Gi* statistic with binary distance-band weights.
    Rows with missing `value_col` or fewer than `min_neighbors` neighbors are marked
    `insufficient_neighbors` rather than forced into spurious clusters.
    """
    required = {value_col, x_col, y_col}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns for hotspot analysis: {sorted(missing)}")

    out = df.copy()
    valid_mask = (
        out[value_col].notna()
        & np.isfinite(out[value_col].astype(float))
        & out[x_col].notna()
        & out[y_col].notna()
    )

    out["gi_star_z"] = np.nan
    out["gi_star_p"] = np.nan
    out["neighbor_count"] = 0
    out["hotspot_class"] = "insufficient_neighbors"

    valid_idx = out.index[valid_mask]
    n = len(valid_idx)
    if n < max(3, min_neighbors + 1):
        return out

    vals = out.loc[valid_idx, value_col].astype(float).to_numpy()
    coords = out.loc[valid_idx, [x_col, y_col]].astype(float).to_numpy()

    x_mean = float(np.mean(vals))
    s_std = float(np.std(vals, ddof=0))
    if s_std <= 1e-12:
        # Constant field has zero spatial variance.
        out.loc[valid_idx, "gi_star_z"] = 0.0
        out.loc[valid_idx, "gi_star_p"] = 1.0
        out.loc[valid_idx, "hotspot_class"] = "not_significant"
        return out

    # Pairwise Euclidean distance matrix in meters.
    diff = coords[:, None, :] - coords[None, :, :]
    dist_mat = np.sqrt(np.sum(diff * diff, axis=2))
    weights = (dist_mat <= distance_band_meters).astype(np.float64)
    if not include_self:
        np.fill_diagonal(weights, 0.0)

    z_scores: list[float] = []
    p_values: list[float] = []
    neighbor_counts: list[int] = []
    classes: list[str] = []

    for i in range(n):
        w_i = weights[i]
        # Count neighbors excluding self when checking min_neighbors.
        n_neighbors = int(np.sum(w_i)) - (1 if include_self else 0)
        neighbor_counts.append(max(0, n_neighbors))

        if n_neighbors < min_neighbors:
            z_scores.append(float("nan"))
            p_values.append(float("nan"))
            classes.append("insufficient_neighbors")
            continue

        sum_w = float(np.sum(w_i))
        sum_w_sq = float(np.sum(w_i * w_i))
        denom_inner = (n * sum_w_sq - sum_w * sum_w) / (n - 1)
        if denom_inner <= 0:
            z_scores.append(float("nan"))
            p_values.append(float("nan"))
            classes.append("insufficient_neighbors")
            continue

        numerator = float(np.dot(w_i, vals)) - x_mean * sum_w
        denom = s_std * math.sqrt(denom_inner)
        z = numerator / denom if denom > 0 else 0.0
        p = _standard_normal_two_sided_p(z)
        z_scores.append(z)
        p_values.append(p)
        classes.append(classify_gi_star(z, p, alpha=alpha))

    out.loc[valid_idx, "gi_star_z"] = z_scores
    out.loc[valid_idx, "gi_star_p"] = p_values
    out.loc[valid_idx, "neighbor_count"] = neighbor_counts
    out.loc[valid_idx, "hotspot_class"] = classes
    return out
