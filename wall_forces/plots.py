"""Matplotlib bar charts and mesh plots for wall forces."""

from __future__ import annotations

import math
import statistics
import sys
import textwrap
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from wall_forces.classification import level_elevation_for_sort
from wall_forces.config import (
    NY_MIN_SUBGROUP_BINS_BY_LEVEL,
    _SUMMARY_LOCATION_ORDER,
    subgroup_index_for_n_y_min,
)
from wall_forces.geometry import (
    build_lateral_profile,
    polyline_point,
    station_values_by_xy,
    value_at_arc_length,
    xy_to_s_on_polyline,
)
from wall_forces.governing_probe import governing_probe_s_z
from wall_forces.models import OpeningQuad3D, WallRow, WallSummary
from wall_forces.openings import probe_inside_openings_sz, sz_polys_from_opening_quads
from wall_forces.summary_compute import build_wall_summary_for_surface


def location_code_for_filename(location: str) -> str:
    """Short plan-location prefix for output filenames (Tower / Lower East / Lower West)."""
    return {
        "Tower": "T",
        "Lower East": "LE",
        "Lower West": "LW",
    }.get(location, location.replace(" ", "_"))


def write_location_bar_charts(
    summaries: List[WallSummary],
    fk: str,
    vt: str,
    summary_output_path: Path,
) -> List[Path]:
    """
    One PNG per plan location in ``_SUMMARY_LOCATION_ORDER``: x = level. Bar length matches the
    critical ``fk`` value (same proportions as the numbers). When all values are negative (typical
    for ``min``), bars are drawn upward by plotting ``-value``; the Y axis is labelled with the true
    signed values. Value printed inside bar; governing Fläche number beyond the bar tip in red.
    """
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.ticker as mticker
    except ImportError:
        print(
            "matplotlib is not installed; skipping bar charts. Install with: pip install matplotlib",
            file=sys.stderr,
        )
        return []

    if not summaries:
        return []

    by_key: Dict[Tuple[str, str], List[WallSummary]] = defaultdict(list)
    for s in summaries:
        by_key[(s.location, s.level)].append(s)

    crit_pick = min if vt == "min" else max
    base = summary_output_path.parent / summary_output_path.stem
    written: List[Path] = []

    for loc in _SUMMARY_LOCATION_ORDER:
        levels_here = sorted(
            {lvl for (lo, lvl) in by_key if lo == loc},
            key=level_elevation_for_sort,
            reverse=True,
        )
        if not levels_here:
            continue

        heights: List[float] = []
        flaechen: List[int] = []
        for level in levels_here:
            group = by_key[(loc, level)]
            crit = crit_pick(group, key=lambda w: w.final_value)
            heights.append(crit.final_value)
            flaechen.append(crit.flaeche)

        h_lo, h_hi = min(heights), max(heights)
        if h_hi <= 0.0:
            display_heights = [-h for h in heights]

            def _y_label_from_plot(y_d: float) -> str:
                return f"{-y_d:.6g}"
        elif h_lo >= 0.0:
            display_heights = list(heights)

            def _y_label_from_plot(y_d: float) -> str:
                return f"{y_d:.6g}"
        else:
            display_heights = list(heights)

            def _y_label_from_plot(y_d: float) -> str:
                return f"{y_d:.6g}"

        n = len(levels_here)
        fig_w = max(10.0, n * 0.65)
        fig, ax = plt.subplots(figsize=(fig_w, 6.5))
        x_idx = list(range(n))
        ax.bar(
            x_idx,
            display_heights,
            color="#4472C4",
            edgecolor="black",
            linewidth=0.6,
            zorder=2,
        )
        ax.set_xticks(x_idx)
        ax.set_xticklabels(levels_here, rotation=45, ha="right")
        ax.set_xlabel("Level")
        ax.set_ylabel(f"{fk} ({vt}) — critical value per level")
        ax.set_title(f"{loc}\nCritical {fk} (governing wall per level)")
        ax.axhline(0.0, color="#666666", linewidth=0.9, zorder=1)
        ax.grid(axis="y", linestyle=":", alpha=0.75, zorder=0)
        ax.margins(x=0.02)

        ax.yaxis.set_major_formatter(
            mticker.FuncFormatter(lambda y_d, _pos: _y_label_from_plot(y_d))
        )

        ylim = ax.get_ylim()
        yspan = ylim[1] - ylim[0] if ylim[1] != ylim[0] else 1.0
        pad = 0.025 * yspan

        for i, h in enumerate(heights):
            fl_nr = flaechen[i]
            dh = display_heights[i]
            if dh > yspan * 0.08:
                inner_y = dh / 2.0
                ax.text(
                    i,
                    inner_y,
                    f"{h:.6g}",
                    ha="center",
                    va="center",
                    fontsize=8,
                    color="white",
                    zorder=4,
                    clip_on=False,
                )
            else:
                if dh >= 0:
                    ly, lva = dh + pad * 0.5, "bottom"
                else:
                    ly, lva = dh - pad * 0.5, "top"
                ax.text(
                    i,
                    ly,
                    f"{h:.6g}",
                    ha="center",
                    va=lva,
                    fontsize=7,
                    color="black",
                    zorder=4,
                    clip_on=False,
                )

            bar_top = float(dh)
            if dh >= 0:
                ty = bar_top + pad
                va = "bottom"
            else:
                ty = bar_top - pad
                va = "top"
            ax.text(
                i,
                ty,
                str(fl_nr),
                ha="center",
                va=va,
                fontsize=10,
                fontweight="bold",
                color="red",
                zorder=5,
                clip_on=False,
            )

        fig.tight_layout()
        out_png = base.parent / f"{location_code_for_filename(loc)}_chart.png"
        fig.savefig(out_png, dpi=150, bbox_inches="tight")
        plt.close(fig)
        written.append(out_png)

    return written


