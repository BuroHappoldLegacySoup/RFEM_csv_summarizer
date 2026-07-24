"""Compute ``WallSummary`` for one surface from CSV rows (shared by analysis and plotting)."""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from wall_forces.classification import classify_building_level
from wall_forces.geometry import (
    build_lateral_profile,
    station_values_by_xy,
    value_at_arc_length,
    value_at_xy_z,
)
from wall_forces.models import OpeningQuad3D, WallRow, WallSummary
from wall_forces.openings import OpeningPoly3D
from wall_forces.openings import probe_inside_openings_sz, sz_polys_from_opening_polys, sz_polys_from_opening_quads
from wall_forces.probes import (
    value_at_arc_length_opening_zero,
    value_at_xy_z_opening_zero,
)
from wall_forces.value_source import (
    narrow_wall_value_source,
    opening_fallback_value_source,
    wide_wall_value_source,
)

XX_LINE_FALLBACK_SAMPLES = 200

XX_LINE_FALLBACK_NOTE = "forces inside openings taken as 0"


def _wide_wall_probe_positions(
    cum: List[float], width: float, end_offset_m: float
) -> List[float]:
    """Arc-length positions used by the wide-wall summary rule (end offsets + interior samples)."""
    s_a = end_offset_m
    s_b = width - end_offset_m
    positions: List[float] = [s_a, s_b]
    for s_i in cum:
        if s_a + 1e-9 < s_i < s_b - 1e-9:
            positions.append(s_i)
    n_mid = 25
    for k in range(1, n_mid):
        s_m = s_a + (s_b - s_a) * (k / n_mid)
        if s_a < s_m < s_b:
            positions.append(s_m)
    return positions


def _narrow_wall_probe_positions(
    poly: List[Tuple[float, float]],
    cum: List[float],
    width: float,
) -> List[float]:
    """Arc-length positions used by the narrow-wall summary rule (vertices + dense polyline samples)."""
    positions: List[float] = [cum[i] for i in range(len(poly))]
    n_seg = 25
    for k in range(n_seg + 1):
        s_m = width * (k / n_seg) if width > 1e-12 else 0.0
        positions.append(s_m)
    return positions


def standard_probes_all_inside_openings(
    probe_positions: Sequence[float],
    z_target: float,
    sz_polys: Sequence[Sequence[Tuple[float, float]]],
) -> bool:
    """True iff openings exist and every standard probe position lies inside one at ``z_target``."""
    if not sz_polys or not probe_positions:
        return False
    for s in probe_positions:
        if not probe_inside_openings_sz(s, z_target, sz_polys):
            return False
    return True


def xx_line_extreme_outside_openings(
    poly: List[Tuple[float, float]],
    cum: List[float],
    width: float,
    xy_to_zv: Dict[Tuple[float, float], List[Tuple[float, float]]],
    z_target: float,
    sz_polys: Sequence[Sequence[Tuple[float, float]]],
    reducer: Callable[[Sequence[float]], float],
) -> Optional[Tuple[float, float]]:
    """Most extreme ``(s, value)`` on the XX% line ``z = z_target`` at locations outside every opening.

    Densely samples the wall polyline (plus its vertices). Returns ``None`` if no probe lies outside
    every opening (e.g. an opening that fully covers the XX% line) or no finite value is found.
    """
    samples: List[Tuple[float, float]] = []
    if width > 1e-12:
        for k in range(XX_LINE_FALLBACK_SAMPLES + 1):
            s = width * (k / XX_LINE_FALLBACK_SAMPLES)
            if probe_inside_openings_sz(s, z_target, sz_polys):
                continue
            v = value_at_arc_length(poly, cum, xy_to_zv, s, z_target)
            if not math.isnan(v):
                samples.append((s, v))
    for i, (xi, yi) in enumerate(poly):
        s_i = cum[i] if i < len(cum) else 0.0
        if probe_inside_openings_sz(s_i, z_target, sz_polys):
            continue
        v = value_at_xy_z(xy_to_zv, xi, yi, z_target)
        if not math.isnan(v):
            samples.append((s_i, v))
    if not samples:
        return None
    ext_v = reducer(v for _, v in samples)
    tol = max(1e-6 * max(abs(ext_v), 1.0), 1e-9)
    tied = [s for s, v in samples if abs(v - ext_v) <= tol]
    s_best = min(tied) if tied else samples[0][0]
    return (s_best, ext_v)


def build_wall_summary_for_surface(
    flaeche: int,
    wrows: List[WallRow],
    vt: str,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    opening_quads: List[OpeningQuad3D],
    opening_polys: Optional[List[OpeningPoly3D]] = None,
    *,
    z_target_override: Optional[float] = None,
    allow_unclassified: bool = False,
    plan_location: Optional[str] = None,
    building_levels: Optional[Sequence[Tuple[str, float]]] = None,
) -> Optional[WallSummary]:
    """
    Same sampling rules as the main analysis loop for one force case (min/max rows) and height slice.
    Returns ``None`` if the wall centroid has no building zone (unless ``allow_unclassified``),
    or no finite probe values exist.

    If ``z_target_override`` is set, that global Z is used for probing instead of
    ``z_max - height_fraction * (z_max - z_min)``.
    If ``allow_unclassified`` is True, plan location may remain ``Unclassified`` instead of aborting.
    If ``building_levels`` is set, level names come from that table instead of the CLI defaults.
    """
    if not wrows:
        return None

    poly, cum, width = build_lateral_profile(wrows)
    if plan_location is not None:
        location = plan_location
    else:
        location = "Unclassified"
    if location == "Unclassified" and not allow_unclassified:
        return None

    z_min = min(r.z for r in wrows)
    z_max = max(r.z for r in wrows)
    height = z_max - z_min
    if z_target_override is not None:
        z_target = z_target_override
    else:
        z_target = z_max - height_fraction * height
    level = classify_building_level(z_target, building_levels)

    xy_to_zv = station_values_by_xy(wrows)
    if opening_polys:
        sz_polys = sz_polys_from_opening_polys(poly, cum, opening_polys)
    else:
        sz_polys = sz_polys_from_opening_quads(poly, cum, opening_quads)

    reducer = max if vt == "max" else min

    if width < min_width_for_ends_m:
        narrow_positions = _narrow_wall_probe_positions(poly, cum, width)
        if standard_probes_all_inside_openings(narrow_positions, z_target, sz_polys):
            fb = xx_line_extreme_outside_openings(
                poly, cum, width, xy_to_zv, z_target, sz_polys, reducer
            )
            if fb is not None:
                _s_fb, fb_v = fb
                return WallSummary(
                    flaeche,
                    location,
                    level,
                    fb_v,
                    z_target,
                    width,
                    height,
                    z_min,
                    z_max,
                    opening_fallback_value_source(vt, narrow=True),
                )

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
            src += f"; {XX_LINE_FALLBACK_NOTE}"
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

    wide_positions = _wide_wall_probe_positions(cum, width, end_offset_m)
    if standard_probes_all_inside_openings(wide_positions, z_target, sz_polys):
        fb = xx_line_extreme_outside_openings(
            poly, cum, width, xy_to_zv, z_target, sz_polys, reducer
        )
        if fb is not None:
            _s_fb, fb_v = fb
            return WallSummary(
                flaeche,
                location,
                level,
                fb_v,
                z_target,
                width,
                height,
                z_min,
                z_max,
                opening_fallback_value_source(vt, narrow=False),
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
        src += f"; {XX_LINE_FALLBACK_NOTE}"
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
