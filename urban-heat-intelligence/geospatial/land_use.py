"""Land-use classification, OSM geometry reconstruction, and metric spatial indicators."""

from __future__ import annotations

import importlib
import math
from typing import Any

from geospatial.crs import reproject_geodataframe, validate_crs_string
from geospatial.gates import GeospatialDependencyError
from ingestion.validators import classify_osm_tags

_POLYGON_INTENDED_CLASSES: frozenset[str] = frozenset(
    {
        "building",
        "green_space",
        "landuse_residential",
        "landuse_commercial",
        "landuse_industrial",
        "landuse_retail",
    }
)


def _require_geopandas() -> tuple[Any, Any, Any]:
    try:
        gpd = importlib.import_module("geopandas")
        shapely_geom = importlib.import_module("shapely.geometry")
        shapely_ops = importlib.import_module("shapely.ops")
        return gpd, shapely_geom, shapely_ops
    except ImportError as exc:
        raise GeospatialDependencyError(
            "geopandas and shapely are required for land-use vector analysis."
        ) from exc


def classify_osm_element(tags: dict[str, Any]) -> str:
    """Classify an OSM element tag dictionary into canonical urban land-cover categories."""
    return classify_osm_tags(tags)


def _is_valid_lon_lat(lon: Any, lat: Any) -> bool:
    if isinstance(lon, bool) or isinstance(lat, bool):
        return False
    try:
        lon_f = float(lon)
        lat_f = float(lat)
    except (TypeError, ValueError):
        return False
    return (
        math.isfinite(lon_f)
        and math.isfinite(lat_f)
        and -180.0 <= lon_f <= 180.0
        and -90.0 <= lat_f <= 90.0
    )


def _extract_coords(raw_geom: Any) -> tuple[list[tuple[float, float]] | None, str | None]:
    if not isinstance(raw_geom, list) or len(raw_geom) < 2:
        return None, "missing_or_insufficient_coordinates"
    coords: list[tuple[float, float]] = []
    for pt in raw_geom:
        if not isinstance(pt, dict) or "lon" not in pt or "lat" not in pt:
            return None, "malformed_coordinate_entry"
        if not _is_valid_lon_lat(pt["lon"], pt["lat"]):
            return None, "non_finite_or_out_of_range_coordinates"
        coords.append((float(pt["lon"]), float(pt["lat"])))
    return coords, None


def _reconstruct_rings(
    member_geoms: list[list[tuple[float, float]]],
    shapely_geom: Any,
    shapely_ops: Any,
) -> tuple[list[Any], bool]:
    """Reconstruct closed polygon rings from closed members and/or open segment chains.

    Returns (list_of_valid_polygons, had_unclosed_residual_segments).
    """
    closed_polys: list[Any] = []
    open_lines: list[Any] = []

    for coords in member_geoms:
        if len(coords) >= 4 and coords[0] == coords[-1]:
            poly = shapely_geom.Polygon(coords)
            if not poly.is_empty and poly.is_valid and poly.area > 0.0:
                closed_polys.append(poly)
            else:
                return [], True
        elif len(coords) >= 2 and len(set(coords)) >= 2:
            open_lines.append(shapely_geom.LineString(coords))
        else:
            return [], True

    if not open_lines:
        return closed_polys, False

    merged = shapely_ops.linemerge(open_lines)
    merged_parts = (
        list(merged.geoms)
        if hasattr(merged, "geoms")
        else [merged]
    )
    for part in merged_parts:
        part_coords = list(part.coords)
        if len(part_coords) < 4 or part_coords[0] != part_coords[-1]:
            return closed_polys, True

    stitched = [
        p
        for p in shapely_ops.polygonize(shapely_ops.unary_union(open_lines))
        if not p.is_empty and p.is_valid and p.area > 0.0
    ]
    if not stitched:
        return closed_polys, True

    closed_polys.extend(stitched)
    return closed_polys, False


