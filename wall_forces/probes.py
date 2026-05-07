"""Force probes with opening masks (force 0 inside openings)."""

from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

from wall_forces.geometry import (
    value_at_arc_length,
    value_at_xy_z,
    xy_to_s_on_polyline,
)
from wall_forces.openings import probe_inside_openings_sz


def value_at_xy_z_opening_zero(
    poly: List[Tuple[float, float]],
    cum: List[float],
    xy_to_zv: Dict[Tuple[float, float], List[Tuple[float, float]]],
    x: float,
    y: float,
    z_target: float,
    sz_polys: Sequence[Sequence[Tuple[float, float]]],
) -> float:
    """Interpolated force at ``(x, y, z_target)``; **0** if ``(s, z_target)`` lies inside an opening."""
    if not sz_polys:
        return value_at_xy_z(xy_to_zv, x, y, z_target)
    s_i = xy_to_s_on_polyline(poly, cum, x, y)
    if probe_inside_openings_sz(s_i, z_target, sz_polys):
        return 0.0
    return value_at_xy_z(xy_to_zv, x, y, z_target)


def value_at_arc_length_opening_zero(
    poly: List[Tuple[float, float]],
    cum: List[float],
    xy_to_zv: Dict[Tuple[float, float], List[Tuple[float, float]]],
    s: float,
    z_target: float,
    sz_polys: Sequence[Sequence[Tuple[float, float]]],
) -> float:
    """Interpolated force at arc length ``s`` and ``z_target``; **0** if that probe lies inside an opening."""
    if not sz_polys:
        return value_at_arc_length(poly, cum, xy_to_zv, s, z_target)
    if probe_inside_openings_sz(s, z_target, sz_polys):
        return 0.0
    return value_at_arc_length(poly, cum, xy_to_zv, s, z_target)