def critical_wall_summaries_unique(
    summaries: List[WallSummary], vt: str
) -> Dict[int, WallSummary]:
    """One ``WallSummary`` per Fläche that is critical in at least one (location, level) group."""
    by_key: Dict[Tuple[str, str], List[WallSummary]] = defaultdict(list)
    for s in summaries:
        by_key[(s.location, s.level)].append(s)
    crit_pick = min if vt == "min" else max
    chosen: Dict[int, WallSummary] = {}
    present = {s.location for s in summaries}
    loc_order = [x for x in _SUMMARY_LOCATION_ORDER if x in present]
    loc_order.extend(sorted(present - set(loc_order)))
    for loc in loc_order:
        levels_here = sorted(
            {lvl for (lo, lvl) in by_key if lo == loc},
            key=level_elevation_for_sort,
            reverse=True,
        )
        for level in levels_here:
            group = by_key[(loc, level)]
            c = crit_pick(group, key=lambda w: w.final_value)
            chosen.setdefault(c.flaeche, c)
    return chosen


def _annotate_mesh_numeric_label(
    ax,
    text: str,
    xy: Tuple[float, float],
    *,
    fontsize: int = 8,
    zorder: int = 12,
    edge_frac: float = 0.14,
) -> None:
    """
    Draw a boxed numeric label near ``xy`` using offset points. Chooses offset and alignment so
    text near the left/right (or bottom/top) of the axes is pushed inward and not clipped.
    """
    x, y = xy
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    sx = x1 - x0
    sy = y1 - y0
    fx = (x - x0) / sx if sx > 1e-15 else 0.5
    fy = (y - y0) / sy if sy > 1e-15 else 0.5
    fx = max(0.0, min(1.0, fx))
    fy = max(0.0, min(1.0, fy))

    pad = 11.0
    mid_dx = 5.0
    mid_dy = 9.0

    if fx < edge_frac:
        dx = pad
        ha = "left"
    elif fx > 1.0 - edge_frac:
        dx = -pad
        ha = "right"
    else:
        dx = mid_dx
        ha = "left"

    if fy < edge_frac:
        dy = pad
        va = "bottom"
    elif fy > 1.0 - edge_frac:
        dy = -pad
        va = "top"
    else:
        dy = mid_dy
        va = "bottom"

    ax.annotate(
        text,
        xy,
        xytext=(dx, dy),
        textcoords="offset points",
        fontsize=fontsize,
        color="black",
        ha=ha,
        va=va,
        bbox=dict(boxstyle="round,pad=0.25", facecolor="white", alpha=0.85),
        zorder=zorder,
        annotation_clip=False,
    )