def _reconstruct_multipolygon_relation(
    elem: dict[str, Any],
    shapely_geom: Any,
    shapely_ops: Any,
) -> tuple[Any | None, str | None]:
    """Reconstruct a Polygon or MultiPolygon from an Overpass `out geom` relation."""
    members = elem.get("members")
    if not isinstance(members, list) or len(members) == 0:
        if isinstance(elem.get("center"), dict):
            return None, "center_only_relation_without_members"
        return None, "relation_missing_members"

    outer_seqs: list[list[tuple[float, float]]] = []
    inner_seqs: list[list[tuple[float, float]]] = []

    for member in members:
        if not isinstance(member, dict):
            continue
        role = str(member.get("role", "")).strip().lower()
        if role not in {"outer", "inner"}:
            continue
        coords, err = _extract_coords(member.get("geometry"))
        if err or coords is None:
            return None, f"relation_{role}_member_{err or 'missing_geometry'}"
        if role == "outer":
            outer_seqs.append(coords)
        else:
            inner_seqs.append(coords)

    if not outer_seqs:
        return None, "relation_missing_outer_members"

    outer_polys, outer_unclosed = _reconstruct_rings(outer_seqs, shapely_geom, shapely_ops)
    if outer_unclosed or not outer_polys:
        return None, "relation_unreconstructable_outer_ring"

    inner_polys: list[Any] = []
    if inner_seqs:
        inner_polys, inner_unclosed = _reconstruct_rings(inner_seqs, shapely_geom, shapely_ops)
        if inner_unclosed:
            return None, "relation_unreconstructable_inner_ring"

    final_components: list[Any] = []
    for outer in outer_polys:
        holes = [
            list(hole.exterior.coords)
            for hole in inner_polys
            if outer.contains(hole.representative_point())
        ]
        comp = shapely_geom.Polygon(list(outer.exterior.coords), holes=holes)
        if comp.is_empty or not comp.is_valid or comp.area <= 0.0:
            return None, "invalid_multipolygon_component"
        final_components.append(comp)

    if len(final_components) == 1:
        return final_components[0], None

    multi = shapely_geom.MultiPolygon(final_components)
    if multi.is_empty or not multi.is_valid or multi.area <= 0.0:
        return None, "invalid_multipolygon_geometry"
    return multi, None


def _feature_kind_for(category: str, geom_type: str, osm_type: str) -> str:
    if osm_type == "node" or geom_type == "Point":
        return "point_only"
    if geom_type in {"Polygon", "MultiPolygon"}:
        if category == "building":
            return "building_polygon"
        if category == "green_space":
            return "green_space_polygon"
        if category == "water":
            return "water_polygon"
        if category.startswith("landuse_"):
            return "landuse_polygon"
        return "other_polygon"
    if geom_type in {"LineString", "MultiLineString"}:
        if category == "road":
            return "road_line"
        if category == "water":
            return "waterway_line"
        return "other_line"
    return "other"


