"""Surface-set combined geometry and force mesh plot writers."""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from wall_forces.geometry import PlanarFrame, build_planar_frame_from_wall_plane, rng_for_surface_set
from wall_forces.models import WallRow, WallSummary
from wall_forces.openings import OpeningPoly3D
from wall_forces.summary_compute import build_wall_summary_for_surface
from wall_forces.wall_geometry_io import SurfaceOutline, WallGeometryStore

from wall_forces.plots.common import (
    DEFAULT_MESH_CMAP,
    SURFACE_SET_SAVE_DPI,
    critical_flaechen_per_level,
    mesh_values_for_rows,
    require_matplotlib,
    rounded_mesh_color_limits,
)
from wall_forces.plots.planar import render_planar_surface_geometry, render_planar_surface_mesh
from wall_forces.plots.surface_set_layout import (
    SURFACE_ROLE_LABEL_COLORS,
    _draw_surface_set_xx_lines,
    _set_surface_set_level_yaxis,
    _set_surface_set_u_axis_ticks,
    _surface_boundary_u_bounds,
    _surface_set_axis_limits,
    _surface_set_layout_fracs,
    _surface_set_page_size_inches,
    _surface_uz_bounds,
)

SurfaceSetPlotEntry = Tuple[
    int,
    str,
    List[WallRow],
    WallSummary,
    List[OpeningPoly3D],
    Optional[SurfaceOutline],
]


def _gather_surface_set_plot_entries(
    walls: Dict[int, List[WallRow]],
    surfaces: Sequence[Tuple[int, str]],
    openings_by_surface: Optional[Dict[int, List[OpeningPoly3D]]],
    geometry_store: Optional[WallGeometryStore],
    *,
    vt: str,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    building_levels: Optional[Sequence[Tuple[str, float]]] = None,
) -> Tuple[List[SurfaceSetPlotEntry], List[Tuple[float, float, float]]]:
    o_open = openings_by_surface or {}
    entries: List[SurfaceSetPlotEntry] = []
    xyz_samples: List[Tuple[float, float, float]] = []

    for fl, role in surfaces:
        wrows = walls.get(fl)
        if not wrows:
            print(f"Skipping Fläche {fl}: no CSV rows.", file=sys.stderr)
            continue
        opolys = o_open.get(fl, [])
        outline = (
            geometry_store.surface_outline(fl) if geometry_store is not None else None
        )
        sm = build_wall_summary_for_surface(
            fl,
            wrows,
            vt,
            height_fraction,
            end_offset_m,
            min_width_for_ends_m,
            [],
            opening_polys=opolys if opolys else None,
            allow_unclassified=True,
            building_levels=building_levels,
        )
        if sm is None:
            print(
                f"Skipping Fläche {fl}: could not build summary.",
                file=sys.stderr,
            )
            continue
        entries.append((fl, role, wrows, sm, opolys, outline))
        if outline is not None:
            for x, y, z in outline.boundary:
                xyz_samples.append((x, y, z))
            for opoly in outline.openings:
                for x, y, z in opoly:
                    xyz_samples.append((x, y, z))
        else:
            for r in wrows:
                xyz_samples.append((r.x, r.y, r.z))
            for opoly in opolys:
                for x, y, z in opoly:
                    xyz_samples.append((x, y, z))

    return entries, xyz_samples


