"""Dual-panel mesh plots (min | max at complementary height fractions) for listed Fläche numbers.

Same geometry and probing rules as the subgroup ``n_y_min_subgroups`` plots, without grouping by
location, level, or subgroup. Writes one PNG per surface: ``surface_<Fläche>.png``.

Example::

    python plot_surfaces_n_y.py --csv "RC15 ! Surfaces ! Basic Internal Forces in Grid Points.csv" 5819 5578 5609

    python plot_surfaces_n_y.py 5819 5578 --out-dir ./my_plots
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from wall_forces.config import DEFAULT_CSV
from wall_forces.csv_io import load_walls_streaming
from wall_forces.openings import load_openings_by_surface, resolve_openings_csv_path
from wall_forces.plots import write_surface_list_dual_min_max_mesh_plots


def _default_csv_path() -> Path:
    p = DEFAULT_CSV.with_suffix(".csv")
    return p


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Create dual min/max mesh plots for each listed surface (Fläche) from the wall CSV."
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
        "--force-column",
        default="n_y",
        help="Force component (default: n_y). Must match columns in the CSV.",
    )
    parser.add_argument(
        "--height-fraction",
        type=float,
        default=0.33,
        help="Fraction of wall height from the top for the min panel (default: 0.33). "
        "Max panel uses 1 minus this value.",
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
    args = parser.parse_args()

    csv_path = args.csv if args.csv is not None else _default_csv_path()
    if not csv_path.is_file():
        print(f"CSV not found: {csv_path}", file=sys.stderr)
        return 1

    fk = args.force_column.strip()
    allow_ids = set(args.surfaces)

    walls_min = load_walls_streaming(csv_path, "min", fk, allow_flaechen=allow_ids)
    walls_max = load_walls_streaming(csv_path, "max", fk, allow_flaechen=allow_ids)

    openings_by_surface = {}
    op_resolved = resolve_openings_csv_path(csv_path, args.openings_csv)
    if op_resolved is not None:
        openings_by_surface = load_openings_by_surface(op_resolved)

    out_dir = args.out_dir
    if out_dir is None:
        out_dir = csv_path.parent / f"{csv_path.stem}_surface_plots"

    paths = write_surface_list_dual_min_max_mesh_plots(
        walls_min,
        walls_max,
        args.surfaces,
        fk,
        out_dir,
        args.height_fraction,
        args.end_offset_m,
        args.min_width_for_ends_m,
        openings_by_surface=openings_by_surface or None,
    )
    for p in paths:
        print(p, file=sys.stderr)
    if not paths:
        print("No plots written.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