def convert_osm_overpass_with_report(
    overpass_json: dict[str, Any],
) -> tuple[Any, dict[str, Any]]:
    """Convert raw Overpass JSON elements into EPSG:4326 GeoDataFrame plus conversion report.

    Rules enforced:
    - Reconstructs closed way polygons, open road/waterway lines, and multipolygon
      relations (including inner holes and multiple outer components).
    - Never interprets center points (`center`) or point-only nodes as area polygons.
    - Deduplicates `(type, id)` pairs and skips unusable/incomplete geometries with
      explicit reason tracking.
    """
    gpd, shapely_geom, shapely_ops = _require_geopandas()
    elements = overpass_json.get("elements", []) if isinstance(overpass_json, dict) else []

    rows: list[dict[str, Any]] = []
    skipped_elements: list[dict[str, Any]] = []
    skipped_reasons: dict[str, int] = {}
    seen_keys: set[tuple[str, Any]] = set()

    def _skip(elem: Any, reason: str) -> None:
        skipped_reasons[reason] = skipped_reasons.get(reason, 0) + 1
        skipped_elements.append(
            {
                "osm_type": elem.get("type") if isinstance(elem, dict) else None,
                "osm_id": elem.get("id") if isinstance(elem, dict) else None,
                "reason": reason,
            }
        )

    for elem in elements:
        if not isinstance(elem, dict):
            _skip(elem, "malformed_element_object")
            continue

        elem_type = elem.get("type")
        elem_id = elem.get("id")
        if elem_type not in {"node", "way", "relation"} or elem_id is None or isinstance(elem_id, bool):
            _skip(elem, "invalid_element_type_or_id")
            continue

        dedup_key = (str(elem_type), elem_id)
        if dedup_key in seen_keys:
            _skip(elem, "duplicate_element_id")
            continue
        seen_keys.add(dedup_key)

        tags = elem.get("tags", {}) if isinstance(elem.get("tags"), dict) else {}
        category = classify_osm_element(tags)
        geom = None

        if elem_type == "node":
            if _is_valid_lon_lat(elem.get("lon"), elem.get("lat")):
                geom = shapely_geom.Point(float(elem["lon"]), float(elem["lat"]))
            else:
                _skip(elem, "missing_or_invalid_node_coordinates")
                continue

        elif elem_type == "way":
            raw_geom = elem.get("geometry")
            if raw_geom is None:
                if isinstance(elem.get("center"), dict):
                    _skip(elem, "center_only_geometry_unusable")
                else:
                    _skip(elem, "missing_way_geometry")
                continue

            coords, err = _extract_coords(raw_geom)
            if err or coords is None:
                _skip(elem, err or "invalid_way_geometry")
                continue

            is_closed = len(coords) >= 4 and coords[0] == coords[-1]
            is_road_loop = category == "road" and str(tags.get("area", "")).lower() != "yes"
            expects_polygon = (
                category in _POLYGON_INTENDED_CLASSES
                or (category == "water" and str(tags.get("natural", "")).lower() == "water")
            )

            if is_closed and not is_road_loop:
                poly = shapely_geom.Polygon(coords)
                if poly.is_empty or not poly.is_valid or poly.area <= 0.0:
                    _skip(elem, "invalid_or_degenerate_polygon")
                    continue
                geom = poly
            else:
                if expects_polygon:
                    _skip(elem, "unclosed_polygon_way")
                    continue
                if len(set(coords)) < 2:
                    _skip(elem, "degenerate_line_geometry")
                    continue
                line = shapely_geom.LineString(coords)
                if line.is_empty or not line.is_valid or line.length <= 0.0:
                    _skip(elem, "invalid_line_geometry")
                    continue
                geom = line

        elif elem_type == "relation":
            geom, rel_err = _reconstruct_multipolygon_relation(
                elem=elem,
                shapely_geom=shapely_geom,
                shapely_ops=shapely_ops,
            )
            if geom is None:
                _skip(elem, rel_err or "unreconstructable_relation")
                continue

        if geom is None or geom.is_empty:
            _skip(elem, "empty_reconstructed_geometry")
            continue

        rows.append(
            {
                "osm_id": elem_id,
                "osm_type": elem_type,
                "land_cover_class": category,
                "feature_kind": _feature_kind_for(category, geom.geom_type, elem_type),
                "geometry": geom,
            }
        )

    columns = ["osm_id", "osm_type", "land_cover_class", "feature_kind", "geometry"]
    if not rows:
        gdf = gpd.GeoDataFrame(columns=columns, geometry="geometry", crs="EPSG:4326")
    else:
        gdf = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")

    report = {
        "input_element_count": len(elements),
        "converted_feature_count": len(rows),
        "skipped_count": len(skipped_elements),
        "skipped_reasons": skipped_reasons,
        "skipped_elements": skipped_elements,
    }
    gdf.attrs["conversion_report"] = report
    gdf.attrs["skipped_elements"] = skipped_elements
    return gdf, report


def osm_overpass_elements_to_geodataframe(overpass_json: dict[str, Any]) -> Any:
    """Convert raw Overpass JSON elements into an EPSG:4326 GeoDataFrame."""
    gdf, _ = convert_osm_overpass_with_report(overpass_json)
    return gdf


def _unavailable_zone_record(zone_id: Any, zone_area_m2: float, zone_id_col: str) -> dict[str, Any]:
    return {
        zone_id_col: zone_id,
        "zone_area_m2": float(zone_area_m2),
        "building_area_m2": None,
        "green_space_area_m2": None,
        "water_area_m2": None,
        "road_length_m": None,
        "building_footprint_ratio": None,
        "green_space_ratio": None,
        "water_ratio": None,
    }


