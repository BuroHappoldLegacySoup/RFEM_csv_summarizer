"""Planar (u, -Z) surface mesh and geometry rendering."""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from wall_forces.geometry import (
    PlanarFrame,
    build_lateral_profile,
    planar_wall_boundary_uz,
    polyline_point,
    station_values_by_xy,
)
from wall_forces.governing_probe import governing_probe_s_z
from wall_forces.models import WallRow, WallSummary
from wall_forces.openings import OpeningPoly3D, sz_polys_from_opening_polys
from wall_forces.wall_geometry_io import SurfaceOutline, extend_mesh_to_boundary, outline_uz_polygon

from wall_forces.plots.annotate import annotate_mesh_numeric_label
from wall_forces.plots.common import DEFAULT_MESH_CMAP, dedupe_s_z_mesh
from wall_forces.plots.mesh_draw import draw_contour_or_scatter_mesh, finite_mesh_limits
from wall_forces.plots.surface_set_layout import (
    SURFACE_GEOMETRY_FILL,
    _draw_surface_number_label,
    _surface_number_label_placement_uz,
)

def _draw_planar_probe_critical_markers(
    ax,
    wrows: List[WallRow],
    frame: PlanarFrame,
    opening_polys: List[OpeningPoly3D],
    end_offset_m: float,
    min_width_for_ends_m: float,
    vt: str,
    probes: Sequence[Tuple[WallSummary, str]],
    *,
    use_absolute: bool = False,
) -> None:
    """Draw diamond markers and boxed values for one or more probe summaries."""
    if not probes:
        return

    poly, cum, width = build_lateral_profile(wrows)
    xy_to_zv = station_values_by_xy(wrows)
    sz_polys = (
        sz_polys_from_opening_polys(poly, cum, opening_polys) if opening_polys else []
    )

    for sm, label_side in probes:
        gov_sz = governing_probe_s_z(
            poly,
            cum,
            width,
            xy_to_zv,
            sm.z_target,
            end_offset_m,
            min_width_for_ends_m,
            sz_polys,
            sm.final_value,
            vt,
        )
        if gov_sz is None:
            continue
        s_gov, z_gov = gov_sz
        x_gov, y_gov = polyline_point(poly, cum, s_gov)
        u_gov = frame.xy_to_u(x_gov, y_gov)
        display_val = abs(sm.final_value) if use_absolute else sm.final_value
        ax.scatter(
            [u_gov],
            [frame.z_to_plot(z_gov)],
            s=50,
            marker="D",
            color="white",
            edgecolors="black",
            linewidths=1.0,
            zorder=10,
        )
        annotate_mesh_numeric_label(
            ax,
            f"{display_val:.4g}",
            (u_gov, frame.z_to_plot(z_gov)),
            fontsize=8,
            zorder=12,
            right_of=label_side == "right",
            left_of=label_side == "left",
        )