def _surface_set_plot_figure_layout(
    entries: Sequence[SurfaceSetPlotEntry],
    frame: PlanarFrame,
    *,
    with_colorbar: bool = False,
) -> Tuple[
    object,
    object,
    Dict[str, List[Tuple[int, float, float, float, float]]],
    Dict[str, float],
    float,
    float,
    float,
    float,
    float,
]:
    """Shared figure sizing and axis limits for surface-set planar plots."""
    import matplotlib.pyplot as plt

    u_lo = u_hi = z_lo = z_hi = None
    for fl, _role, wrows, _sm, opolys, outline in entries:
        blo, bhi, zblo, zbhi = _surface_uz_bounds(
            wrows, frame, opolys, surface_outline=outline
        )
        u_lo = blo if u_lo is None else min(u_lo, blo)
        u_hi = bhi if u_hi is None else max(u_hi, bhi)
        z_lo = zblo if z_lo is None else min(z_lo, zblo)
        z_hi = zbhi if z_hi is None else max(z_hi, zbhi)
    u_extent = max((u_hi or 0.0) - (u_lo or 0.0), 1e-6)
    z_extent = max((z_hi or 0.0) - (z_lo or 0.0), 1e-6)

    bounds_by_level: Dict[str, List[Tuple[int, float, float, float, float]]] = (
        defaultdict(list)
    )
    for fl, _role, wrows, sm, opolys, outline in entries:
        blo, bhi, zblo, zbhi = _surface_uz_bounds(
            wrows, frame, opolys, surface_outline=outline
        )
        bounds_by_level[sm.level].append((fl, blo, bhi, zblo, zbhi))

    data_u_lo = u_lo if u_lo is not None else 0.0
    data_u_hi = u_hi if u_hi is not None else 0.0
    data_z_lo = z_lo if z_lo is not None else 0.0
    data_z_hi = z_hi if z_hi is not None else 0.0
    wall_u_origin = None
    wall_u_hi = None
    for _fl, _role, wrows, _sm, _opolys, outline in entries:
        blo, bhi = _surface_boundary_u_bounds(wrows, frame, surface_outline=outline)
        wall_u_origin = blo if wall_u_origin is None else min(wall_u_origin, blo)
        wall_u_hi = bhi if wall_u_hi is None else max(wall_u_hi, bhi)
    if wall_u_origin is None:
        wall_u_origin = data_u_lo
    if wall_u_hi is None:
        wall_u_hi = data_u_hi

    fig_w, fig_h, use_a3 = _surface_set_page_size_inches(
        u_extent,
        z_extent,
        wall_u_origin=wall_u_origin,
        wall_u_hi=wall_u_hi,
    )
    layout = _surface_set_layout_fracs(
        use_a3,
        caption_top_margin=_surface_set_title_top_margin(),
        with_colorbar=with_colorbar,
    )

    x_lo, x_hi, y_lo, y_hi = _surface_set_axis_limits(
        data_u_lo,
        data_u_hi,
        data_z_lo,
        data_z_hi,
        fig_w,
        fig_h,
        left_frac=layout["left_frac"],
        right_frac=layout["right_frac"],
        bottom_frac=layout["bottom_frac"],
        top_frac=layout["top_frac"],
        u_label_frac=layout["u_label_frac"],
    )

    fig, ax = plt.subplots(figsize=(fig_w, fig_h))
    return (
        fig,
        ax,
        bounds_by_level,
        layout,
        x_lo,
        x_hi,
        y_lo,
        y_hi,
        wall_u_origin,
    )


def _finalize_surface_set_axes(
    ax,
    *,
    bounds_by_level: Dict[str, List[Tuple[int, float, float, float, float]]],
    x_lo: float,
    x_hi: float,
    y_lo: float,
    y_hi: float,
    wall_u_origin: float,
    building_levels: Optional[Sequence[Tuple[str, float]]] = None,
) -> None:
    ax.margins(x=0.0, y=0.0)
    ax.set_xlim(x_lo, x_hi)
    ax.set_ylim(y_lo, y_hi)
    ax.set_aspect("equal", adjustable="box")
    _set_surface_set_u_axis_ticks(ax, wall_u_origin)
    _set_surface_set_level_yaxis(ax, bounds_by_level, building_levels=building_levels)
    ax.set_xlabel("")
    ax.grid(True, linestyle=":", alpha=0.45)


def _surface_set_title_top_margin() -> float:
    """Figure top margin for a two-line title above the plot."""
    return 0.10


def _surface_set_title_headline(
    *,
    title: str = "",
    location: str = "",
    set_number: str = "",
) -> str:
    """Return the plot headline.

    Prefers ``title`` (Surface Sets CSV Name). ``location`` / ``set_number`` are
    optional fallbacks for legacy CLI callers only.
    """
    if title.strip():
        return title.strip()
    if location and set_number:
        return f"{location} - Wandposition {set_number}"
    if set_number:
        return f"Wandposition {set_number}"
    if location:
        return location
    return "Surface set"


def _wandhoehe_fraction_text(fraction: float) -> str:
    """Format a height fraction for German plot subtitles."""
    for value, label in (
        (1.0 / 3.0, "1/3"),
        (2.0 / 3.0, "2/3"),
        (1.0 / 4.0, "1/4"),
        (3.0 / 4.0, "3/4"),
    ):
        if abs(fraction - value) < 0.02:
            return label
    return f"{fraction:.2f}"