def dedupe_s_z_mesh(
    ss: List[float], zz: List[float], vv: List[float]
) -> Tuple[List[float], List[float], List[float]]:
    bucket: Dict[Tuple[float, float], List[float]] = defaultdict(list)
    for a, b, c in zip(ss, zz, vv):
        bucket[(round(a, 4), round(b, 6))].append(c)
    sa, za, va = [], [], []
    for (a, b), vals in bucket.items():
        sa.append(a)
        za.append(b)
        va.append(statistics.mean(vals))
    return sa, za, va


def render_wall_mesh_axis(
    ax,
    fig,
    flaeche: int,
    wrows: List[WallRow],
    sm: WallSummary,
    fk: str,
    vt: str,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    opening_quads: List[OpeningQuad3D],
    *,
    axis_title: Optional[str] = None,
) -> bool:
    """
    Draw one filled ``(s, Z)`` mesh panel with overlays (target Z, end offsets, governing marker).
    Returns ``False`` if there are too few mesh points or invalid value range.
    """
    import matplotlib.tri as mtri
    from matplotlib.patches import Polygon as MplPolygon

    poly, cum, width = build_lateral_profile(wrows)
    xy_to_zv = station_values_by_xy(wrows)

    ss: List[float] = []
    zz: List[float] = []
    vv: List[float] = []
    for r in wrows:
        s_i = xy_to_s_on_polyline(poly, cum, r.x, r.y)
        ss.append(s_i)
        zz.append(r.z)
        vv.append(r.value)

    sa, za, va = dedupe_s_z_mesh(ss, zz, vv)
    if len(sa) < 3:
        return False

    zp = [-z for z in za]

    z_target = sm.z_target
    z_plot_target = -z_target
    v_at_start = value_at_arc_length(poly, cum, xy_to_zv, end_offset_m, z_target)
    v_at_end = value_at_arc_length(poly, cum, xy_to_zv, width - end_offset_m, z_target)

    sz_polys = sz_polys_from_opening_quads(poly, cum, opening_quads)
    gov_sz = governing_probe_s_z(
        poly,
        cum,
        width,
        xy_to_zv,
        z_target,
        end_offset_m,
        min_width_for_ends_m,
        sz_polys,
        sm.final_value,
        vt,
    )

    vmin, vmax = min(va), max(va)
    if not math.isfinite(vmin) or not math.isfinite(vmax):
        return False
    if abs(vmax - vmin) < 1e-12:
        vmax = vmin + 1e-9

    nlev = 24
    levels = [vmin + i * (vmax - vmin) / nlev for i in range(nlev + 1)]

    use_tr = len({round(s, 3) for s in sa}) >= 2 and len({round(z, 3) for z in zp}) >= 2
    mappable = None
    if use_tr:
        try:
            triang = mtri.Triangulation(sa, zp)
            mappable = ax.tricontourf(
                triang, va, levels=levels, cmap="turbo", extend="both"
            )
        except (ValueError, RuntimeError):
            mappable = None
    if mappable is None:
        mappable = ax.scatter(
            sa, zp, c=va, cmap="turbo", s=80, edgecolors="k", linewidths=0.3
        )

    if opening_quads:
        for quad in opening_quads:
            verts_2d: List[Tuple[float, float]] = []
            for x, y, z in quad:
                s_i = xy_to_s_on_polyline(poly, cum, x, y)
                w_arc = cum[-1]
                s_i = max(0.0, min(w_arc, s_i))
                verts_2d.append((s_i, -z))
            if len(verts_2d) >= 3:
                ax.add_patch(
                    MplPolygon(
                        verts_2d,
                        closed=True,
                        facecolor="white",
                        edgecolor="black",
                        linewidth=0.9,
                        zorder=8,
                    )
                )

    _mz = 10
    _az = 12

    fig.colorbar(mappable, ax=ax, fraction=0.046, pad=0.04).set_label(
        f"{fk} ({vt}) [kN/m]", fontsize=10
    )

    z_lo, z_hi = min(zp), max(zp)
    pad_z = (z_hi - z_lo) * 0.03 if z_hi != z_lo else 0.1
    ax.set_xlim(0.0, max(width, 1e-6))
    ax.set_ylim(z_lo - pad_z, z_hi + pad_z)

    ax.axhline(
        z_plot_target,
        color="black",
        linewidth=1.5,
        linestyle="-",
    )

    if width >= min_width_for_ends_m - 1e-9:
        ax.axvline(
            end_offset_m,
            color="black",
            linewidth=1.2,
            linestyle="--",
        )
        ax.axvline(
            width - end_offset_m,
            color="black",
            linewidth=1.2,
            linestyle=":",
        )
        start_inside_opening = probe_inside_openings_sz(
            end_offset_m, z_target, sz_polys
        )
        end_inside_opening = probe_inside_openings_sz(
            width - end_offset_m, z_target, sz_polys
        )
        if not math.isnan(v_at_start) and not start_inside_opening:
            ax.scatter(
                [end_offset_m],
                [z_plot_target],
                s=36,
                color="white",
                edgecolors="black",
                zorder=_mz,
            )
            _annotate_mesh_numeric_label(
                ax,
                f"{v_at_start:.4g}",
                (end_offset_m, z_plot_target),
                fontsize=8,
                zorder=_az,
            )
        if not math.isnan(v_at_end) and not end_inside_opening:
            ax.scatter(
                [width - end_offset_m],
                [z_plot_target],
                s=36,
                color="white",
                edgecolors="black",
                zorder=_mz,
            )
            _annotate_mesh_numeric_label(
                ax,
                f"{v_at_end:.4g}",
                (width - end_offset_m, z_plot_target),
                fontsize=8,
                zorder=_az,
            )

    if gov_sz is not None:
        s_gov, _z_gov = gov_sz
        ax.scatter(
            [s_gov],
            [-_z_gov],
            s=40,
            marker="s",
            color="white",
            edgecolors="black",
            linewidths=1.0,
            zorder=_mz,
        )
        _annotate_mesh_numeric_label(
            ax,
            f"{sm.final_value:.4g}",
            (s_gov, -_z_gov),
            fontsize=8,
            zorder=_az,
        )
    ax.set_xlabel("Distance along wall [m]")
    ax.set_ylabel("-Z [m]")
    title = axis_title if axis_title is not None else f"Wall Fläche {flaeche}"
    ax.set_title(title)
    ax.grid(True, linestyle=":", alpha=0.45)
    return True


