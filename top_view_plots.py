"""Top-view plan plots: walls as X–Y polylines, one PNG per building level (optionally per location).

Line colour and legend entry are keyed by wall thickness [cm]; line width scales with thickness.
Records need ``surface``, ``level``, ``thickness_cm``, and ``polyline``; ``location`` is optional
(empty location writes ``<level>.png`` directly under the output folder).
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Union

from location_maker import build_surface_lookup, load_final_data
from wall_forces.csv_io import load_walls_streaming
from wall_forces.geometry import build_lateral_profile, cumdist, polyline_point
from wall_forces.models import OpeningQuad3D
from wall_forces.openings import load_openings_by_surface, resolve_openings_csv_path
from wall_forces.summary_compute import build_wall_summary_for_surface

ThicknessSpec = Union[int, float, str]

DEFAULT_DPI = 300
DEFAULT_LABEL_FONTSIZE = 4.5
DEFAULT_FIGSIZE_IN = 14.0

_PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_OUTER_SURFACES_CSV = _PROJECT_ROOT / "OutsideSurfaces.csv"
DEFAULT_SURFACE_SETS_CSV = _PROJECT_ROOT / "Surface Sets.csv"


def _default_forces_csv() -> Path:
    from wall_forces.config import DEFAULT_CSV

    return DEFAULT_CSV.with_suffix(".csv")


def _safe_filename_part(text: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", text.strip()).replace(" ", "_")


def _safe_level_filename(level: str) -> str:
    return _safe_filename_part(level)

def _numeric_thickness(thickness: ThicknessSpec) -> Optional[float]:
    if thickness in ("", "-", None):
        return None
    if isinstance(thickness, (int, float)):
        return float(thickness)
    text = str(thickness).strip()
    if not text or text == "-":
        return None
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def collect_wall_top_view_records(
    csv_path: Path,
    surface_sets_csv: Path,
    outer_surfaces_csv: Path,
    *,
    height_fraction: float = 0.33,
    end_offset_m: float = 1.0,
    min_width_for_ends_m: float = 3.0,
    openings_by_surface: Optional[Dict[int, List[OpeningQuad3D]]] = None,
    allow_flaechen: Optional[Set[int]] = None,
) -> List[dict]:
    """
    One dict per wall surface with plan polyline, level, and thickness [cm].

    Mirrors the per-surface loop in ``write_all_walls_excel`` but keeps geometry for plotting.
    CLI-only: uses the project tables from :mod:`wall_forces.config`.
    """
    from wall_forces.config import (
        cli_building_levels,
        subgroup_index_for_n_y_min,
        wandstaerke_cm_for_subgroup,
    )

    final_data = load_final_data(surface_sets_csv, outer_surfaces_csv)
    surface_lookup = build_surface_lookup(final_data)
    building_levels = cli_building_levels()

    if allow_flaechen is not None:
        surface_ids = sorted(surface_lookup.keys() & allow_flaechen)
    else:
        surface_ids = sorted(surface_lookup.keys())

    vt_min = "min"
    fk = "n_y"
    walls_min = load_walls_streaming(
        csv_path, vt_min, fk, allow_flaechen=set(surface_ids)
    )

    openings = openings_by_surface or {}
    records: List[dict] = []

    for flaeche in surface_ids:
        meta = surface_lookup[flaeche]
        w_lo = walls_min.get(flaeche)
        if not w_lo:
            continue
        sm_min = build_wall_summary_for_surface(
            flaeche,
            w_lo,
            vt_min,
            height_fraction,
            end_offset_m,
            min_width_for_ends_m,
            openings.get(flaeche, []),
            plan_location=meta.location,
            building_levels=building_levels,
        )
        if sm_min is None:
            continue

        sub_group = subgroup_index_for_n_y_min(
            sm_min.level, sm_min.final_value, meta.inner_outer
        )
        thickness = wandstaerke_cm_for_subgroup(
            sm_min.level, sub_group, meta.inner_outer
        )
        poly, _cum, _width = build_lateral_profile(w_lo)
        if len(poly) < 2:
            continue

        records.append(
            {
                "surface": flaeche,
                "location": meta.location,
                "level": sm_min.level,
                "inner_outer": meta.inner_outer,
                "thickness_cm": thickness,
                "polyline": poly,
            }
        )

    return records


def _thickness_color_map(thicknesses: List[float]) -> Dict[float, str]:
    """Stable colour per distinct thickness (sorted ascending)."""
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        return {t: "#333333" for t in thicknesses}

    ordered = sorted(set(thicknesses))
    cmap = plt.get_cmap("tab10")
    n = max(len(ordered), 1)
    return {t: cmap(i / max(n - 1, 1)) for i, t in enumerate(ordered)}


def _linewidth_for_thickness(thickness_cm: float, *, base: float = 1.0) -> float:
    """Scale matplotlib linewidth from wall thickness [cm]."""
    return base + thickness_cm / 15.0


def _polyline_midpoint(poly: List[Tuple[float, float]]) -> Tuple[float, float]:
    """Point at half arc length along the wall polyline."""
    if not poly:
        return (0.0, 0.0)
    if len(poly) == 1:
        return poly[0]
    cum, total = cumdist(poly)
    if total <= 0.0:
        return poly[0]
    return polyline_point(poly, cum, total / 2.0)


def _plot_xy(x: float, y: float) -> Tuple[float, float]:
    """Map model coordinates to plot axes (180° rotation: negate X and Y)."""
    return (x, -y)


def _level_sort_key(level: str, elevation_by_name: Optional[Dict[str, float]] = None) -> float:
    """Sort key for level names (higher elevation first when elevations are known)."""
    if elevation_by_name and level in elevation_by_name:
        return elevation_by_name[level]
    return 0.0


def write_top_view_plots(
    records: List[dict],
    output_dir: Path,
    *,
    dpi: int = DEFAULT_DPI,
    label_fontsize: float = DEFAULT_LABEL_FONTSIZE,
    figsize_in: float = DEFAULT_FIGSIZE_IN,
    levels: Optional[List[str]] = None,
    level_elevations: Optional[Dict[str, float]] = None,
) -> List[Path]:
    """
    Write one PNG per building level, optionally nested under plan location.

    Output layout:
    - with location: ``<output_dir>/<location>/<level>.png``
    - without location (empty/missing): ``<output_dir>/<level>.png``

    :param levels: When provided, only write plots for these level names.
    :param level_elevations: Optional ``level name -> slab Z`` for sort order.
    """
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
    except ImportError:
        print(
            "matplotlib is not installed; cannot write top-view plots. "
            "Install with: pip install matplotlib",
            file=sys.stderr,
        )
        return []

    level_filter: Optional[Set[str]] = set(levels) if levels is not None else None

    by_location_level: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for rec in records:
        if level_filter is not None and rec["level"] not in level_filter:
            continue
        location = str(rec.get("location") or "").strip()
        by_location_level[(location, rec["level"])].append(rec)

    if not by_location_level:
        print("No wall records to plot.", file=sys.stderr)
        return []

    output_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []

    locations_sorted = sorted({loc for loc, _lvl in by_location_level})
    for location in locations_sorted:
        levels_here = sorted(
            {lvl for loc, lvl in by_location_level if loc == location},
            key=lambda name: _level_sort_key(name, level_elevations),
            reverse=True,
        )
        if location:
            loc_dir = output_dir / _safe_filename_part(location)
            loc_dir.mkdir(parents=True, exist_ok=True)
        else:
            loc_dir = output_dir

        for level in levels_here:
            walls = by_location_level[(location, level)]
            thickness_vals: List[float] = []
            for w in walls:
                t = _numeric_thickness(w["thickness_cm"])
                if t is not None:
                    thickness_vals.append(t)

            color_map = _thickness_color_map(thickness_vals)
            default_color = "#888888"

            fig, ax = plt.subplots(figsize=(figsize_in, figsize_in))

            for w in walls:
                poly = w["polyline"]
                plot_pts = [_plot_xy(p[0], p[1]) for p in poly]
                xs = [pt[0] for pt in plot_pts]
                ys = [pt[1] for pt in plot_pts]
                t = _numeric_thickness(w["thickness_cm"])
                color = (
                    color_map.get(t, default_color) if t is not None else default_color
                )
                lw = _linewidth_for_thickness(t) if t is not None else 1.5
                ax.plot(
                    xs,
                    ys,
                    color=color,
                    linewidth=lw,
                    solid_capstyle="round",
                    zorder=2,
                )

                mx, my = _plot_xy(*_polyline_midpoint(poly))
                ax.text(
                    mx,
                    my,
                    str(w["surface"]),
                    ha="center",
                    va="center",
                    fontsize=label_fontsize,
                    color="black",
                    zorder=10,
                    bbox=dict(
                        boxstyle="round,pad=0.2",
                        facecolor="white",
                        edgecolor="#666666",
                        alpha=0.92,
                        linewidth=0.6,
                    ),
                )

            ax.set_aspect("equal", adjustable="datalim")
            ax.autoscale()
            ax.margins(0.05)
            ax.grid(True, linestyle=":", alpha=0.45)
            ax.set_xlabel("X [m]")
            ax.set_ylabel("-Y [m]")
            title_scope = f"{location} / {level}" if location else level
            ax.set_title(f"Top view — {title_scope} ({len(walls)} walls)")

            legend_thicknesses = sorted(set(thickness_vals))
            handles: List[Line2D] = []
            labels: List[str] = []
            for t in legend_thicknesses:
                handles.append(
                    Line2D(
                        [0],
                        [0],
                        color=color_map[t],
                        linewidth=_linewidth_for_thickness(t),
                        solid_capstyle="round",
                    )
                )
                labels.append(f"{int(t) if t == int(t) else t:g} cm")
            if handles:
                ax.legend(
                    handles,
                    labels,
                    title="Wandstärke",
                    loc="upper left",
                    bbox_to_anchor=(1.02, 1.0),
                    borderaxespad=0.0,
                    framealpha=0.95,
                )

            out_png = loc_dir / f"{_safe_level_filename(level)}.png"
            fig.savefig(out_png, dpi=dpi, bbox_inches="tight", pad_inches=0.15)
            plt.close(fig)
            written.append(out_png)

    return written


def run_top_view_plots(
    csv_path: Path,
    surface_sets_csv: Path,
    outer_surfaces_csv: Path,
    output_dir: Path,
    *,
    height_fraction: float = 0.33,
    end_offset_m: float = 1.0,
    min_width_for_ends_m: float = 3.0,
    openings_csv_path: Optional[Path] = None,
    dpi: int = DEFAULT_DPI,
    label_fontsize: float = DEFAULT_LABEL_FONTSIZE,
    figsize_in: float = DEFAULT_FIGSIZE_IN,
    levels: Optional[List[str]] = None,
) -> List[Path]:
    if not csv_path.is_file():
        raise FileNotFoundError(f"Forces CSV not found: {csv_path}")
    if not surface_sets_csv.is_file():
        raise FileNotFoundError(f"Surface sets CSV not found: {surface_sets_csv}")
    if not outer_surfaces_csv.is_file():
        raise FileNotFoundError(f"Outer surfaces CSV not found: {outer_surfaces_csv}")

    openings_by_surface: Dict[int, List[OpeningQuad3D]] = {}
    op_resolved = resolve_openings_csv_path(csv_path, openings_csv_path)
    if op_resolved is not None:
        openings_by_surface = load_openings_by_surface(op_resolved)

    records = collect_wall_top_view_records(
        csv_path,
        surface_sets_csv,
        outer_surfaces_csv,
        height_fraction=height_fraction,
        end_offset_m=end_offset_m,
        min_width_for_ends_m=min_width_for_ends_m,
        openings_by_surface=openings_by_surface,
    )
    return write_top_view_plots(
        records,
        output_dir,
        dpi=dpi,
        label_fontsize=label_fontsize,
        figsize_in=figsize_in,
        levels=levels,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Top-view wall plan plots by plan location and building level."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=_default_forces_csv(),
        help="RFEM Basic Internal Forces in Grid Points CSV.",
    )
    parser.add_argument(
        "--surface-sets-csv",
        type=Path,
        default=DEFAULT_SURFACE_SETS_CSV,
        help="RFEM Surface Sets CSV (semicolon-separated).",
    )
    parser.add_argument(
        "--outer-surfaces-csv",
        type=Path,
        default=DEFAULT_OUTER_SURFACES_CSV,
        help="CSV listing outer Fläche numbers (first column).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Output folder for PNGs (default: <csv_stem>_top_view_plots beside forces CSV).",
    )
    parser.add_argument(
        "--height-fraction",
        type=float,
        default=0.33,
        help="Height from top for min n_y slice when assigning level/thickness (default 0.33).",
    )
    parser.add_argument(
        "--end-offset-m",
        type=float,
        default=1.0,
        help="End offset along wall width [m] for summary/thickness assignment.",
    )
    parser.add_argument(
        "--min-width-for-ends-m",
        type=float,
        default=3.0,
        help="Minimum wall width [m] to use end-offset probes.",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=DEFAULT_DPI,
        help=f"PNG resolution in dots per inch (default {DEFAULT_DPI}).",
    )
    parser.add_argument(
        "--label-fontsize",
        type=float,
        default=DEFAULT_LABEL_FONTSIZE,
        help=f"Surface-number label font size in points (default {DEFAULT_LABEL_FONTSIZE}).",
    )
    parser.add_argument(
        "--figsize-in",
        type=float,
        default=DEFAULT_FIGSIZE_IN,
        help=f"Square figure size in inches (default {DEFAULT_FIGSIZE_IN}).",
    )
    args = parser.parse_args()

    out_dir = (
        args.output_dir
        if args.output_dir is not None
        else args.csv.with_name(f"{args.csv.stem}_top_view_plots")
    )

    try:
        written = run_top_view_plots(
            args.csv,
            args.surface_sets_csv,
            args.outer_surfaces_csv,
            out_dir,
            height_fraction=args.height_fraction,
            end_offset_m=args.end_offset_m,
            min_width_for_ends_m=args.min_width_for_ends_m,
            dpi=args.dpi,
            label_fontsize=args.label_fontsize,
            figsize_in=args.figsize_in,
        )
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        sys.exit(1)

    if not written:
        print("No top-view plots were written.", file=sys.stderr)
        sys.exit(1)

    print(f"Wrote {len(written)} plot(s) to {out_dir}", file=sys.stderr)
    for p in written:
        print(p, file=sys.stderr)


if __name__ == "__main__":
    main()
