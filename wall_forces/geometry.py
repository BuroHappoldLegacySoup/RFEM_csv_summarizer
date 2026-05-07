"""Wall polyline, arc length, and bilinear force interpolation in (x,y,z)."""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from wall_forces.config import XY_ROUND, Z_TOL
from wall_forces.models import WallRow


def cumdist(poly: List[Tuple[float, float]]) -> Tuple[List[float], float]:
    if len(poly) < 2:
        return [0.0], 0.0
    cum = [0.0]
    total = 0.0
    for i in range(len(poly) - 1):
        x0, y0 = poly[i]
        x1, y1 = poly[i + 1]
        total += math.hypot(x1 - x0, y1 - y0)
        cum.append(total)
    return cum, total


def polyline_point(poly: List[Tuple[float, float]], cum: List[float], s: float) -> Tuple[float, float]:
    """Point at arc length s along polyline (clamped)."""
    if not poly:
        raise ValueError("empty polyline")
    if s <= 0:
        return poly[0]
    w = cum[-1]
    if s >= w:
        return poly[-1]
    for i in range(len(cum) - 1):
        if cum[i] <= s <= cum[i + 1] + 1e-12:
            seg = cum[i + 1] - cum[i]
            if seg < 1e-15:
                return poly[i]
            t = (s - cum[i]) / seg
            x0, y0 = poly[i]
            x1, y1 = poly[i + 1]
            return (x0 + t * (x1 - x0), y0 + t * (y1 - y0))
    return poly[-1]


def xy_to_s_on_polyline(
    poly: List[Tuple[float, float]], cum: List[float], x: float, y: float
) -> float:
    """Arc length s along the wall polyline for the projection of (x, y) onto the nearest point on the chain."""
    if not poly:
        return 0.0
    if len(poly) == 1:
        return 0.0
    best_d = float("inf")
    best_s = 0.0
    for i in range(len(poly) - 1):
        x0, y0 = poly[i]
        x1, y1 = poly[i + 1]
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        if L2 < 1e-18:
            continue
        t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / L2))
        px = x0 + t * dx
        py = y0 + t * dy
        d = (x - px) ** 2 + (y - py) ** 2
        if d < best_d:
            best_d = d
            seg_len = math.sqrt(L2)
            best_s = cum[i] + t * seg_len
    for i, (px, py) in enumerate(poly):
        d = (x - px) ** 2 + (y - py) ** 2
        if d < best_d:
            best_d = d
            best_s = cum[i]
    return best_s


def interp_1d(zs: Sequence[float], vs: Sequence[float], zq: float) -> float:
    """Linear interpolation; flat extrapolation beyond range."""
    pts = sorted(zip(zs, vs), key=lambda p: p[0])
    if not pts:
        return float("nan")
    if len(pts) == 1:
        return pts[0][1]
    z0, v0 = pts[0]
    z1, v1 = pts[-1]
    if zq <= z0:
        return v0
    if zq >= z1:
        return v1
    for i in range(len(pts) - 1):
        za, va = pts[i]
        zb, vb = pts[i + 1]
        if za <= zq <= zb:
            if abs(zb - za) < 1e-15:
                return va
            t = (zq - za) / (zb - za)
            return va + t * (vb - va)
    return pts[-1][1]


def build_lateral_profile(
    wall_rows: Sequence[WallRow],
) -> Tuple[List[Tuple[float, float]], List[float], float]:
    """
    Order lateral stations using the lowest-Z slice: sort by punkt Nr. at z_min.
    """
    z_min = min(r.z for r in wall_rows)
    bottom = [r for r in wall_rows if abs(r.z - z_min) < Z_TOL]
    if not bottom:
        bottom = list(wall_rows)
        bottom.sort(key=lambda r: (r.z, r.punkt))
        z_min = bottom[0].z
        bottom = [r for r in wall_rows if abs(r.z - z_min) < Z_TOL]
    bottom.sort(key=lambda r: r.punkt)
    seen = set()
    poly: List[Tuple[float, float]] = []
    for r in bottom:
        key = (round(r.x, XY_ROUND), round(r.y, XY_ROUND))
        if key in seen:
            continue
        seen.add(key)
        poly.append((r.x, r.y))
    if len(poly) < 2:
        by_p = {}
        for r in wall_rows:
            by_p[r.punkt] = (r.x, r.y)
        poly = [by_p[k] for k in sorted(by_p.keys())]
    cd, width = cumdist(poly)
    return poly, cd, width


def station_values_by_xy(
    wall_rows: Sequence[WallRow],
) -> Dict[Tuple[float, float], List[Tuple[float, float]]]:
    """Map (x,y) -> list of (z, value) for the selected force column."""
    out: Dict[Tuple[float, float], List[Tuple[float, float]]] = {}
    for r in wall_rows:
        key = (round(r.x, XY_ROUND), round(r.y, XY_ROUND))
        out.setdefault(key, []).append((r.z, r.value))
    for key in out:
        out[key].sort(key=lambda p: p[0])
    return out


def value_at_xy_z(
    xy_to_zv: Dict[Tuple[float, float], List[Tuple[float, float]]],
    x: float,
    y: float,
    z_target: float,
) -> float:
    key = (round(x, XY_ROUND), round(y, XY_ROUND))
    if key in xy_to_zv:
        zs = [p[0] for p in xy_to_zv[key]]
        vs = [p[1] for p in xy_to_zv[key]]
        return interp_1d(zs, vs, z_target)
    if not xy_to_zv:
        return float("nan")
    best = None
    best_d = float("inf")
    for (xk, yk), series in xy_to_zv.items():
        d = (xk - x) ** 2 + (yk - y) ** 2
        if d < best_d:
            best_d = d
            best = series
    assert best is not None
    zs = [p[0] for p in best]
    vs = [p[1] for p in best]
    return interp_1d(zs, vs, z_target)


def value_at_arc_length(
    poly: List[Tuple[float, float]],
    cum: List[float],
    xy_to_zv: Dict[Tuple[float, float], List[Tuple[float, float]]],
    s: float,
    z_target: float,
) -> float:
    """Bilinear path: interpolate in Z at each endpoint of the segment containing s, then along the segment."""
    x, y = polyline_point(poly, cum, s)
    w = cum[-1]
    if w < 1e-15:
        return value_at_xy_z(xy_to_zv, x, y, z_target)
    if s <= 0:
        x0, y0 = poly[0]
        return value_at_xy_z(xy_to_zv, x0, y0, z_target)
    if s >= w:
        x0, y0 = poly[-1]
        return value_at_xy_z(xy_to_zv, x0, y0, z_target)
    for i in range(len(cum) - 1):
        if cum[i] <= s <= cum[i + 1] + 1e-12:
            seg = cum[i + 1] - cum[i]
            t = 0.0 if seg < 1e-15 else (s - cum[i]) / seg
            xa, ya = poly[i]
            xb, yb = poly[i + 1]
            va = value_at_xy_z(xy_to_zv, xa, ya, z_target)
            vb = value_at_xy_z(xy_to_zv, xb, yb, z_target)
            return (1.0 - t) * va + t * vb
    x0, y0 = poly[-1]
    return value_at_xy_z(xy_to_zv, x0, y0, z_target)