def write_critical_wall_mesh_plots(
    walls: Dict[int, List[WallRow]],
    summaries: List[WallSummary],
    fk: str,
    vt: str,
    summary_output_path: Path,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    openings_by_surface: Optional[Dict[int, List[OpeningQuad3D]]] = None,
) -> List[Path]:
    """
    Filled contour on (distance along wall, Z) from CSV points, for each critical Fläche.
    Overlays: optional white opening quads (projected from global XYZ to ``(s, Z)``); target-Z horizontal line;
    verticals at end offsets when width allows; annotated interpolated ``fk`` at those intersections.
    Sidebar = ``WallSummary`` text.
    """
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print(
            "matplotlib is not installed; skipping mesh plots. Install with: pip install matplotlib",
            file=sys.stderr,
        )
        return []

    crit_map = critical_wall_summaries_unique(summaries, vt)
    if not crit_map:
        return []

    base = summary_output_path.parent / summary_output_path.stem
    written: List[Path] = []

    for flaeche in sorted(crit_map.keys()):
        sm = crit_map[flaeche]
        wrows = walls.get(flaeche)
        if not wrows:
            continue

        oq = (openings_by_surface or {}).get(flaeche, [])

        fig = plt.figure(figsize=(14.0, 7.0))
        gs = fig.add_gridspec(1, 2, width_ratios=[2.25, 1.0], wspace=0.28)
        ax = fig.add_subplot(gs[0, 0])

        if not render_wall_mesh_axis(
            ax,
            fig,
            flaeche,
            wrows,
            sm,
            fk,
            vt,
            height_fraction,
            end_offset_m,
            min_width_for_ends_m,
            oq,
        ):
            plt.close(fig)
            continue

        poly, cum, width = build_lateral_profile(wrows)
        xy_to_zv = station_values_by_xy(wrows)
        z_target = sm.z_target
        sz_polys = sz_polys_from_opening_quads(poly, cum, oq)
        gov_sz = governing_probe_s_z(
            poly,
            cum,
            width,
            xy_to_zv,
            z_target,
            end_offset_m,
            min_width_for_ends_m,
            sz_polys,
            sm.final_value,
            vt,
        )

        ax_txt = fig.add_subplot(gs[0, 1])
        ax_txt.axis("off")
        is_narrow = width < min_width_for_ends_m - 1e-9
        overlay_note = (
            f"Black horizontal: target Z = {z_target:.6g} m.\n"
        )
        if is_narrow:
            overlay_note += (
                f"Plan width {width:.6g} m < {min_width_for_ends_m:g} m: "
                f"end-offset lines not used (narrow-wall rule).\n"
            )
        else:
            overlay_note += (
                f"Vertical dashed/dotted: {end_offset_m:g} m from each end along width.\n"
                f"Labels: interpolated {fk} at (end offset, target Z).\n"
            )

        crit_xy_dist_m = ""
        if gov_sz is not None:
            s_gov, _z_gov = gov_sz
            x0, y0 = poly[0]
            xc, yc = polyline_point(poly, cum, s_gov)
            d_xy = math.hypot(xc - x0, yc - y0)
            crit_xy_dist_m = (
                f"Critical point — distance from wall start (plan XY only): {d_xy:.6g} m\n"
            )

        summary_body = (
            f"Plan location: {sm.location}\n"
            f"Level band: {sm.level}\n"
            f"Plan width (arc): {sm.width:.6g} m\n"
            f"Wall height (Z span): {sm.wall_height_m:.6g} m\n"
            f"Z range: {sm.z_min:.6g} … {sm.z_max:.6g} m\n"
            f"Target Z ({height_fraction * 100:.2f}% from top): {sm.z_target:.6g} m\n"
            f"Critical {fk}: {sm.final_value:.6g}\n"
            f"{crit_xy_dist_m}"
            f"Where final value comes from:\n  {sm.value_source}\n"
            f"\n{overlay_note}"
        )
        ax_txt.text(
            0.02,
            0.98,
            summary_body,
            transform=ax_txt.transAxes,
            fontsize=9,
            verticalalignment="top",
            fontfamily="monospace",
            bbox=dict(boxstyle="round", facecolor="#f5f5f5", edgecolor="#888888", alpha=1.0),
        )

        fig.suptitle(f"{fk} ({vt}) — mesh from CSV", fontsize=11, y=1.02)
        loc_code = location_code_for_filename(sm.location)
        out_png = base.parent / f"{loc_code}_{sm.level}_{flaeche}.png"
        fig.savefig(out_png, dpi=150, bbox_inches="tight")
        plt.close(fig)
        written.append(out_png)

    return written


