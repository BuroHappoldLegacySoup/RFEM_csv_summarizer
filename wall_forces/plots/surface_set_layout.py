"""Surface-set figure layout, axis ticks, and label placement."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from wall_forces.classification import level_elevation_for_sort
from wall_forces.geometry import PlanarFrame
from wall_forces.models import WallRow, WallSummary
from wall_forces.openings import OpeningPoly3D, point_in_polygon_2d
from wall_forces.wall_geometry_io import SurfaceOutline, outline_uz_polygon

from wall_forces.plots.common import A4_PAGE_LONG_IN, A4_PAGE_SHORT_IN, SURFACE_SET_SAVE_DPI

BuildingLevels = Sequence[Tuple[str, float]]


def _level_sort_key(
    building_levels: Optional[BuildingLevels] = None,
) -> Callable[[str], float]:
    """Return a sort key for level names using ``building_levels`` when given."""

    def key(level_name: str) -> float:
        return level_elevation_for_sort(level_name, building_levels)

    return key


def _surface_uz_bounds(
    wrows: List[WallRow],
    frame: PlanarFrame,
    opening_polys: List[OpeningPoly3D],
    *,
    surface_outline: Optional[SurfaceOutline] = None,
) -> Tuple[float, float, float, float]:
    """Return ``(u_lo, u_hi, z_lo, z_hi)`` in plot coordinates ``(u, z_sign*Z)``."""
    us: List[float] = []
    zs: List[float] = []

    if surface_outline is not None and surface_outline.boundary:
        for u, zp in outline_uz_polygon(surface_outline.boundary, frame):
            us.append(u)
            zs.append(zp)
        for opoly in surface_outline.openings:
            for u, zp in outline_uz_polygon(opoly, frame):
                us.append(u)
                zs.append(zp)
    else:
        for r in wrows:
            us.append(frame.xy_to_u(r.x, r.y))
            zs.append(frame.z_to_plot(r.z))
        for opoly in opening_polys:
            for x, y, z in opoly:
                us.append(frame.xy_to_u(x, y))
                zs.append(frame.z_to_plot(z))

    if not us:
        return (0.0, 0.0, 0.0, 0.0)
    return min(us), max(us), min(zs), max(zs)


def _surface_boundary_u_bounds(
    wrows: List[WallRow],
    frame: PlanarFrame,
    *,
    surface_outline: Optional[SurfaceOutline] = None,
) -> Tuple[float, float]:
    """Return ``(u_lo, u_hi)`` from the wall outline only (openings excluded)."""
    if surface_outline is not None and surface_outline.boundary:
        us = [u for u, _zp in outline_uz_polygon(surface_outline.boundary, frame)]
    else:
        us = [frame.xy_to_u(r.x, r.y) for r in wrows]
    if not us:
        return (0.0, 0.0)
    return min(us), max(us)


def _nice_u_tick_step(span: float, *, n_target: int = 6) -> float:
    raw = span / max(n_target - 1, 1)
    mag = 10 ** math.floor(math.log10(max(raw, 1e-9)))
    for mult in (1, 2, 5, 10):
        step = mult * mag
        if step >= raw * 0.999:
            return step
    return 10.0 * mag


SURFACE_SET_LABEL_FONT_SIZE = 9
SURFACE_SET_DATA_PAD_FRAC = 0.02
SURFACE_SET_LABEL_MIN_Z_GAP_M = 2.35
# ISO A3 page [in]; landscape = 420 × 297 mm.
A3_PAGE_SHORT_IN = 297.0 / 25.4
A3_PAGE_LONG_IN = 420.0 / 25.4
SURFACE_SET_U_AXIS_A3_THRESHOLD_M = 20.0
SURFACE_ROLE_LABEL_COLORS = {"inner": "blue", "outer": "green"}
SURFACE_GEOMETRY_FILL = "#d9d9d9"


def _surface_set_page_size_inches(
    u_extent: float,
    z_extent: float,
    *,
    wall_u_origin: float,
    wall_u_hi: float,
) -> Tuple[float, float, bool]:
    """Return ``(fig_w, fig_h, use_a3)``; use A3 when u ticks exceed +20 m."""
    u_axis_max = wall_u_hi - wall_u_origin
    use_a3 = u_axis_max > SURFACE_SET_U_AXIS_A3_THRESHOLD_M
    if use_a3:
        page_short, page_long = A3_PAGE_SHORT_IN, A3_PAGE_LONG_IN
    else:
        page_short, page_long = A4_PAGE_SHORT_IN, A4_PAGE_LONG_IN

    if z_extent > u_extent:
        return page_short, page_long, use_a3
    return page_long, page_short, use_a3


def _surface_set_layout_fracs(
    use_a3: bool,
    *,
    caption_top_margin: float = 0.18,
    with_colorbar: bool = False,
) -> Dict[str, float]:
    """Figure/axes margin fractions; tight layout without gutter labels."""
    plot_top = 1.0 - caption_top_margin
    subplot_left = 0.10
    subplot_bottom = 0.06
    subplot_top = plot_top
    if with_colorbar:
        subplot_right = 0.90 if use_a3 else 0.87
    else:
        subplot_right = 0.97 if use_a3 else 0.95
    return {
        "left_frac": subplot_left,
        "right_frac": subplot_right,
        "bottom_frac": subplot_bottom,
        "top_frac": subplot_top,
        "subplot_left": subplot_left,
        "subplot_right": subplot_right,
        "subplot_bottom": subplot_bottom,
        "subplot_top": subplot_top,
        "u_label_frac": SURFACE_SET_DATA_PAD_FRAC,
        "colorbar_size": "3.0%",
        "colorbar_pad": 0.10,
    }


def _polygon_centroid_2d(poly: Sequence[Tuple[float, float]]) -> Tuple[float, float]:
    """Area-weighted centroid of a simple 2D polygon."""
    n = len(poly)
    if n == 0:
        return (0.0, 0.0)
    if n < 3:
        return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)

    area = 0.0
    cx = 0.0
    cz = 0.0
    for i in range(n):
        x0, z0 = poly[i]
        x1, z1 = poly[(i + 1) % n]
        cross = x0 * z1 - x1 * z0
        area += cross
        cx += (x0 + x1) * cross
        cz += (z0 + z1) * cross
    area *= 0.5
    if abs(area) < 1e-12:
        return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)
    return (cx / (6.0 * area), cz / (6.0 * area))


def _dist_point_to_segment(
    px: float,
    py: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
) -> float:
    dx = x2 - x1
    dy = y2 - y1
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _min_boundary_edge_distance(
    u: float,
    z: float,
    boundary: Sequence[Tuple[float, float]],
) -> float:
    n = len(boundary)
    if n < 2:
        return 0.0
    return min(
        _dist_point_to_segment(u, z, boundary[i][0], boundary[i][1], boundary[j][0], boundary[j][1])
        for i in range(n)
        for j in ((i + 1) % n,)
    )


def _inside_opening(u: float, z: float, openings: Sequence[Sequence[Tuple[float, float]]]) -> bool:
    return any(
        point_in_polygon_2d(u, z, op)
        for op in openings
        if len(op) >= 3
    )


def _min_avoid_distance(
    u: float,
    z: float,
    avoid_pts: Sequence[Tuple[float, float]],
) -> float:
    if not avoid_pts:
        return float("inf")
    return min(math.hypot(u - au, z - az) for au, az in avoid_pts)


def _surface_interior_candidates(
    boundary: Sequence[Tuple[float, float]],
    *,
    nu: int = 16,
    nz: int = 12,
) -> List[Tuple[float, float]]:
    us = [p[0] for p in boundary]
    zs = [p[1] for p in boundary]
    u_min, u_max = min(us), max(us)
    z_min, z_max = min(zs), max(zs)
    u_span = max(u_max - u_min, 1e-6)
    z_span = max(z_max - z_min, 1e-6)
    out: List[Tuple[float, float]] = []
    for i in range(nu):
        for j in range(nz):
            u = u_min + (i + 0.5) * u_span / nu
            z = z_min + (j + 0.5) * z_span / nz
            if point_in_polygon_2d(u, z, boundary):
                out.append((u, z))
    return out


def _surface_number_label_placement_uz(
    boundary: Sequence[Tuple[float, float]],
    openings: Sequence[Sequence[Tuple[float, float]]],
    avoid_pts: Sequence[Tuple[float, float]],
) -> Tuple[str, Tuple[float, float], Tuple[float, float]]:
    """
  Return ``(mode, text_uz, anchor_uz)``.

    Priority: centred on-surface label, then any on-surface spot, then arrow callout.
    """
    if len(boundary) < 3:
        return ("text", (0.0, 0.0), (0.0, 0.0))

    us = [p[0] for p in boundary]
    zs = [p[1] for p in boundary]
    u_min, u_max = min(us), max(us)
    z_min, z_max = min(zs), max(zs)
    u_span = max(u_max - u_min, 1e-6)
    z_span = max(z_max - z_min, 1e-6)
    min_dim = min(u_span, z_span)
    critical_clear = max(1.0, 0.12 * min_dim)
    edge_clear = max(0.35, 0.10 * min_dim)

    centroid = _polygon_centroid_2d(boundary)
    candidates = _surface_interior_candidates(boundary)

    def valid_center(u: float, z: float) -> bool:
        if _inside_opening(u, z, openings):
            return False
        if _min_avoid_distance(u, z, avoid_pts) < critical_clear:
            return False
        if _min_boundary_edge_distance(u, z, boundary) < edge_clear:
            return False
        return True

    def valid_anywhere(u: float, z: float) -> bool:
        return not _inside_opening(u, z, openings)

    if valid_center(*centroid):
        return ("text", centroid, centroid)

    center_hits = [p for p in candidates if valid_center(*p)]
    if center_hits:
        best = min(
            center_hits,
            key=lambda p: math.hypot(p[0] - centroid[0], p[1] - centroid[1]),
        )
        return ("text", best, best)

    anywhere_hits = [p for p in candidates if valid_anywhere(*p)]
    if anywhere_hits:
        def anywhere_score(p: Tuple[float, float]) -> Tuple[float, float]:
            dist_cent = math.hypot(p[0] - centroid[0], p[1] - centroid[1])
            dist_crit = _min_avoid_distance(p[0], p[1], avoid_pts)
            return (-dist_cent, dist_crit)

        best = max(anywhere_hits, key=anywhere_score)
        return ("text", best, best)

    anchor = centroid
    if not point_in_polygon_2d(*anchor, boundary) or _inside_opening(*anchor, openings):
        anchor = (0.5 * (u_min + u_max), 0.5 * (z_min + z_max))
    if _inside_opening(*anchor, openings) and anywhere_hits:
        anchor = anywhere_hits[0]

    offset = max(0.8, 0.18 * min_dim)
    directions = (
        (0.0, offset),
        (0.0, -offset),
        (-offset, 0.0),
        (offset, 0.0),
        (-offset, offset),
        (offset, offset),
        (-offset, -offset),
        (offset, -offset),
    )
    for du, dz in directions:
        text = (anchor[0] + du, anchor[1] + dz)
        if _inside_opening(*text, openings):
            continue
        if _min_avoid_distance(*text, avoid_pts) < 0.5 * critical_clear:
            continue
        return ("arrow", text, anchor)

    return ("arrow", (anchor[0], anchor[1] + offset), anchor)


def _draw_surface_number_label(
    ax,
    label: str,
    placement: Tuple[str, Tuple[float, float], Tuple[float, float]],
    *,
    fontsize: int,
    color: str = "black",
) -> None:
    _mode, text_uz, _anchor_uz = placement
    ax.text(
        text_uz[0],
        text_uz[1],
        label,
        ha="center",
        va="center",
        fontsize=fontsize,
        fontweight="bold",
        color=color,
        zorder=13,
        clip_on=True,
    )


def _surface_set_axis_limits(
    data_u_lo: float,
    data_u_hi: float,
    z_lo: float,
    z_hi: float,
    fig_w_in: float,
    fig_h_in: float,
    *,
    left_frac: float = 0.07,
    right_frac: float = 0.90,
    bottom_frac: float = 0.08,
    top_frac: float = 0.82,
    u_label_frac: float = SURFACE_SET_DATA_PAD_FRAC,
) -> Tuple[float, float, float, float]:
    """Axis limits that fill the axes while keeping a small data pad."""
    ax_w = fig_w_in * max(right_frac - left_frac, 0.1)
    ax_h = fig_h_in * max(top_frac - bottom_frac, 0.1)
    axes_aspect = ax_w / ax_h

    u_data_span = max(data_u_hi - data_u_lo, 1e-6)
    z_data_span = max(z_hi - z_lo, 1e-6)
    u_c = 0.5 * (data_u_lo + data_u_hi)
    z_c = 0.5 * (z_lo + z_hi)

    u_span = u_data_span * (1.0 + 2.0 * u_label_frac)
    z_span = z_data_span * (1.0 + 2.0 * u_label_frac)

    if u_span / z_span < axes_aspect:
        u_span = z_span * axes_aspect
    else:
        z_span = u_span / axes_aspect

    return (
        u_c - 0.5 * u_span,
        u_c + 0.5 * u_span,
        z_c - 0.5 * z_span,
        z_c + 0.5 * z_span,
    )


def _set_surface_set_u_axis_ticks(ax, u_origin: float) -> None:
    """Place u ticks with ``0`` at the leftmost wall edge (``u_origin``)."""
    import matplotlib.ticker as mticker

    x_lo, x_hi = ax.get_xlim()
    rel_lo = x_lo - u_origin
    rel_hi = x_hi - u_origin
    step = _nice_u_tick_step(rel_hi - rel_lo)

    start = step * math.floor(rel_lo / step)
    end = step * math.ceil(rel_hi / step)
    rel_ticks: List[float] = []
    t = start
    while t <= end + 1e-9:
        rel_ticks.append(t)
        t += step

    if rel_lo <= 0.0 <= rel_hi and not any(abs(r) < 1e-9 for r in rel_ticks):
        rel_ticks.append(0.0)
        rel_ticks.sort()

    data_ticks = [u_origin + r for r in rel_ticks]
    labels: List[str] = []
    for r in rel_ticks:
        if abs(r) < 0.01:
            labels.append("0")
        elif abs(r - round(r)) < 0.01:
            labels.append(f"{int(round(r))}")
        else:
            labels.append(f"{r:.1f}")

    ax.xaxis.set_major_locator(mticker.FixedLocator(data_ticks))
    ax.xaxis.set_major_formatter(mticker.FixedFormatter(labels))


def _iter_surface_set_labels(
    bounds_by_level: Dict[str, List[Tuple[int, float, float, float, float]]],
    plot_u_mid: float,
    *,
    total_walls: int,
    building_levels: Optional[BuildingLevels] = None,
):
    """Yield ``(text, u_anchor, z_center, side)`` for each surface-set label."""
    levels = sorted(bounds_by_level.keys(), key=_level_sort_key(building_levels))
    wall_idx = 0
    for level in levels:
        group = sorted(bounds_by_level[level], key=lambda t: t[1])
        z_lo = min(t[3] for t in group)
        z_hi = max(t[4] for t in group)
        z_center = 0.5 * (z_lo + z_hi)

        if len(group) > 2:
            label_text = ", ".join(str(t[0]) for t in group)
            yield label_text, group[0][1], z_center, "left"
        elif len(group) == 2 and total_walls == 2:
            for i, (fl, u_lo, u_hi, z_lo_i, z_hi_i) in enumerate(group):
                z_c = 0.5 * (z_lo_i + z_hi_i)
                side = "left" if i == 0 else "right"
                u_anchor = u_lo if side == "left" else u_hi
                yield str(fl), u_anchor, z_c, side
        else:
            for _i, (fl, u_lo, u_hi, z_lo_i, z_hi_i) in enumerate(group):
                z_c = 0.5 * (z_lo_i + z_hi_i)
                if total_walls == 2:
                    side = "left" if wall_idx == 0 else "right"
                    wall_idx += 1
                else:
                    side = "left"
                u_anchor = u_lo if side == "left" else u_hi
                yield str(fl), u_anchor, z_c, side


def _spread_surface_set_label_z(
    ideal_zs: Sequence[float],
    z_min: float,
    z_max: float,
    *,
    min_gap: float,
) -> List[float]:
    """Return vertically separated label z positions, staying near ideals when possible."""
    n = len(ideal_zs)
    if n <= 1:
        return list(ideal_zs)

    order = sorted(range(n), key=lambda i: ideal_zs[i])
    positions = [ideal_zs[i] for i in order]
    margin = 0.35 * min_gap
    z_lo = z_min + margin
    z_hi = z_max - margin
    available = max(z_hi - z_lo, min_gap)

    required_span = (n - 1) * min_gap
    if required_span > available:
        step = available / (n - 1)
        positions = [z_lo + i * step for i in range(n)]
    else:
        for i in range(1, n):
            if positions[i] - positions[i - 1] < min_gap:
                positions[i] = positions[i - 1] + min_gap
        overflow = positions[-1] - z_hi
        if overflow > 0:
            for i in range(n):
                positions[i] -= overflow
        underflow = z_lo - positions[0]
        if underflow > 0:
            for i in range(n):
                positions[i] += underflow
        for i in range(1, n):
            if positions[i] - positions[i - 1] < min_gap:
                positions[i] = positions[i - 1] + min_gap

    resolved = [0.0] * n
    for rank, orig_i in enumerate(order):
        resolved[orig_i] = positions[rank]
    return resolved


def _resolve_surface_set_label_z(
    labels: Sequence[Tuple[str, float, float, str]],
    z_min: float,
    z_max: float,
    *,
    total_walls: int,
) -> List[Tuple[str, float, float, float, str]]:
    """Return ``(text, u_anchor, z_wall, z_label, side)`` with separated left labels."""
    if total_walls <= 3:
        return [(text, u_anchor, z_wall, z_wall, side) for text, u_anchor, z_wall, side in labels]

    left_idx = [i for i, (_t, _u, _z, side) in enumerate(labels) if side == "left"]
    if len(left_idx) <= 1:
        return [(text, u_anchor, z_wall, z_wall, side) for text, u_anchor, z_wall, side in labels]

    ideal = [labels[i][2] for i in left_idx]
    spread = _spread_surface_set_label_z(
        ideal,
        z_min,
        z_max,
        min_gap=SURFACE_SET_LABEL_MIN_Z_GAP_M,
    )

    resolved: List[Tuple[str, float, float, float, str]] = []
    spread_map = {left_idx[i]: spread[i] for i in range(len(left_idx))}
    for i, (text, u_anchor, z_wall, side) in enumerate(labels):
        z_label = spread_map.get(i, z_wall)
        resolved.append((text, u_anchor, z_wall, z_label, side))
    return resolved


def _surface_set_label_u_text(
    side: str,
    x_lo: float,
    x_hi: float,
) -> float:
    gutter = SURFACE_SET_DATA_PAD_FRAC * (x_hi - x_lo)
    if side == "left":
        return x_lo + gutter
    return x_hi - gutter


def _draw_surface_set_label(
    ax,
    text: str,
    u_anchor: float,
    z_wall: float,
    z_label: float,
    side: str,
    x_lo: float,
    x_hi: float,
) -> None:
    """Place surface number inside the axes margin with an arrow to the wall edge."""
    u_text = _surface_set_label_u_text(side, x_lo, x_hi)
    xy = (u_anchor, z_wall)
    xytext = (u_text, z_label)
    ha = "left" if side == "left" else "right"
    ax.annotate(
        text,
        xy=xy,
        xytext=xytext,
        textcoords="data",
        fontsize=SURFACE_SET_LABEL_FONT_SIZE,
        fontweight="bold",
        color="black",
        ha=ha,
        va="center",
        arrowprops=dict(
            arrowstyle="-|>",
            color="black",
            lw=1.0,
            shrinkA=2,
            shrinkB=2,
        ),
        zorder=14,
        annotation_clip=True,
        clip_on=True,
    )


def _draw_surface_set_level_labels(
    ax,
    bounds_by_level: Dict[str, List[Tuple[int, float, float, float, float]]],
    plot_u_mid: float,
    x_lo: float,
    x_hi: float,
    z_lo: float,
    z_hi: float,
    *,
    total_walls: int,
    building_levels: Optional[BuildingLevels] = None,
) -> None:
    """Label surfaces in black inside the axes gutters."""
    raw = list(
        _iter_surface_set_labels(
            bounds_by_level,
            plot_u_mid,
            total_walls=total_walls,
            building_levels=building_levels,
        )
    )
    for text, u_anchor, z_wall, z_label, side in _resolve_surface_set_label_z(
        raw, z_lo, z_hi, total_walls=total_walls
    ):
        _draw_surface_set_label(
            ax, text, u_anchor, z_wall, z_label, side, x_lo, x_hi
        )


def _draw_surface_set_xx_lines(
    ax,
    entries: Sequence[
        Tuple[int, str, List[WallRow], WallSummary, List[OpeningPoly3D], Optional[SurfaceOutline]]
    ],
    bounds_by_level: Dict[str, List[Tuple[int, float, float, float, float]]],
    height_fractions: Sequence[float],
    *,
    building_levels: Optional[BuildingLevels] = None,
    z_sign: float = -1.0,
) -> None:
    """Dotted probe line(s) per building level at each height fraction from top."""
    level_z_phys: Dict[str, List[float]] = {}
    for _fl, _role, wrows, sm, _op, _ol in entries:
        z_lo_p = min(r.z for r in wrows)
        z_hi_p = max(r.z for r in wrows)
        bucket = level_z_phys.setdefault(sm.level, [z_hi_p, z_lo_p])
        bucket[0] = max(bucket[0], z_hi_p)
        bucket[1] = min(bucket[1], z_lo_p)

    for height_fraction in height_fractions:
        segments: List[Tuple[float, float, float]] = []
        for level in sorted(bounds_by_level.keys(), key=_level_sort_key(building_levels)):
            group = bounds_by_level[level]
            u_lo = min(t[1] for t in group)
            u_hi = max(t[2] for t in group)
            z_hi_p, z_lo_p = level_z_phys[level]
            z_target = z_hi_p - height_fraction * (z_hi_p - z_lo_p)
            z_plot = z_sign * z_target
            segments.append((u_lo, u_hi, z_plot))

        merged: List[Tuple[float, float, float]] = []
        z_merge_tol = 0.2
        for u_lo, u_hi, z_plot in sorted(segments, key=lambda s: s[2]):
            if merged and abs(merged[-1][2] - z_plot) <= z_merge_tol:
                prev_u_lo, prev_u_hi, prev_z = merged[-1]
                merged[-1] = (min(prev_u_lo, u_lo), max(prev_u_hi, u_hi), prev_z)
            else:
                merged.append((u_lo, u_hi, z_plot))

        for u_lo, u_hi, z_plot in merged:
            ax.plot(
                [u_lo, u_hi],
                [z_plot, z_plot],
                color="black",
                linewidth=1.5,
                linestyle=":",
                zorder=9,
            )


def _set_surface_set_level_yaxis(
    ax,
    bounds_by_level: Dict[str, List[Tuple[int, float, float, float, float]]],
    *,
    building_levels: Optional[BuildingLevels] = None,
) -> None:
    """Y-axis ticks at level band centres, labelled with building level names."""
    levels = sorted(bounds_by_level.keys(), key=_level_sort_key(building_levels))
    ticks: List[float] = []
    labels: List[str] = []
    for level in levels:
        group = bounds_by_level[level]
        z_lo = min(t[3] for t in group)
        z_hi = max(t[4] for t in group)
        ticks.append(0.5 * (z_lo + z_hi))
        labels.append(level)
    if ticks:
        ax.set_yticks(ticks)
        ax.set_yticklabels(labels)
    ax.set_ylabel("Level")