def _surface_set_force_mesh_subtitle(
    fk: str,
    vt: str,
    height_fraction_low: float,
    height_fraction_high: float,
) -> str:
    if fk == "n_y" and vt == "min":
        force_label = "nyd_min"
    else:
        force_label = f"{fk}_{vt}"
    low = _wandhoehe_fraction_text(height_fraction_low)
    high = _wandhoehe_fraction_text(height_fraction_high)
    return f"{force_label} bei {low} bzw. {high} * Wandhöhe"


def _add_surface_set_colorbar(
    fig,
    ax,
    mappable,
    fk: str,
    vt: str,
    layout: Dict[str, float],
    *,
    vmin: float,
    vmax: float,
    use_absolute: bool = False,
    extend: str = "both",
):
    """Attach a colorbar with explicit min/max ticks inside the figure bounds."""
    import matplotlib.ticker as mticker
    from mpl_toolkits.axes_grid1 import make_axes_locatable

    del use_absolute  # real values are always shown; kept for call-site compatibility

    divider = make_axes_locatable(ax)
    cax = divider.append_axes(
        "right",
        size=layout["colorbar_size"],
        pad=layout["colorbar_pad"],
    )
    cb = fig.colorbar(mappable, cax=cax, extend=extend)
    cb.set_label(f"{fk} ({vt}) [kN/m]", fontsize=10)

    tick_lo, tick_hi = rounded_mesh_color_limits(vmin, vmax)
    locator = mticker.MaxNLocator(nbins=5)
    ticks = [t for t in locator.tick_values(tick_lo, tick_hi) if tick_lo <= t <= tick_hi]
    tick_set = {tick_lo, tick_hi, *ticks}
    cb.set_ticks(sorted(tick_set))
    cb.ax.tick_params(labelsize=8)
    cb.ax.yaxis.set_major_formatter(
        mticker.FuncFormatter(
            lambda x, _p: f"{x:.0f}" if abs(x - round(x)) < 1e-6 else f"{x:.4g}"
        )
    )
    return cb


def _draw_surface_set_title(
    fig,
    headline: str,
    subtitle: str = "",
) -> None:
    """Bold headline and optional subtitle centered above the plot."""
    fig.text(
        0.5,
        0.98,
        headline,
        ha="center",
        va="top",
        fontsize=11,
        fontweight="bold",
        transform=fig.transFigure,
    )
    if subtitle:
        fig.text(
            0.5,
            0.98 - 0.034,
            subtitle,
            ha="center",
            va="top",
            fontsize=10,
            fontweight="normal",
            transform=fig.transFigure,
        )