def write_n_y_min_subgroup_dual_mesh_plots(
    walls_min: Dict[int, List[WallRow]],
    walls_max: Dict[int, List[WallRow]],
    summaries_min: List[WallSummary],
    fk: str,
    summary_output_path: Path,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    openings_by_surface: Optional[Dict[int, List[OpeningQuad3D]]] = None,
) -> List[Path]:
    """
    For ``n_y`` **min** subgroup bands only: one dual-panel PNG per (plan location, level, subgroup)
    showing the **same** Fläche mesh under ``min`` rows at ``height_fraction`` from top and ``max``
    rows at ``1 - height_fraction`` from top.

    Output directory (flat): ``<summary_stem>_plots/n_y_min_subgroups/``.
    Filenames: ``<loc_code>_<level>_subgroup_<NN>_<Fläche>.png`` (mesh is for the critical Fläche).
    """
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print(
            "matplotlib is not installed; skipping subgroup dual mesh plots.",
            file=sys.stderr,
        )
        return []

    by_sg: Dict[Tuple[str, str, int], List[WallSummary]] = defaultdict(list)
    for s in summaries_min:
        if s.level not in NY_MIN_SUBGROUP_BINS_BY_LEVEL:
            continue
        sg = subgroup_index_for_n_y_min(s.level, s.final_value)
        if sg is None:
            continue
        by_sg[(s.location, s.level, sg)].append(s)

    if not by_sg:
        return []

    root = summary_output_path.parent / f"{summary_output_path.stem}_plots" / "n_y_min_subgroups"
    root.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []

    present = {s.location for s in summaries_min}
    loc_order = [x for x in _SUMMARY_LOCATION_ORDER if x in present]
    loc_order.extend(sorted(present - set(loc_order)))

    hf_min = height_fraction
    hf_max = 1.0 - height_fraction
    pct_min = hf_min * 100.0
    pct_max = hf_max * 100.0

    for loc in loc_order:
        levels_here = sorted(
            {lvl for (lo, lvl, _sg) in by_sg if lo == loc},
            key=level_elevation_for_sort,
            reverse=True,
        )
        for level in levels_here:
            sg_ids = sorted(
                {sg for (lo, lvl, sg) in by_sg if lo == loc and lvl == level}
            )
            for sg in sg_ids:
                grp = by_sg[(loc, level, sg)]
                crit = min(grp, key=lambda w: w.final_value)
                fl = crit.flaeche
                w_min_rows = walls_min.get(fl)
                w_max_rows = walls_max.get(fl)
                if not w_min_rows or not w_max_rows:
                    continue

                sm_max = build_wall_summary_for_surface(
                    fl,
                    w_max_rows,
                    "max",
                    hf_max,
                    end_offset_m,
                    min_width_for_ends_m,
                    (openings_by_surface or {}).get(fl, []),
                )
                if sm_max is None:
                    continue

                sm_min = crit
                oq = (openings_by_surface or {}).get(fl, [])

                fig, (ax_l, ax_r) = plt.subplots(
                    1,
                    2,
                    figsize=(17.5, 7.4),
                )
                ok_l = render_wall_mesh_axis(
                    ax_l,
                    fig,
                    fl,
                    w_min_rows,
                    sm_min,
                    fk,
                    "min",
                    hf_min,
                    end_offset_m,
                    min_width_for_ends_m,
                    oq,
                    axis_title=(
                        f"n_y min — {pct_min:.2f}% from top | Fläche {fl}"
                    ),
                )
                ok_r = render_wall_mesh_axis(
                    ax_r,
                    fig,
                    fl,
                    w_max_rows,
                    sm_max,
                    fk,
                    "max",
                    hf_max,
                    end_offset_m,
                    min_width_for_ends_m,
                    oq,
                    axis_title=(
                        f"n_y max — {pct_max:.2f}% from top | Fläche {fl}"
                    ),
                )
                if not ok_l or not ok_r:
                    plt.close(fig)
                    continue

                fig.suptitle(
                    f"{fk} — {loc} / {level} / subgroup {sg} — "
                    f"most critical wall in band (Fläche {fl})\n"
                    f"n_y,min = {sm_min.final_value:.6g} kN/m  |  "
                    f"n_y,max @ {pct_max:.2f}% from top = {sm_max.final_value:.6g} kN/m",
                    fontsize=11,
                    y=1.02,
                )

                all_fl = sorted({w.flaeche for w in grp})
                surfaces_line = ", ".join(str(x) for x in all_fl)
                caption = textwrap.fill(
                    f"Surfaces in subgroup (Fläche): {surfaces_line}",
                    width=122,
                )
                n_cap_lines = caption.count("\n") + 1
                bottom_margin = min(0.44, 0.07 + 0.032 * n_cap_lines)
                fig.subplots_adjust(bottom=bottom_margin)
                fig.text(
                    0.5,
                    0.01,
                    caption,
                    ha="center",
                    va="bottom",
                    fontsize=8.5,
                    transform=fig.transFigure,
                    family="monospace",
                )

                lc = location_code_for_filename(loc)
                lev_safe = level.replace("/", "_")
                out_png = root / f"{lc}_{lev_safe}_subgroup_{sg:02d}_{fl}.png"
                fig.savefig(out_png, dpi=150, bbox_inches="tight", pad_inches=0.22)
                plt.close(fig)
                written.append(out_png)

    return written


