"""Dual-panel mesh plots (min | max at complementary height fractions) for listed Fläche numbers.

Writes a geometry PNG and a force-mesh PNG per listed surface using the planar surface-set
renderer (same as ``plot_surface_set_n_y.py``).

Example::

    python plot_surfaces_n_y.py --csv "RC15 ! Surfaces ! Basic Internal Forces in Grid Points.csv" 5819 5578 5609

    python plot_surfaces_n_y.py 5819 5578 --out-dir ./my_plots
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from wall_forces.config import DEFAULT_CSV
from wall_forces.surface_set_plotting import (
    compute_shared_mesh_scale,
    force_mesh_use_absolute,
    parse_force_mesh_spec,
    plot_listed_surfaces,
)


def _default_csv_path() -> Path:
    return DEFAULT_CSV.with_suffix(".csv")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Create geometry and force-mesh plots for each listed surface (Fläche) "
            "from the wall CSV."
        )
    )
    parser.add_argument(
        "surfaces",
        type=int,
        nargs="+",
        metavar="SURFACE",
        help="One or more surface numbers (Fläche) to plot.",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
        help=f"Path to the semicolon-separated RFEM export. Default: {_default_csv_path()}",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output folder for PNGs. Default: <csv_stem>_surface_plots next to the CSV.",
    )
    parser.add_argument(
        "--force-mesh",
        default="n_y_min",
        help="Force mesh to plot, e.g. n_y_min (default), n_y_max, m_x_min.",
    )
    parser.add_argument(
        "--height-fraction",
        type=float,
        default=0.33,
        help="Fraction of wall height from the top for probe lines (default: 0.33).",
    )
    parser.add_argument(
        "--end-offset-m",
        type=float,
        default=1.0,
        help="End offset along wall width for wide-wall probes (default: 1.0 m).",
    )
    parser.add_argument(
        "--min-width-for-ends-m",
        type=float,
        default=3.0,
        help="Minimum plan width to use end/middle probe logic (default: 3.0 m).",
    )
    parser.add_argument(
        "--openings-csv",
        type=Path,
        default=None,
        help="Optional openings CSV (semicolon-separated). "
        "If omitted, openings_with_pts.csv beside the wall CSV is used when present.",
    )
    parser.add_argument(
        "--geometry-dir",
        type=Path,
        default=None,
        help="RFEM wall geometry CSV folder (Nodes/Lines/Surfaces/Openings). Default: wall_geometry/",
    )
    parser.add_argument(
        "--scale-percentile",
        type=float,
        default=95.0,
        help="Upper percentile for shared mesh color scale from the full CSV (default 95).",
    )
    args = parser.parse_args()

    csv_path = args.csv if args.csv is not None else _default_csv_path()
    if not csv_path.is_file():
        print(f"CSV not found: {csv_path}", file=sys.stderr)
        return 1

    fk, vt = parse_force_mesh_spec(args.force_mesh)
    mesh_abs = force_mesh_use_absolute(fk, vt)
    try:
        mesh_vmin, mesh_vmax = compute_shared_mesh_scale(
            csv_path,
            vt,
            fk,
            upper_percentile=args.scale_percentile,
            use_absolute=mesh_abs,
        )
    except ValueError as exc:
        print(f"Could not compute mesh color scale: {exc}", file=sys.stderr)
        return 1

    out_dir = args.out_dir
    if out_dir is None:
        out_dir = csv_path.parent / f"{csv_path.stem}_surface_plots"

    surfaces = [(fl, "inner") for fl in args.surfaces]
    from wall_forces.config import cli_building_levels

    paths = plot_listed_surfaces(
        surfaces,
        csv_path,
        out_dir,
        height_fraction_min=args.height_fraction,
        end_offset_m=args.end_offset_m,
        min_width_for_ends_m=args.min_width_for_ends_m,
        openings_csv=args.openings_csv,
        geometry_dir=args.geometry_dir,
        force_mesh=args.force_mesh,
        mesh_vmin=mesh_vmin,
        mesh_vmax=mesh_vmax,
        mesh_use_absolute=mesh_abs,
        building_levels=cli_building_levels(),
    )
    for p in paths:
        print(p, file=sys.stderr)
    if not paths:
        print("No plots written.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