def write_surface_set_geometry_plot(
    walls: Dict[int, List[WallRow]],
    surfaces: Sequence[Tuple[int, str]],
    output_path: Path,
    openings_by_surface: Optional[Dict[int, List[OpeningPoly3D]]] = None,
    *,
    geometry_store: Optional[WallGeometryStore] = None,
    location: str = "",
    set_number: str = "",
    title: str = "",
    vt: str = "min",
    height_fraction: float = 0.33,
    end_offset_m: float = 1.0,
    min_width_for_ends_m: float = 3.0,
    color_by_role: bool = True,
    building_levels: Optional[Sequence[Tuple[str, float]]] = None,
    z_negative: bool = True,
) -> Optional[Path]:
    """
    Geometry-only planar plot: light-gray walls, white openings, surface numbers.

    When ``color_by_role`` is True, numbers are blue (inner) / green (outer) with a
    matching legend. When False, numbers are black and no role legend is shown.
    """
    plt = require_matplotlib(message="matplotlib is not installed; skipping surface-set geometry plot.")
    if plt is None:
        return None
    from matplotlib.lines import Line2D

    entries, xyz_samples = _gather_surface_set_plot_entries(
        walls,
        surfaces,
        openings_by_surface,
        geometry_store,
        vt=vt,
        height_fraction=height_fraction,
        end_offset_m=end_offset_m,
        min_width_for_ends_m=min_width_for_ends_m,
        building_levels=building_levels,
    )
    if not entries:
        return None

    frame = build_planar_frame_from_wall_plane(
        xyz_samples,
        rng_for_surface_set(title or location, set_number, "geometry"),
        z_negative=z_negative,
    )
    (
        fig,
        ax,
        bounds_by_level,
        layout,
        x_lo,
        x_hi,
        y_lo,
        y_hi,
        wall_u_origin,
    ) = _surface_set_plot_figure_layout(entries, frame)

    for fl, role, wrows, _sm, opolys, outline in entries:
        number_color = (
            SURFACE_ROLE_LABEL_COLORS.get(role, "black") if color_by_role else "black"
        )
        ok = render_planar_surface_geometry(
            ax,
            wrows,
            frame,
            opolys,
            surface_outline=outline,
            surface_number_label=str(fl),
            surface_number_color=number_color,
        )
        if not ok:
            plt.close(fig)
            return None

    _finalize_surface_set_axes(
        ax,
        bounds_by_level=bounds_by_level,
        x_lo=x_lo,
        x_hi=x_hi,
        y_lo=y_lo,
        y_hi=y_hi,
        wall_u_origin=wall_u_origin,
        building_levels=building_levels,
    )

    if color_by_role:
        legend_handles = [
            Line2D(
                [0],
                [0],
                marker="o",
                color="w",
                markerfacecolor=SURFACE_ROLE_LABEL_COLORS["inner"],
                markeredgecolor=SURFACE_ROLE_LABEL_COLORS["inner"],
                markersize=8,
                label="Innenwände",
            ),
            Line2D(
                [0],
                [0],
                marker="o",
                color="w",
                markerfacecolor=SURFACE_ROLE_LABEL_COLORS["outer"],
                markeredgecolor=SURFACE_ROLE_LABEL_COLORS["outer"],
                markersize=8,
                label="Außenwände",
            ),
        ]
        ax.legend(
            handles=legend_handles,
            loc="upper right",
            framealpha=0.9,
            fontsize=9,
        )
        subtitle = "Flächennummer, Wandtyp"
    else:
        subtitle = "Flächennummer"

    _draw_surface_set_title(
        fig,
        _surface_set_title_headline(
            title=title, location=location, set_number=set_number
        ),
        subtitle,
    )
    fig.subplots_adjust(
        left=layout["subplot_left"],
        right=layout["subplot_right"],
        bottom=layout["subplot_bottom"],
        top=layout["subplot_top"],
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=SURFACE_SET_SAVE_DPI, facecolor="white")
    plt.close(fig)
    return output_path


