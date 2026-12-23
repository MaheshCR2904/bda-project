"""Preliminary cooling intervention recommendation generator (Phase 6)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

RECOMMENDATION_STATUS = "preliminary_analytical_suggestion_requires_local_feasibility"

INTERVENTION_CATALOG: dict[str, dict[str, str]] = {
    "urban_tree_plantation": {
        "label": "Urban Tree Plantation",
        "limitation": "Requires ground survey of soil depth, underground utilities, sidewalk width, and maintenance capacity.",
    },
    "green_corridor_development": {
        "label": "Green Corridor Development",
        "limitation": "Requires municipal right-of-way verification and traffic/pedestrian corridor feasibility analysis.",
    },
    "park_and_green_space_improvement": {
        "label": "Park and Green-Space Improvement",
        "limitation": "Requires parcel ownership verification, water-supply assessment, and community access planning.",
    },
    "cool_roof_programmes": {
        "label": "Cool-Roof Programmes",
        "limitation": "Requires roof material, structural condition, and building ownership/tenant feasibility checks.",
    },
    "urban_shade_infrastructure": {
        "label": "Urban Shade Infrastructure",
        "limitation": "Requires pedestrian volume audit, street-width clearance, and municipal engineering approval.",
    },
    "permeable_surface_improvement": {
        "label": "Permeable Surface Improvement",
        "limitation": "Requires local drainage, soil infiltration, and load-bearing pavement engineering tests.",
    },
    "vegetation_restoration_and_protection": {
        "label": "Restoration and Protection of Existing Vegetation",
        "limitation": "Requires ecological inspection and land-tenure verification to assess degradation drivers.",
    },
}


def _make_recommendation(
    zone: dict[str, Any],
    intervention_type: str,
    justification: str,
    supporting_indicators: dict[str, Any],
) -> dict[str, Any]:
    meta = INTERVENTION_CATALOG[intervention_type]
    return {
        "zone_id": zone["zone_id"],
        "priority_rank": zone["priority_rank"],
        "priority_category": zone["priority_category"],
        "cooling_priority_score": zone["cooling_priority_score"],
        "intervention_type": intervention_type,
        "intervention_label": meta["label"],
        "justification": justification,
        "supporting_indicators": supporting_indicators,
        "limitations": (
            f"{meta['limitation']} Preliminary analytical suggestion only; does not represent "
            "an approved municipal budget, engineering design, or government commitment."
        ),
        "recommendation_status": RECOMMENDATION_STATUS,
    }


def generate_cooling_recommendations(
    priority_result: dict[str, Any],
    high_threshold: float = 0.60,
    critical_threshold: float = 0.75,
) -> dict[str, Any]:
    """Generate preliminary, indicator-linked cooling suggestions for eligible zones only."""
    timestamp_utc = datetime.now(timezone.utc).isoformat()
    status = priority_result.get("status")
    if status != "completed":
        return {
            "status": status or "insufficient_data",
            "generated_at_utc": timestamp_utc,
            "reason": priority_result.get(
                "reason",
                "Recommendations cannot be generated until CPS scoring completes on valid zones.",
            ),
            "methodology_note": (
                "Preliminary analytical planning suggestions only; no site feasibility, cost, "
                "or government commitment is implied."
            ),
            "recommendation_count": 0,
            "recommendations": [],
        }

    ranked_zones = priority_result.get("ranked_zones", [])
    recommendations: list[dict[str, Any]] = []

    for zone in ranked_zones:
        if zone.get("status") != "computed":
            continue

        norm_hh = float(zone.get("norm_heat_hazard", 0.0))
        norm_pe = float(zone.get("norm_population_exposure", 0.0))
        norm_vd = float(zone.get("norm_vegetation_deficit", 0.0))
        norm_bu = float(zone.get("norm_built_up_burden", 0.0))
        ndvi_raw = float(zone.get("ndvi_mean", 0.0))

        indicators = {
            "lst_c": zone.get("lst_c"),
            "population_exposure_metric": zone.get("population_exposure_metric"),
            "ndvi_mean": zone.get("ndvi_mean"),
            "built_up_ratio": zone.get("built_up_ratio"),
            "hii_score": zone.get("hii_score"),
            "norm_heat_hazard": round(norm_hh, 4),
            "norm_population_exposure": round(norm_pe, 4),
            "norm_vegetation_deficit": round(norm_vd, 4),
            "norm_built_up_burden": round(norm_bu, 4),
        }

        emitted_types: set[str] = set()

        if norm_vd >= high_threshold:
            emitted_types.add("urban_tree_plantation")
            recommendations.append(
                _make_recommendation(
                    zone,
                    "urban_tree_plantation",
                    "Elevated normalized vegetation deficit indicates low canopy/vegetated cover.",
                    indicators,
                )
            )
            if norm_vd >= critical_threshold:
                emitted_types.add("green_corridor_development")
                recommendations.append(
                    _make_recommendation(
                        zone,
                        "green_corridor_development",
                        "Critical vegetation deficit suggests evaluating linear street/corridor greening links.",
                        indicators,
                    )
                )

        if norm_bu >= high_threshold:
            emitted_types.add("cool_roof_programmes")
            recommendations.append(
                _make_recommendation(
                    zone,
                    "cool_roof_programmes",
                    "High normalized built-up footprint ratio indicates dense roof surfaces.",
                    indicators,
                )
            )
            emitted_types.add("permeable_surface_improvement")
            recommendations.append(
                _make_recommendation(
                    zone,
                    "permeable_surface_improvement",
                    "High built-up density warrants assessing impervious surface replacement.",
                    indicators,
                )
            )

        if norm_pe >= high_threshold:
            emitted_types.add("urban_shade_infrastructure")
            recommendations.append(
                _make_recommendation(
                    zone,
                    "urban_shade_infrastructure",
                    "Elevated population exposure indicates many residents within this zone.",
                    indicators,
                )
            )
            if "park_and_green_space_improvement" not in emitted_types:
                emitted_types.add("park_and_green_space_improvement")
                recommendations.append(
                    _make_recommendation(
                        zone,
                        "park_and_green_space_improvement",
                        "High population exposure combined with heat stress justifies evaluating accessible green spaces.",
                        indicators,
                    )
                )

        if norm_hh >= high_threshold and ndvi_raw >= 0.20:
            emitted_types.add("vegetation_restoration_and_protection")
            recommendations.append(
                _make_recommendation(
                    zone,
                    "vegetation_restoration_and_protection",
                    "High surface heat hazard alongside existing moderate vegetation (>=0.20 NDVI) supports protecting remaining green cover.",
                    indicators,
                )
            )

        # Fallback for High/Very High CPS zones driven by balanced multi-factor scores.
        if not emitted_types and zone.get("priority_category") in {
            "Very High Priority",
            "High Priority",
        }:
            recommendations.append(
                _make_recommendation(
                    zone,
                    "park_and_green_space_improvement",
                    "Combined multi-factor heat, population, and inequality burden warrants integrated cooling evaluation.",
                    indicators,
                )
            )

    return {
        "status": "completed",
        "generated_at_utc": timestamp_utc,
        "methodology_note": (
            "Recommendations are preliminary analytical planning aids linked to relative "
            "environmental indicators, not approved engineering designs or government commitments."
        ),
        "recommendation_count": len(recommendations),
        "recommendations": recommendations,
    }
