"""Compute ``WallSummary`` for one surface from CSV rows (shared by analysis and plotting)."""

from __future__ import annotations

import math
from typing import List, Optional

from wall_forces.classification import (
    classify_building_level,
    classify_plan_location,
    wall_centroid_xy,
)
from wall_forces.geometry import build_lateral_profile, station_values_by_xy
from wall_forces.models import OpeningQuad3D, WallRow, WallSummary
from wall_forces.openings import sz_polys_from_opening_quads
from wall_forces.probes import (
    value_at_arc_length_opening_zero,
    value_at_xy_z_opening_zero,
)
from wall_forces.value_source import narrow_wall_value_source, wide_wall_value_source


def build_wall_summary_for_surface(
    flaeche: int,
    wrows: List[WallRow],
    vt: str,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    opening_quads: List[OpeningQuad3D],
    *,
    z_target_override: Optional[float] = None,
) -> Optional[WallSummary]:
    """
    Same sampling rules as the main analysis loop for one force case (min/max rows) and height slice.
    Returns ``None`` if the wall is unclassified or no finite probe values exist.

    If ``z_target_override`` is set, that global Z is used for probing instead of
    ``z_max - height_fraction * (z_max - z_min)``.
    """
    if not wrows:
        return None

    poly, cum, width = build_lateral_profile(wrows)
    cx, cy = wall_centroid_xy(poly)
    location = classify_plan_location(cx, cy)
    if location == "Unclassified":
        return None

    z_min = min(r.z for r in wrows)
    z_max = max(r.z for r in wrows)
    height = z_max - z_min
    if z_target_override is not None:
        z_target = z_target_override
    else:
        z_target = z_max - height_fraction * height
    level = classify_building_level(z_target)

    xy_to_zv = station_values_by_xy(wrows)
    sz_polys = sz_polys_from_opening_quads(poly, cum, opening_quads)

    reducer = max if vt == "max" else min

    if width < min_width_for_ends_m:
        along_wall: List[float] = []
        for xi, yi in poly:
            along_wall.append(
                value_at_xy_z_opening_zero(
                    poly, cum, xy_to_zv, xi, yi, z_target, sz_polys
                )
            )
        n_seg = 25
        for k in range(n_seg + 1):
            s_m = width * (k / n_seg) if width > 1e-12 else 0.0
            along_wall.append(
                value_at_arc_length_opening_zero(
                    poly, cum, xy_to_zv, s_m, z_target, sz_polys
                )
            )
        along_wall = [v for v in along_wall if not math.isnan(v)]
        if not along_wall:
            return None
        wall_ext = reducer(along_wall)
        src = narrow_wall_value_source(width, min_width_for_ends_m, vt)
        if sz_polys:
            src += "; forces inside openings taken as 0"
        return WallSummary(
            flaeche,
            location,
            level,
            wall_ext,
            z_target,
            width,
            height,
            z_min,
            z_max,
            src,
        )

    s_a = end_offset_m
    s_b = width - end_offset_m

    v_end_a = value_at_arc_length_opening_zero(
        poly, cum, xy_to_zv, s_a, z_target, sz_polys
    )
    v_end_b = value_at_arc_length_opening_zero(
        poly, cum, xy_to_zv, s_b, z_target, sz_polys
    )

    interior_samples: List[float] = []
    for i, s_i in enumerate(cum):
        if s_a + 1e-9 < s_i < s_b - 1e-9:
            xi, yi = poly[i]
            interior_samples.append(
                value_at_xy_z_opening_zero(
                    poly, cum, xy_to_zv, xi, yi, z_target, sz_polys
                )
            )
    n_mid = 25
    for k in range(1, n_mid):
        s_m = s_a + (s_b - s_a) * (k / n_mid)
        if s_m <= s_a or s_m >= s_b:
            continue
        interior_samples.append(
            value_at_arc_length_opening_zero(
                poly, cum, xy_to_zv, s_m, z_target, sz_polys
            )
        )

    band_ext: Optional[float] = None
    int_clean = [v for v in interior_samples if not math.isnan(v)]
    if int_clean:
        band_ext = reducer(int_clean)

    candidate_vals = [v_end_a, v_end_b]
    if band_ext is not None and not math.isnan(band_ext):
        candidate_vals.append(band_ext)
    candidate_vals = [v for v in candidate_vals if not math.isnan(v)]
    if not candidate_vals:
        return None
    final_wall = reducer(candidate_vals)
    src = wide_wall_value_source(
        final_wall,
        end_offset_m,
        width,
        v_end_a,
        v_end_b,
        band_ext,
    )
    if sz_polys:
        src += "; forces inside openings taken as 0"
    return WallSummary(
        flaeche,
        location,
        level,
        final_wall,
        z_target,
        width,
        height,
        z_min,
        z_max,
        src,
    )
