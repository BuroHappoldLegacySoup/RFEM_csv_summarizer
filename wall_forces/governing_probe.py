"""Locate (s, Z) for the governing summary probe (mesh plot marker)."""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from wall_forces.probes import (
    value_at_arc_length_opening_zero,
    value_at_xy_z_opening_zero,
)
from wall_forces.geometry import xy_to_s_on_polyline
from wall_forces.summary_compute import (
    _narrow_wall_probe_positions,
    _wide_wall_probe_positions,
    standard_probes_all_inside_openings,
    xx_line_extreme_outside_openings,
)


def governing_probe_s_z(
    poly: List[Tuple[float, float]],
    cum: List[float],
    width: float,
    xy_to_zv: Dict[Tuple[float, float], List[Tuple[float, float]]],
    z_target: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    sz_polys: Sequence[Sequence[Tuple[float, float]]],
    final_value: float,
    vt: str,
) -> Optional[Tuple[float, float]]:
    """
    Arc length ``s`` and physical ``z`` for the summary's governing probe — same sampling as ``analyze_walls``.
    Used only for mesh-plot markup (always ``z == z_target`` when returned).
    """
    reducer = max if vt == "max" else min
    tol = max(1e-6 * max(abs(final_value), 1.0), 1e-9)

    if width < min_width_for_ends_m - 1e-9:
        narrow_positions = _narrow_wall_probe_positions(poly, cum, width)
        if standard_probes_all_inside_openings(narrow_positions, z_target, sz_polys):
            fb = xx_line_extreme_outside_openings(
                poly, cum, width, xy_to_zv, z_target, sz_polys, reducer
            )
            if fb is not None:
                s_fb, _v_fb = fb
                return (s_fb, z_target)

        samples_s: List[float] = []
        samples_v: List[float] = []
        for xi, yi in poly:
            s_i = xy_to_s_on_polyline(poly, cum, xi, yi)
            samples_s.append(s_i)
            samples_v.append(
                value_at_xy_z_opening_zero(
                    poly, cum, xy_to_zv, xi, yi, z_target, sz_polys
                )
            )
        n_seg = 25
        for k in range(n_seg + 1):
            s_m = width * (k / n_seg) if width > 1e-12 else 0.0
            samples_s.append(s_m)
            samples_v.append(
                value_at_arc_length_opening_zero(
                    poly, cum, xy_to_zv, s_m, z_target, sz_polys
                )
            )
        pairs = [
            (s, v)
            for s, v in zip(samples_s, samples_v)
            if not math.isnan(v)
        ]
        if not pairs:
            return None
        tied_s = [s for s, v in pairs if abs(v - final_value) <= tol]
        if tied_s:
            return (min(tied_s), z_target)
        best_s: Optional[float] = None
        best_d = float("inf")
        for s, v in pairs:
            d = abs(v - final_value)
            if d < best_d:
                best_d = d
                best_s = s
        return (best_s, z_target) if best_s is not None else None

    wide_positions = _wide_wall_probe_positions(cum, width, end_offset_m)
    if standard_probes_all_inside_openings(wide_positions, z_target, sz_polys):
        fb = xx_line_extreme_outside_openings(
            poly, cum, width, xy_to_zv, z_target, sz_polys, reducer
        )
        if fb is not None:
            s_fb, _v_fb = fb
            return (s_fb, z_target)

    s_a = end_offset_m
    s_b = width - end_offset_m

    v_end_a = value_at_arc_length_opening_zero(
        poly, cum, xy_to_zv, s_a, z_target, sz_polys
    )
    v_end_b = value_at_arc_length_opening_zero(
        poly, cum, xy_to_zv, s_b, z_target, sz_polys
    )

    interior_pairs: List[Tuple[float, float]] = []
    for i, s_i in enumerate(cum):
        if s_a + 1e-9 < s_i < s_b - 1e-9:
            xi, yi = poly[i]
            interior_pairs.append(
                (
                    s_i,
                    value_at_xy_z_opening_zero(
                        poly, cum, xy_to_zv, xi, yi, z_target, sz_polys
                    ),
                )
            )
    n_mid = 25
    for k in range(1, n_mid):
        s_m = s_a + (s_b - s_a) * (k / n_mid)
        if s_m <= s_a or s_m >= s_b:
            continue
        interior_pairs.append(
            (
                s_m,
                value_at_arc_length_opening_zero(
                    poly, cum, xy_to_zv, s_m, z_target, sz_polys
                ),
            )
        )

    int_clean = [(s, v) for s, v in interior_pairs if not math.isnan(v)]
    band_ext: Optional[float] = None
    if int_clean:
        band_ext = reducer(v for _, v in int_clean)

    entries: List[Tuple[str, float, float]] = [
        ("start", s_a, v_end_a),
        ("end", s_b, v_end_b),
    ]
    if band_ext is not None and not math.isnan(band_ext) and int_clean:
        tied_band = [
            s
            for s, v in int_clean
            if abs(v - band_ext) <= tol
        ]
        s_band = min(tied_band) if tied_band else float("nan")
        if not math.isnan(s_band):
            entries.append(("middle", s_band, band_ext))

    for _lab, s, v in entries:
        if not math.isnan(v) and abs(v - final_value) <= tol:
            return (s, z_target)

    best_s: Optional[float] = None
    best_d = float("inf")
    for _lab, s, v in entries:
        if math.isnan(v):
            continue
        d = abs(v - final_value)
        if d < best_d:
            best_d = d
            best_s = s
    if best_s is not None:
        return (best_s, z_target)
    return None
