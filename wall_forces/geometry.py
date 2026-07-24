"""Wall polyline, arc length, and bilinear force interpolation in (x,y,z)."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from wall_forces.models import OpeningQuad3D, WallRow

XY_ROUND = 6  # key for grouping same lateral station
Z_TOL = 1e-6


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


@dataclass(frozen=True)
class PlanarFrame:
    """In-plane axis ``u`` from global ``(X, Y)``; plot vertical uses ``z_sign * Z``.

    Default ``z_sign=-1`` matches analysis exports where model Z is flipped
    (plot axis ``(u, -Z)``). Set ``z_sign=+1`` when Z is not flipped.
    """

    origin_x: float
    origin_y: float
    u_hat_x: float
    u_hat_y: float
    z_sign: float = -1.0

    def xy_to_u(self, x: float, y: float) -> float:
        dx = x - self.origin_x
        dy = y - self.origin_y
        return dx * self.u_hat_x + dy * self.u_hat_y

    def z_to_plot(self, z: float) -> float:
        """Map model Z to plot vertical coordinate."""
        return self.z_sign * z


def principal_u_direction_xy(points: Sequence[Tuple[float, float]]) -> Tuple[float, float]:
    """Unit vector along the dominant horizontal direction (2×2 PCA)."""
    if len(points) < 2:
        return (1.0, 0.0)
    mx = sum(p[0] for p in points) / len(points)
    my = sum(p[1] for p in points) / len(points)
    cxx = cyy = cxy = 0.0
    for x, y in points:
        dx, dy = x - mx, y - my
        cxx += dx * dx
        cyy += dy * dy
        cxy += dx * dy
    n = float(len(points))
    cxx /= n
    cyy /= n
    cxy /= n
    trace = cxx + cyy
    disc = math.sqrt(max(0.0, 0.25 * trace * trace - (cxx * cyy - cxy * cxy)))
    lam1 = 0.5 * trace + disc
    if abs(cxy) > 1e-12:
        ux, uy = lam1 - cyy, cxy
    elif cxx >= cyy:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = 0.0, 1.0
    length = math.hypot(ux, uy)
    if length < 1e-15:
        return (1.0, 0.0)
    return (ux / length, uy / length)


def build_planar_frame(
    points: Sequence[Tuple[float, float]],
    *,
    z_negative: bool = True,
) -> PlanarFrame:
    """Shared ``(u, Z)`` frame for coplanar surfaces from all relevant ``(X, Y)`` samples."""
    z_sign = -1.0 if z_negative else 1.0
    if not points:
        return PlanarFrame(0.0, 0.0, 1.0, 0.0, z_sign)
    origin_x = sum(p[0] for p in points) / len(points)
    origin_y = sum(p[1] for p in points) / len(points)
    u_hat_x, u_hat_y = principal_u_direction_xy(points)
    return PlanarFrame(origin_x, origin_y, u_hat_x, u_hat_y, z_sign)


def rng_for_surface_set(*seed_parts: object) -> random.Random:
    """Deterministic RNG for plane / camera sampling (reproducible per plot key)."""
    seed = hash(tuple(seed_parts)) & 0xFFFFFFFF
    return random.Random(seed)


def build_planar_frame_from_wall_plane(
    points_xyz: Sequence[Tuple[float, float, float]],
    rng: Optional[random.Random] = None,
    *,
    z_negative: bool = True,
) -> PlanarFrame:
    """
    Shared planar frame for a vertical curtain wall.

    Three random ``(X, Y, Z)`` samples define the wall plane. The plot horizontal axis
    ``u`` lies in that plane (along the wall); vertical uses global ``Z`` (not projected),
    signed by ``z_negative`` (default: plot ``-Z``).
    """
    z_sign = -1.0 if z_negative else 1.0
    if not points_xyz:
        return PlanarFrame(0.0, 0.0, 1.0, 0.0, z_sign)

    xy = [(p[0], p[1]) for p in points_xyz]
    origin_x = sum(p[0] for p in points_xyz) / len(points_xyz)
    origin_y = sum(p[1] for p in points_xyz) / len(points_xyz)

    if len(points_xyz) < 3:
        return build_planar_frame(xy, z_negative=z_negative)

    r = rng if rng is not None else random.Random(0)
    pts = list(points_xyz)

    for _ in range(48):
        p1, p2, p3 = r.sample(pts, 3)
        v1 = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
        v2 = (p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2])
        nx = v1[1] * v2[2] - v1[2] * v2[1]
        ny = v1[2] * v2[0] - v1[0] * v2[2]
        nz = v1[0] * v2[1] - v1[1] * v2[0]
        nlen = math.hypot(nx, ny, nz)
        if nlen < 1e-9:
            continue
        # u_hat = e_z × n (horizontal, along wall in a vertical plane)
        ux, uy = -ny / nlen, nx / nlen
        ulen = math.hypot(ux, uy)
        if ulen < 1e-9:
            continue
        u_hat_x, u_hat_y = ux / ulen, uy / ulen

        pux, puy = principal_u_direction_xy(xy)
        if u_hat_x * pux + u_hat_y * puy < 0:
            u_hat_x, u_hat_y = -u_hat_x, -u_hat_y

        return PlanarFrame(origin_x, origin_y, u_hat_x, u_hat_y, z_sign)

    return build_planar_frame(xy, z_negative=z_negative)


def plan_stack_key(
    x: float, y: float, frame: PlanarFrame, *, round_m: float = 0.5
) -> float:
    """Bucket for surfaces stacked at the same facade (offset only normal to the wall)."""
    perp = -(x - frame.origin_x) * frame.u_hat_y + (y - frame.origin_y) * frame.u_hat_x
    step = max(round_m, 1e-6)
    return round(perp / step) * step


@dataclass
class SurfaceMeshLayout:
    """Plot offsets for one Fläche in a combined surface-set mesh."""

    u_offset: float = 0.0
    z_plot_offset: float = 0.0
    use_wall_station: bool = False


def wall_z_plot_bounds(
    wrows: Sequence[WallRow],
    opening_quads: Sequence[OpeningQuad3D] = (),
    *,
    z_sign: float = -1.0,
) -> Tuple[float, float]:
    """Return ``(plot_y_top, plot_y_bottom)`` using axis ``z_sign * Z``."""
    zs: List[float] = [r.z for r in wrows]
    for quad in opening_quads:
        for _x, _y, z in quad:
            zs.append(z)
    if not zs:
        return (0.0, 0.0)
    z_lo, z_hi = min(zs), max(zs)
    a, b = z_sign * z_hi, z_sign * z_lo
    return (min(a, b), max(a, b))


def wall_u_bounds(
    wrows: Sequence[WallRow],
    frame: PlanarFrame,
    opening_quads: Sequence[OpeningQuad3D] = (),
) -> Tuple[float, float]:
    """Return ``(u_lo, u_hi)`` from the shared planar frame."""
    us: List[float] = [frame.xy_to_u(r.x, r.y) for r in wrows]
    for quad in opening_quads:
        for x, y, _z in quad:
            us.append(frame.xy_to_u(x, y))
    if not us:
        return (0.0, 0.0)
    return min(us), max(us)


def _z_phys_bounds(
    wrows: Sequence[WallRow],
    opening_quads: Sequence[OpeningQuad3D] = (),
) -> Tuple[float, float]:
    zs: List[float] = [r.z for r in wrows]
    for quad in opening_quads:
        for _x, _y, z in quad:
            zs.append(z)
    if not zs:
        return (0.0, 0.0)
    return min(zs), max(zs)


def layout_surface_set_mesh_offsets(
    surfaces: Sequence[Tuple[int, List[WallRow], str, List[OpeningQuad3D]]],
    frame: PlanarFrame,
    *,
    adjacency_tol_m: float = 0.35,
) -> Dict[int, SurfaceMeshLayout]:
    """
    Map Fläche -> plot offsets that close gaps in combined elevation meshes.

    Walls stacked vertically (overlapping ``u``, adjacent ``z`` data) are shifted so the
    upper wall meets the top of the wall below. Walls adjacent along ``u`` at the same
    height are shifted so each wall starts where the neighbour ends. Openings inherit
    the same offsets via the renderer.
    """
    if not surfaces:
        return {}

    @dataclass
    class _Geom:
        fl: int
        wrows: List[WallRow]
        oq: List[OpeningQuad3D]
        z_lo: float
        z_hi: float
        plot_top: float
        plot_bottom: float
        u_lo: float
        u_hi: float
        u_cent: float

    geoms: List[_Geom] = []
    for fl, wrows, _level, oq in surfaces:
        if not wrows:
            continue
        plot_top, plot_bottom = wall_z_plot_bounds(wrows, ())
        z_lo, z_hi = _z_phys_bounds(wrows, ())
        u_lo, u_hi = wall_u_bounds(wrows, frame, ())
        u_cent = 0.5 * (u_lo + u_hi)
        geoms.append(
            _Geom(
                fl,
                wrows,
                oq,
                z_lo,
                z_hi,
                plot_top,
                plot_bottom,
                u_lo,
                u_hi,
                u_cent,
            )
        )

    layouts: Dict[int, SurfaceMeshLayout] = {
        g.fl: SurfaceMeshLayout() for g in geoms
    }
    tol = adjacency_tol_m

    def _z_vertically_adjacent(a: _Geom, b: _Geom) -> bool:
        return b.z_lo - a.z_hi <= tol

    def _same_vertical_column(a: _Geom, b: _Geom) -> bool:
        return abs(a.u_cent - b.u_cent) <= tol

    def _u_horizontally_adjacent(a: _Geom, b: _Geom) -> bool:
        gap = b.u_lo - a.u_hi
        return -tol <= gap <= tol

    def _cluster(geoms_in: List[_Geom], overlap) -> List[List[_Geom]]:
        clusters: List[List[_Geom]] = []
        for g in geoms_in:
            merged = False
            for cluster in clusters:
                if any(overlap(g, h) for h in cluster):
                    cluster.append(g)
                    merged = True
                    break
            if not merged:
                clusters.append([g])
        return clusters

    # Vertical gap closing within the same facade column.
    for group in _cluster(geoms, _same_vertical_column):
        ordered = sorted(group, key=lambda g: (g.z_lo, g.fl))
        junction: Optional[float] = None
        prev: Optional[_Geom] = None
        for g in ordered:
            lay = layouts[g.fl]
            plot_top = g.plot_top + lay.z_plot_offset
            plot_bottom = g.plot_bottom + lay.z_plot_offset
            if (
                junction is not None
                and prev is not None
                and _same_vertical_column(prev, g)
                and _z_vertically_adjacent(prev, g)
            ):
                z_shift = junction - plot_bottom
                lay.z_plot_offset += z_shift
                plot_top += z_shift
            else:
                z_shift = 0.0
            junction = plot_top
            prev = g

    def _z_same_band(a: _Geom, b: _Geom) -> bool:
        overlap_lo = max(a.z_lo, b.z_lo)
        overlap_hi = min(a.z_hi, b.z_hi)
        return overlap_hi - overlap_lo > tol

    def _same_height_band(a: _Geom, b: _Geom) -> bool:
        return abs(a.u_cent - b.u_cent) > tol and _z_same_band(a, b)

    # Horizontal gap closing within overlapping-z clusters.
    for group in _cluster(geoms, _z_same_band):
        ordered = sorted(group, key=lambda g: (g.u_lo, g.fl))
        u_end: Optional[float] = None
        prev: Optional[_Geom] = None
        for g in ordered:
            lay = layouts[g.fl]
            u_lo = g.u_lo + lay.u_offset
            u_hi = g.u_hi + lay.u_offset
            if (
                u_end is not None
                and prev is not None
                and _same_height_band(prev, g)
                and _u_horizontally_adjacent(prev, g)
            ):
                u_shift = u_end - u_lo
                lay.u_offset += u_shift
                u_hi += u_shift
            u_end = u_hi
            prev = g

    return layouts


def layout_wall_station_offsets(
    surfaces: Sequence[Tuple[int, List[WallRow]]],
    frame: PlanarFrame,
    *,
    chain_gap_m: float = 0.15,
) -> Dict[int, float]:
    """
    Map Fläche -> ``u`` offset for combined elevation plots.

    Surfaces in the same plan stack (inner/outer, different levels) share offset 0 and
    use local arc length along each wall. Stacks along the facade are chained in plane-u.
    """
    if not surfaces:
        return {}

    stacks: Dict[float, List[Tuple[int, float, float]]] = {}
    for fl, wrows in surfaces:
        poly, _cum, width = build_lateral_profile(wrows)
        if not wrows:
            continue
        cx = sum(r.x for r in wrows) / len(wrows)
        cy = sum(r.y for r in wrows) / len(wrows)
        cu = frame.xy_to_u(cx, cy)
        key = plan_stack_key(cx, cy, frame)
        stacks.setdefault(key, []).append((fl, width, cu))

    offsets: Dict[int, float] = {}
    u_cursor = 0.0
    for _key in sorted(stacks.keys()):
        group = stacks[_key]
        max_width = max(w for _fl, w, _cu in group)
        for fl, _w, _cu in group:
            offsets[fl] = u_cursor
        u_cursor += max_width + chain_gap_m
    return offsets


def convex_hull_2d(points: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Andrew monotone-chain convex hull; returns vertices in counter-clockwise order."""
    uniq = sorted({(round(p[0], 6), round(p[1], 6)) for p in points})
    pts = [(a, b) for a, b in uniq]
    n = len(pts)
    if n < 3:
        return list(pts)

    def cross(o: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: List[Tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: List[Tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def planar_wall_boundary_uz(
    wrows: Sequence[WallRow],
    frame: PlanarFrame,
    opening_quads: Sequence[OpeningQuad3D] = (),
) -> List[Tuple[float, float]]:
    """Closed boundary polygon for one wall in ``(u, z_sign*Z)`` plot coordinates."""
    pts: List[Tuple[float, float]] = []
    for r in wrows:
        pts.append((frame.xy_to_u(r.x, r.y), frame.z_to_plot(r.z)))
    for quad in opening_quads:
        for x, y, z in quad:
            pts.append((frame.xy_to_u(x, y), frame.z_to_plot(z)))
    return convex_hull_2d(pts)