def render_planar_surface_mesh(
    ax,
    wrows: List[WallRow],
    sm: WallSummary,
    fk: str,
    vt: str,
    frame: PlanarFrame,
    opening_polys: List[OpeningPoly3D],
    end_offset_m: float,
    min_width_for_ends_m: float,
    *,
    surface_outline: Optional[SurfaceOutline] = None,
    cmap: str = DEFAULT_MESH_CMAP,
    vmin: Optional[float] = None,
    vmax: Optional[float] = None,
    surface_label: Optional[Tuple[str, str]] = None,
    surface_number_label: Optional[str] = None,
    highlight_critical: bool = True,
    probe_highlights: Optional[Sequence[Tuple[WallSummary, str]]] = None,
    use_absolute: bool = False,
    mesh_extend: str = "both",
) -> bool:
    """
    Draw one surface in shared planar ``(u, z_sign*Z)`` coordinates from CSV ``(X, Y, Z)``.

    When ``surface_outline`` is set, the wall edge and openings come from RFEM boundary
    lines; mesh points are extended to that outline using the nearest station value.
    """
    from matplotlib.patches import Polygon as MplPolygon

    poly, cum, width = build_lateral_profile(wrows)
    xy_to_zv = station_values_by_xy(wrows)

    uu: List[float] = []
    zz: List[float] = []
    vv: List[float] = []
    for r in wrows:
        uu.append(frame.xy_to_u(r.x, r.y))
        zz.append(r.z)
        vv.append(r.value)

    ua, za, va = dedupe_s_z_mesh(uu, zz, vv)
    boundary_xyz = surface_outline.boundary if surface_outline else ()
    if boundary_xyz:
        ua, za, va = extend_mesh_to_boundary(
            ua, za, va, wrows, boundary_xyz, frame, xy_to_zv
        )
        ua, za, va = dedupe_s_z_mesh(ua, za, va)

    if len(ua) < 3:
        return False

    zp = [frame.z_to_plot(z) for z in za]
    plot_va = [abs(v) for v in va] if use_absolute else va

    if opening_polys:
        sz_polys = sz_polys_from_opening_polys(poly, cum, opening_polys)
    else:
        sz_polys = []

    limits = finite_mesh_limits(plot_va, vmin=vmin, vmax=vmax)
    if limits is None:
        return False
    plot_vmin, plot_vmax = limits

    mesh_artist = draw_contour_or_scatter_mesh(
        ax,
        ua,
        zp,
        plot_va,
        cmap=cmap,
        vmin=plot_vmin,
        vmax=plot_vmax,
        extend=mesh_extend,
    )

    polys_to_draw = opening_polys
    if surface_outline is not None and surface_outline.openings:
        polys_to_draw = surface_outline.openings
    for opoly in polys_to_draw:
        verts_2d = outline_uz_polygon(opoly, frame)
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

    if surface_outline is not None and surface_outline.boundary:
        boundary = outline_uz_polygon(surface_outline.boundary, frame)
    else:
        boundary = planar_wall_boundary_uz(wrows, frame, ())
    if len(boundary) >= 3:
        outline_patch = MplPolygon(
            boundary,
            closed=True,
            fill=False,
            edgecolor="#333333",
            linewidth=1.8,
            linestyle="-",
            zorder=11,
        )
        ax.add_patch(outline_patch)
        if mesh_artist is not None and hasattr(mesh_artist, "set_clip_path"):
            mesh_artist.set_clip_path(outline_patch)

    markers: List[Tuple[WallSummary, str]] = []
    if probe_highlights:
        markers.extend(probe_highlights)
    elif highlight_critical:
        markers.append((sm, "right"))
    if markers:
        _draw_planar_probe_critical_markers(
            ax,
            wrows,
            frame,
            opening_polys,
            end_offset_m,
            min_width_for_ends_m,
            vt,
            markers,
            use_absolute=use_absolute,
        )

    if surface_number_label is not None:
        opening_uz_polys: List[List[Tuple[float, float]]] = []
        for opoly in polys_to_draw:
            verts_2d = outline_uz_polygon(opoly, frame)
            if len(verts_2d) >= 3:
                opening_uz_polys.append(verts_2d)

        avoid_pts: List[Tuple[float, float]] = []
        if markers:
            poly_avoid, cum_avoid, _width_avoid = build_lateral_profile(wrows)
            for probe_sm, _side in markers:
                gov_sz = governing_probe_s_z(
                    poly_avoid,
                    cum_avoid,
                    width,
                    xy_to_zv,
                    probe_sm.z_target,
                    end_offset_m,
                    min_width_for_ends_m,
                    sz_polys,
                    probe_sm.final_value,
                    vt,
                )
                if gov_sz is not None:
                    s_gov, z_gov = gov_sz
                    x_gov, y_gov = polyline_point(poly_avoid, cum_avoid, s_gov)
                    avoid_pts.append(
                        (frame.xy_to_u(x_gov, y_gov), frame.z_to_plot(z_gov))
                    )

        boundary_uz = boundary if len(boundary) >= 3 else list(zip(ua, zp))
        placement = _surface_number_label_placement_uz(
            boundary_uz,
            opening_uz_polys,
            avoid_pts,
        )
        u_span = max((p[0] for p in boundary_uz), default=0.0) - min(
            (p[0] for p in boundary_uz), default=0.0
        )
        z_span = max((p[1] for p in boundary_uz), default=0.0) - min(
            (p[1] for p in boundary_uz), default=0.0
        )
        label_fs = 8 if min(u_span, z_span) < 4.0 else 9
        _draw_surface_number_label(
            ax,
            surface_number_label,
            placement,
            fontsize=label_fs,
        )

    if surface_label is not None:
        label_text, label_color = surface_label
        ax.text(
            sum(ua) / len(ua),
            sum(zp) / len(zp),
            label_text,
            ha="center",
            va="center",
            fontsize=11,
            fontweight="bold",
            color=label_color,
            zorder=14,
            clip_on=False,
        )

    return True


def render_planar_surface_geometry(
    ax,
    wrows: List[WallRow],
    frame: PlanarFrame,
    opening_polys: List[OpeningPoly3D],
    *,
    surface_outline: Optional[SurfaceOutline] = None,
    surface_number_label: Optional[str] = None,
    surface_number_color: str = "black",
) -> bool:
    """Draw wall outline filled light gray with white openings and a surface-number label."""
    from matplotlib.patches import Polygon as MplPolygon

    polys_to_draw = opening_polys
    if surface_outline is not None and surface_outline.openings:
        polys_to_draw = surface_outline.openings

    if surface_outline is not None and surface_outline.boundary:
        boundary = outline_uz_polygon(surface_outline.boundary, frame)
    else:
        boundary = planar_wall_boundary_uz(wrows, frame, ())
    if len(boundary) < 3:
        return False

    ax.add_patch(
        MplPolygon(
            boundary,
            closed=True,
            facecolor=SURFACE_GEOMETRY_FILL,
            edgecolor="#333333",
            linewidth=1.8,
            linestyle="-",
            zorder=5,
        )
    )

    for opoly in polys_to_draw:
        verts_2d = outline_uz_polygon(opoly, frame)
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

    if surface_number_label is not None:
        opening_uz_polys: List[List[Tuple[float, float]]] = []
        for opoly in polys_to_draw:
            verts_2d = outline_uz_polygon(opoly, frame)
            if len(verts_2d) >= 3:
                opening_uz_polys.append(verts_2d)

        placement = _surface_number_label_placement_uz(
            boundary,
            opening_uz_polys,
            [],
        )
        u_span = max((p[0] for p in boundary), default=0.0) - min(
            (p[0] for p in boundary), default=0.0
        )
        z_span = max((p[1] for p in boundary), default=0.0) - min(
            (p[1] for p in boundary), default=0.0
        )
        label_fs = 8 if min(u_span, z_span) < 4.0 else 9
        _draw_surface_number_label(
            ax,
            surface_number_label,
            placement,
            fontsize=label_fs,
            color=surface_number_color,
        )

    return True