def compute_zone_land_use_metrics(
    zones_gdf: Any,
    features_gdf: Any,
    metric_crs: str,
    zone_id_col: str = "zone_id",
    covered_categories: set[str] | list[str] | None = None,
) -> list[dict[str, Any]]:
    """Compute per-zone building/green/water area fractions and road length in metric CRS.

    Strict missing-coverage rules:
    - Never substitutes 0.0 when polygon or road coverage is missing/unavailable.
    - Empty OSM layers, point-only extracts, or missing category coverage produce `None`
      (which becomes NaN in tabular DataFrames) for the uncovered metrics.
    - A genuine measured `0.0` is emitted only when valid geometries of that category
      overlap the study extent (or its polygon/road spatial coverage is explicitly
      established via `covered_categories` alongside valid study-area features).
    """
    gpd, _, _ = _require_geopandas()
    target_crs = validate_crs_string(metric_crs)

    zones_m = reproject_geodataframe(zones_gdf, target_crs)
    if len(zones_m) == 0:
        return []
    zones_m["zone_area_m2"] = zones_m.geometry.area

    if features_gdf is None or len(features_gdf) == 0:
        return [
            _unavailable_zone_record(row[zone_id_col], float(row["zone_area_m2"]), zone_id_col)
            for _, row in zones_m.iterrows()
        ]

    feats_m = reproject_geodataframe(features_gdf, target_crs)
    study_union = (
        zones_m.geometry.union_all()
        if hasattr(zones_m.geometry, "union_all")
        else zones_m.geometry.unary_union
    )

    polys = feats_m[
        feats_m.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
        & feats_m.geometry.notna()
        & (~feats_m.geometry.is_empty)
        & feats_m.geometry.is_valid
    ].copy()
    if len(polys) > 0:
        polys = polys[polys.geometry.intersects(study_union)].copy()

    roads = feats_m[
        feats_m.geometry.geom_type.isin(["LineString", "MultiLineString"])
        & (feats_m["land_cover_class"] == "road")
        & feats_m.geometry.notna()
        & (~feats_m.geometry.is_empty)
    ].copy()
    if len(roads) > 0:
        roads = roads[roads.geometry.intersects(study_union)].copy()

    explicit_cats = {str(c).lower() for c in (covered_categories or ())}
    present_poly_classes = (
        set(polys["land_cover_class"].astype(str).str.lower()) if len(polys) > 0 else set()
    )

    has_any_polys = len(polys) > 0
    has_any_roads = len(roads) > 0

    building_covered = has_any_polys and (
        "building" in present_poly_classes or "building" in explicit_cats
    )
    green_covered = has_any_polys and (
        "green_space" in present_poly_classes or "green_space" in explicit_cats
    )
    water_covered = has_any_polys and (
        "water" in present_poly_classes or "water" in explicit_cats
    )
    road_covered = has_any_roads or ("road" in explicit_cats and has_any_polys)

    poly_sums: dict[tuple[Any, str], float] = {}
    if has_any_polys:
        dissolved_polys = (
            polys[["land_cover_class", "geometry"]]
            .dissolve(by="land_cover_class")
            .reset_index()
        )
        inter = gpd.overlay(
            zones_m[[zone_id_col, "geometry"]],
            dissolved_polys[["land_cover_class", "geometry"]],
            how="intersection",
            keep_geom_type=False,
        )
        if len(inter) > 0:
            inter["part_area_m2"] = inter.geometry.area
            grouped = inter.groupby([zone_id_col, "land_cover_class"])["part_area_m2"].sum()
            for (zid, lclass), area_val in grouped.items():
                poly_sums[(zid, str(lclass))] = float(area_val)

    road_sums: dict[Any, float] = {}
    if has_any_roads:
        inter_lines = gpd.overlay(
            zones_m[[zone_id_col, "geometry"]],
            roads[["land_cover_class", "geometry"]],
            how="intersection",
            keep_geom_type=False,
        )
        if len(inter_lines) > 0:
            inter_lines["part_len_m"] = inter_lines.geometry.length
            for zid, len_val in inter_lines.groupby(zone_id_col)["part_len_m"].sum().items():
                road_sums[zid] = float(len_val)

    output: list[dict[str, Any]] = []
    for _, row in zones_m.iterrows():
        zid = row[zone_id_col]
        z_area = float(row["zone_area_m2"])
        if z_area <= 0.0:
            output.append(_unavailable_zone_record(zid, z_area, zone_id_col))
            continue

        b_area = poly_sums.get((zid, "building"), 0.0) if building_covered else None
        g_area = poly_sums.get((zid, "green_space"), 0.0) if green_covered else None
        w_area = poly_sums.get((zid, "water"), 0.0) if water_covered else None
        r_len = road_sums.get(zid, 0.0) if road_covered else None

        output.append(
            {
                zone_id_col: zid,
                "zone_area_m2": z_area,
                "building_area_m2": b_area,
                "green_space_area_m2": g_area,
                "water_area_m2": w_area,
                "road_length_m": r_len,
                "building_footprint_ratio": (
                    min(1.0, b_area / z_area) if b_area is not None else None
                ),
                "green_space_ratio": (
                    min(1.0, g_area / z_area) if g_area is not None else None
                ),
                "water_ratio": (
                    min(1.0, w_area / z_area) if w_area is not None else None
                ),
            }
        )
    return output