def write_surface_set_force_mesh_plot(
    walls: Dict[int, List[WallRow]],
    surfaces: Sequence[Tuple[int, str]],
    fk: str,
    vt: str,
    output_path: Path,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    openings_by_surface: Optional[Dict[int, List[OpeningPoly3D]]] = None,
    *,
    geometry_store: Optional[WallGeometryStore] = None,
    location: str = "",
    set_number: str = "",
    title: str = "",
    mesh_vmin: Optional[float] = None,
    mesh_vmax: Optional[float] = None,
    probe_height_fractions: Optional[Sequence[float]] = None,
    mesh_use_absolute: bool = False,
    cmap: str = DEFAULT_MESH_CMAP,
    building_levels: Optional[Sequence[Tuple[str, float]]] = None,
    z_negative: bool = True,
) -> Optional[Path]:
    """
    Force mesh plot for a surface set with dotted probe lines at each height fraction
    and a shared color scale across all generated plots.
    """
    plt = require_matplotlib(message="matplotlib is not installed; skipping surface-set force mesh plot.")
    if plt is None:
        return None

    entries, xyz_samples = _gather_surface_set_plot_entries(
        walls,
        surfaces,
        openings_by_surface,
        geometry_store,
        vt=vt,
        height_fraction=height_fraction,
        end_offset_m=end_offset_m,
        min_width_for_ends_m=min_width_for_ends_m,
        building_levels=building_levels,
    )
    if not entries:
        return None

    frame = build_planar_frame_from_wall_plane(
        xyz_samples,
        rng_for_surface_set(title or location, set_number, vt),
        z_negative=z_negative,
    )
    hf_high = 1.0 - height_fraction
    high_summaries: Dict[int, WallSummary] = {}
    high_roles: Dict[int, str] = {}
    for fl, role, wrows, _sm, opolys, _outline in entries:
        sm_high = build_wall_summary_for_surface(
            fl,
            wrows,
            vt,
            hf_high,
            end_offset_m,
            min_width_for_ends_m,
            [],
            opening_polys=opolys if opolys else None,
            allow_unclassified=True,
            building_levels=building_levels,
        )
        if sm_high is not None:
            high_summaries[fl] = sm_high
            high_roles[fl] = role

    critical_low = critical_flaechen_per_level(
        [(role, sm) for fl, role, _wrows, sm, _oq, _ol in entries],
        vt,
    )
    critical_high = critical_flaechen_per_level(
        [(high_roles[fl], high_summaries[fl]) for fl in high_summaries],
        vt,
    )

    g_vmin = mesh_vmin
    g_vmax = mesh_vmax
    if g_vmin is None or g_vmax is None:
        all_vals: List[float] = []
        for _fl, _role, wrows, _sm, _oq, _ol in entries:
            all_vals.extend(mesh_values_for_rows(wrows))
        if not all_vals:
            return None
        if mesh_use_absolute:
            all_vals = [abs(v) for v in all_vals]
        g_vmin = min(all_vals)
        g_vmax = max(all_vals)
        if abs(g_vmax - g_vmin) < 1e-12:
            g_vmax = g_vmin + 1e-9
    g_vmin, g_vmax = rounded_mesh_color_limits(g_vmin, g_vmax)

    (
        fig,
        ax,
        bounds_by_level,
        layout,
        x_lo,
        x_hi,
        y_lo,
        y_hi,
        wall_u_origin,
    ) = _surface_set_plot_figure_layout(
        entries,
        frame,
        with_colorbar=True,
    )

    xx_fractions = (
        list(probe_height_fractions)
        if probe_height_fractions is not None
        else [height_fraction, 1.0 - height_fraction]
    )

    for fl, role, wrows, sm, opolys, outline in entries:
        probe_highlights: List[Tuple[WallSummary, str]] = []
        if fl in critical_low:
            probe_highlights.append((sm, "right"))
        if fl in critical_high and fl in high_summaries:
            probe_highlights.append((high_summaries[fl], "left"))
        ok = render_planar_surface_mesh(
            ax,
            wrows,
            sm,
            fk,
            vt,
            frame,
            opolys,
            end_offset_m,
            min_width_for_ends_m,
            surface_outline=outline,
            cmap=cmap,
            vmin=g_vmin,
            vmax=g_vmax,
            highlight_critical=False,
            probe_highlights=probe_highlights or None,
            surface_number_label=None,
            use_absolute=mesh_use_absolute,
            mesh_extend="both",
        )
        if not ok:
            plt.close(fig)
            return None

    _finalize_surface_set_axes(
        ax,
        bounds_by_level=bounds_by_level,
        x_lo=x_lo,
        x_hi=x_hi,
        y_lo=y_lo,
        y_hi=y_hi,
        wall_u_origin=wall_u_origin,
        building_levels=building_levels,
    )

    _draw_surface_set_xx_lines(
        ax,
        entries,
        bounds_by_level,
        xx_fractions,
        building_levels=building_levels,
        z_sign=frame.z_sign,
    )

    mappable = plt.cm.ScalarMappable(
        cmap=cmap,
        norm=plt.Normalize(vmin=g_vmin, vmax=g_vmax),
    )
    mappable.set_array([])
    _draw_surface_set_title(
        fig,
        _surface_set_title_headline(
            title=title, location=location, set_number=set_number
        ),
        _surface_set_force_mesh_subtitle(
            fk,
            vt,
            xx_fractions[0],
            xx_fractions[1] if len(xx_fractions) > 1 else 1.0 - xx_fractions[0],
        ),
    )
    fig.subplots_adjust(
        left=layout["subplot_left"],
        right=layout["subplot_right"],
        bottom=layout["subplot_bottom"],
        top=layout["subplot_top"],
    )
    _add_surface_set_colorbar(
        fig,
        ax,
        mappable,
        fk,
        vt,
        layout,
        vmin=g_vmin,
        vmax=g_vmax,
        use_absolute=mesh_use_absolute,
        extend="both",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=SURFACE_SET_SAVE_DPI, facecolor="white")
    plt.close(fig)
    return output_path

