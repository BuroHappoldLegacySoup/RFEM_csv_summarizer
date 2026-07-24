"""Mesh plots for RFEM surface sets (location + set number from surface-set CSV).

Uses ``location_maker`` output: each set has ``inner`` and ``outer`` Fläche lists.
Every set writes two PNGs: (1) geometry with surface numbers, (2) force mesh.

Example::

    python plot_surface_set_n_y.py

    python plot_surface_set_n_y.py --location "Ostkern 1" --set-number 201

    python plot_surface_set_n_y.py --trial

    python plot_surface_set_n_y.py --single-wall-only
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from location_maker import all_location_set_pairs, load_final_data
from wall_forces.config import DEFAULT_CSV
from wall_forces.surface_set_plotting import (
    DEFAULT_OUTER_SURFACES_CSV,
    DEFAULT_SURFACE_SETS_CSV,
    TRIAL_CASES,
    compute_shared_mesh_scale,
    force_mesh_use_absolute,
    parse_force_mesh_spec,
    plot_surface_set,
    surfaces_for_set,
)


def _default_csv_path() -> Path:
    return DEFAULT_CSV.with_suffix(".csv")


def single_wall_set_pairs(
    final_data: Dict[str, Dict[str, Dict[str, List[int]]]],
) -> List[Tuple[str, str]]:
    """``(location, set_number)`` pairs where the set lists exactly one Fläche."""
    out: List[Tuple[str, str]] = []
    for location, set_number in all_location_set_pairs(final_data):
        entry = final_data[location][set_number]
        n = len(entry.get("inner", [])) + len(entry.get("outer", []))
        if n == 1:
            out.append((location, set_number))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Plot surface sets from location_maker final_data. "
            "Each set writes a geometry PNG and a force-mesh PNG."
        )
    )
    parser.add_argument(
        "--location",
        help="Plot one set only: plan location key from the surface-set CSV.",
    )
    parser.add_argument(
        "--set-number",
        help="Plot one set only: Wandansicht suffix (use with --location).",
    )
    parser.add_argument(
        "--trial",
        action="store_true",
        help=(
            "Plot trial cases only: representative sets across all plan locations "
            f"({len(TRIAL_CASES)} sets)."
        ),
    )
    parser.add_argument(
        "--single-wall-only",
        action="store_true",
        help="Plot only surface sets that contain exactly one Fläche.",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
        help=f"Wall forces CSV. Default: {_default_csv_path()}",
    )
    parser.add_argument(
        "--surface-sets-csv",
        type=Path,
        default=DEFAULT_SURFACE_SETS_CSV,
        help="Surface Sets CSV (semicolon-separated).",
    )
    parser.add_argument(
        "--outer-surfaces-csv",
        type=Path,
        default=DEFAULT_OUTER_SURFACES_CSV,
        help="OutsideSurfaces.csv listing outer-wall Fläche numbers.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output root folder. Default: <csv_stem>_surface_set_plots beside wall CSV.",
    )
    parser.add_argument(
        "--geometry-dir",
        type=Path,
        default=None,
        help="RFEM wall geometry CSV folder (Nodes/Lines/Surfaces/Openings). Default: wall_geometry/",
    )
    parser.add_argument(
        "--openings-csv",
        type=Path,
        default=None,
        help="Optional openings CSV; auto-resolved beside wall CSV when omitted.",
    )
    parser.add_argument(
        "--height-fraction",
        type=float,
        default=0.33,
        help="Height fraction from top for probe lines and critical summary (default 0.33).",
    )
    parser.add_argument(
        "--end-offset-m",
        type=float,
        default=1.0,
        help="End offset along wall width (default 1.0 m).",
    )
    parser.add_argument(
        "--min-width-for-ends-m",
        type=float,
        default=3.0,
        help="Minimum plan width for end/middle probes (default 3.0 m).",
    )
    parser.add_argument(
        "--force-mesh",
        default="n_y_min",
        help="Force mesh to plot, e.g. n_y_min (default), n_y_max, m_x_min.",
    )
    parser.add_argument(
        "--scale-percentile",
        type=float,
        default=95.0,
        help="Upper percentile for shared mesh color scale from the full CSV (default 95).",
    )
    args = parser.parse_args()

    if (args.location is None) != (args.set_number is None):
        parser.error("Provide both --location and --set-number, or neither.")

    csv_path = args.csv if args.csv is not None else _default_csv_path()
    if not csv_path.is_file():
        print(f"CSV not found: {csv_path}", file=sys.stderr)
        return 1
    if not args.surface_sets_csv.is_file():
        print(f"Surface sets CSV not found: {args.surface_sets_csv}", file=sys.stderr)
        return 1
    if not args.outer_surfaces_csv.is_file():
        print(f"Outer surfaces CSV not found: {args.outer_surfaces_csv}", file=sys.stderr)
        return 1

    if args.trial and args.single_wall_only:
        parser.error("Use either --trial or --single-wall-only, not both.")

    final_data = load_final_data(args.surface_sets_csv, args.outer_surfaces_csv)

    if args.trial:
        cases = list(TRIAL_CASES)
    elif args.single_wall_only:
        cases = single_wall_set_pairs(final_data)
        print(
            f"Plotting {len(cases)} single-wall surface set(s).",
            file=sys.stderr,
        )
    elif args.location and args.set_number:
        cases = [(args.location, args.set_number)]
    else:
        cases = all_location_set_pairs(final_data)
        print(
            f"Plotting {len(cases)} surface set(s) across "
            f"{len(final_data)} location(s).",
            file=sys.stderr,
        )

    out_dir = args.out_dir
    if out_dir is None:
        out_dir = csv_path.parent / f"{csv_path.stem}_surface_set_plots"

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
    scale_label = f"|{fk}|" if mesh_abs else fk
    print(
        f"Shared mesh scale for {scale_label} ({vt}): "
        f"[{mesh_vmin:.0f}, {mesh_vmax:.0f}] "
        f"(max = {args.scale_percentile:.0f}th percentile"
        f"{', absolute values' if mesh_abs else ''})",
        file=sys.stderr,
    )

    any_written = False
    n_ok = 0
    n_fail = 0
    for location, set_number in cases:
        if location not in final_data:
            print(
                f"{location} / {set_number}: unknown location "
                f"(available: {', '.join(sorted(final_data))})",
                file=sys.stderr,
            )
            n_fail += 1
            continue
        if set_number not in final_data[location]:
            print(
                f"{location} / {set_number}: unknown set "
                f"(available: {', '.join(sorted(final_data[location]))})",
                file=sys.stderr,
            )
            n_fail += 1
            continue

        set_entry = final_data[location][set_number]
        surfaces = surfaces_for_set(set_entry)
        if not surfaces:
            print(f"{location} / {set_number}: no surfaces listed.", file=sys.stderr)
            n_fail += 1
            continue

        try:
            from wall_forces.config import cli_building_levels

            paths = plot_surface_set(
                surfaces,
                csv_path,
                out_dir,
                title=str(set_entry.get("name") or ""),
                location=location,
                set_number=set_number,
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
        except (KeyError, ValueError) as exc:
            print(f"{location} / {set_number}: {exc}", file=sys.stderr)
            n_fail += 1
            continue
        if not paths:
            print(f"{location} / {set_number}: no plots written.", file=sys.stderr)
            n_fail += 1
            continue
        n_ok += 1
        for p in paths:
            print(p, file=sys.stderr)
            any_written = True

    print(
        f"Done: {n_ok} set(s) plotted, {n_fail} skipped or failed.",
        file=sys.stderr,
    )
    if not any_written:
        print("No plots written.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