def write_surface_list_dual_min_max_mesh_plots(
    walls_min: Dict[int, List[WallRow]],
    walls_max: Dict[int, List[WallRow]],
    surface_ids: Sequence[int],
    fk: str,
    output_dir: Path,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    openings_by_surface: Optional[Dict[int, List[OpeningQuad3D]]] = None,
) -> List[Path]:
    """
    One dual-panel PNG per requested Fläche: left = ``fk`` **min** rows at ``height_fraction`` from top,
    right = **max** rows at ``1 - height_fraction`` from top (same layout as subgroup ``n_y`` plots,
    without location / level / subgroup grouping).

    Output files: ``{output_dir}/surface_<Fläche>.png``.
    """
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print(
            "matplotlib is not installed; skipping surface dual mesh plots.",
            file=sys.stderr,
        )
        return []

    output_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []

    hf_min = height_fraction
    hf_max = 1.0 - height_fraction
    pct_min = hf_min * 100.0
    pct_max = hf_max * 100.0
    o_open = openings_by_surface or {}

    for fl in surface_ids:
        w_min_rows = walls_min.get(fl)
        w_max_rows = walls_max.get(fl)
        if not w_min_rows or not w_max_rows:
            print(
                f"Skipping Fläche {fl}: missing min and/or max CSV rows.",
                file=sys.stderr,
            )
            continue

        sm_min = build_wall_summary_for_surface(
            fl,
            w_min_rows,
            "min",
            hf_min,
            end_offset_m,
            min_width_for_ends_m,
            o_open.get(fl, []),
            allow_unclassified=True,
        )
        sm_max = build_wall_summary_for_surface(
            fl,
            w_max_rows,
            "max",
            hf_max,
            end_offset_m,
            min_width_for_ends_m,
            o_open.get(fl, []),
            allow_unclassified=True,
        )
        if sm_min is None or sm_max is None:
            print(
                f"Skipping Fläche {fl}: could not build summary (no finite probes or empty wall).",
                file=sys.stderr,
            )
            continue

        oq = o_open.get(fl, [])
        fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(17.5, 7.4))
        ok_l = render_wall_mesh_axis(
            ax_l,
            fig,
            fl,
            w_min_rows,
            sm_min,
            fk,
            "min",
            hf_min,
            end_offset_m,
            min_width_for_ends_m,
            oq,
            axis_title=(
                f"{fk} min — {pct_min:.2f}% from top | Fläche {fl}"
            ),
        )
        ok_r = render_wall_mesh_axis(
            ax_r,
            fig,
            fl,
            w_max_rows,
            sm_max,
            fk,
            "max",
            hf_max,
            end_offset_m,
            min_width_for_ends_m,
            oq,
            axis_title=(
                f"{fk} max — {pct_max:.2f}% from top | Fläche {fl}"
            ),
        )
        if not ok_l or not ok_r:
            plt.close(fig)
            print(
                f"Skipping Fläche {fl}: mesh render failed (too few points or invalid range).",
                file=sys.stderr,
            )
            continue

        fig.suptitle(
            f"Fläche {fl}\n"
            f"{fk},min = {sm_min.final_value:.6g} kN/m  |  "
            f"{fk},max @ {pct_max:.2f}% from top = {sm_max.final_value:.6g} kN/m",
            fontsize=11,
            y=1.02,
        )
        out_png = output_dir / f"surface_{fl}.png"
        fig.savefig(out_png, dpi=150, bbox_inches="tight", pad_inches=0.15)
        plt.close(fig)
        written.append(out_png)

    return written
