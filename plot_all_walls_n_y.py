"""n_y force mesh plots for every wall in the surface-set CSV.

Output layout::

    <out-dir>/<Location>/<Floor>/Wand Position <A> - Fläche <B>_geometry.png
    <out-dir>/<Location>/<Floor>/Wand Position <A> - Fläche <B>_n_y_min.png

``A`` is the surface-set number; ``B`` is the Fläche number.

Example::

    python plot_all_walls_n_y.py

    python plot_all_walls_n_y.py --location "Tower" --set-number 05

    python plot_all_walls_n_y.py --critical-only
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from location_maker import (
    SurfaceMeta,
    all_location_set_pairs,
    build_surface_lookup,
    load_final_data,
)
from wall_forces.config import DEFAULT_CSV, cli_building_levels, subgroup_index_for_n_y_min
from wall_forces.csv_io import load_walls_streaming
from wall_forces.openings import load_openings_by_surface, resolve_openings_csv_path
from wall_forces.summary_compute import build_wall_summary_for_surface
from wall_forces.surface_set_plotting import (
    DEFAULT_OUTER_SURFACES_CSV,
    DEFAULT_SURFACE_SETS_CSV,
    TRIAL_CASES,
    compute_shared_mesh_scale,
    force_mesh_use_absolute,
    parse_force_mesh_spec,
    plot_listed_surfaces,
    safe_filename_part,
    surfaces_for_set,
)


def _default_csv_path() -> Path:
    return DEFAULT_CSV.with_suffix(".csv")


def _safe_plot_stem(set_number: str, flaeche: int) -> str:
    """``Wand Position A - Fläche B`` with only invalid path characters removed."""
    name = f"Wand Position {set_number} - Fläche {flaeche}"
    return re.sub(r'[<>:"/\\|?*]', "_", name)


def _output_dir_for_floor(root: Path, location: str, level: str) -> Path:
    return root / safe_filename_part(location) / safe_filename_part(level)


def _role_for_surface(
    final_data: Dict[str, Dict[str, Dict[str, List[int]]]],
    location: str,
    set_number: str,
    flaeche: int,
) -> str:
    for fl, role in surfaces_for_set(final_data[location][set_number]):
        if fl == flaeche:
            return role
    return "inner"


def group_surfaces_by_floor(
    final_data: Dict[str, Dict[str, Dict[str, List[int]]]],
    walls_min: Dict[int, list],
    *,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    openings_by_surface: Optional[Dict] = None,
    cases: Optional[List[Tuple[str, str]]] = None,
) -> Dict[Tuple[str, str], List[Tuple[str, int]]]:
    """
    Map each (location, floor) folder to ``(set_number, flaeche)`` pairs.

    Floor comes from the min-case wall summary at ``height_fraction``.
    """
    openings = openings_by_surface or {}
    by_floor: Dict[Tuple[str, str], List[Tuple[str, int]]] = defaultdict(list)

    pairs = cases if cases is not None else all_location_set_pairs(final_data)

    for location, set_number in pairs:
        if location not in final_data or set_number not in final_data[location]:
            continue
        for flaeche, _role in surfaces_for_set(final_data[location][set_number]):
            w_min = walls_min.get(flaeche)
            if not w_min:
                print(
                    f"Skipping Fläche {flaeche} ({location} / {set_number}): "
                    "no min CSV rows.",
                    file=sys.stderr,
                )
                continue
            sm_min = build_wall_summary_for_surface(
                flaeche,
                w_min,
                "min",
                height_fraction,
                end_offset_m,
                min_width_for_ends_m,
                openings.get(flaeche, []),
                plan_location=location,
                building_levels=cli_building_levels(),
            )
            if sm_min is None:
                print(
                    f"Skipping Fläche {flaeche} ({location} / {set_number}): "
                    "could not classify level.",
                    file=sys.stderr,
                )
                continue
            by_floor[(location, sm_min.level)].append((set_number, flaeche))

    return dict(by_floor)


def critical_surfaces_by_subgroup(
    final_data: Dict[str, Dict[str, Dict[str, List[int]]]],
    walls_min: Dict[int, list],
    surface_lookup: Dict[int, SurfaceMeta],
    *,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    openings_by_surface: Optional[Dict] = None,
    cases: Optional[List[Tuple[str, str]]] = None,
) -> Set[int]:
    """
    Fläche numbers that govern each (location, level, inner/outer, n_y min subgroup) band.

    Critical = lowest min n_y at ``height_fraction`` (same rule as the Excel export).
    """
    openings = openings_by_surface or {}
    by_group: Dict[Tuple[str, str, str, int], List[Tuple[int, float]]] = defaultdict(list)

    pairs = cases if cases is not None else all_location_set_pairs(final_data)

    for location, set_number in pairs:
        if location not in final_data or set_number not in final_data[location]:
            continue
        for flaeche, _role in surfaces_for_set(final_data[location][set_number]):
            meta = surface_lookup.get(flaeche)
            if meta is None:
                continue
            w_min = walls_min.get(flaeche)
            if not w_min:
                continue
            sm_min = build_wall_summary_for_surface(
                flaeche,
                w_min,
                "min",
                height_fraction,
                end_offset_m,
                min_width_for_ends_m,
                openings.get(flaeche, []),
                plan_location=location,
                building_levels=cli_building_levels(),
            )
            if sm_min is None:
                continue
            sub_group = subgroup_index_for_n_y_min(
                sm_min.level, sm_min.final_value, meta.inner_outer
            )
            if sub_group is None:
                continue
            key = (location, sm_min.level, meta.inner_outer, int(sub_group))
            by_group[key].append((flaeche, sm_min.final_value))

    critical: Set[int] = set()
    for group in by_group.values():
        fl, _ = min(group, key=lambda item: (item[1], item[0]))
        critical.add(fl)
    return critical


def plot_all_walls_n_y(
    final_data: Dict[str, Dict[str, Dict[str, List[int]]]],
    csv_path: Path,
    out_root: Path,
    *,
    height_fraction: float = 0.33,
    end_offset_m: float = 1.0,
    min_width_for_ends_m: float = 3.0,
    openings_csv: Path | None = None,
    geometry_dir: Path | None = None,
    force_mesh: str = "n_y_min",
    mesh_vmin: float | None = None,
    mesh_vmax: float | None = None,
    mesh_use_absolute: bool | None = None,
    cases: Optional[List[Tuple[str, str]]] = None,
    critical_only: bool = False,
) -> List[Path]:
    """Write geometry and force-mesh PNGs per wall under Location / Floor."""
    lookup = build_surface_lookup(final_data)
    if cases is not None:
        case_surfaces: Set[int] = set()
        for location, set_number in cases:
            if location not in final_data or set_number not in final_data[location]:
                continue
            for fl, _role in surfaces_for_set(final_data[location][set_number]):
                case_surfaces.add(fl)
        surface_ids = sorted(case_surfaces)
    else:
        surface_ids = sorted(lookup.keys())

    if not surface_ids:
        return []

    fk, vt = parse_force_mesh_spec(force_mesh)
    walls_min = load_walls_streaming(csv_path, "min", fk, allow_flaechen=set(surface_ids))

    openings_by_surface = {}
    op_resolved = resolve_openings_csv_path(csv_path, openings_csv)
    if op_resolved is not None:
        openings_by_surface = load_openings_by_surface(op_resolved)

    grouped = group_surfaces_by_floor(
        final_data,
        walls_min,
        height_fraction=height_fraction,
        end_offset_m=end_offset_m,
        min_width_for_ends_m=min_width_for_ends_m,
        openings_by_surface=openings_by_surface or None,
        cases=cases,
    )

    if critical_only:
        critical_ids = critical_surfaces_by_subgroup(
            final_data,
            walls_min,
            lookup,
            height_fraction=height_fraction,
            end_offset_m=end_offset_m,
            min_width_for_ends_m=min_width_for_ends_m,
            openings_by_surface=openings_by_surface or None,
            cases=cases,
        )
        grouped = {
            key: [(set_num, fl) for set_num, fl in entries if fl in critical_ids]
            for key, entries in grouped.items()
        }
        grouped = {key: entries for key, entries in grouped.items() if entries}

    written: List[Path] = []
    for location, level in sorted(grouped, key=lambda k: tuple(s.lower() for s in k)):
        entries = sorted(grouped[(location, level)], key=lambda e: (e[0], e[1]))
        surfaces = [
            (
                fl,
                _role_for_surface(final_data, location, set_number, fl),
            )
            for set_number, fl in entries
        ]
        stems = {
            fl: _safe_plot_stem(set_number, fl)
            for set_number, fl in entries
        }
        target_dir = _output_dir_for_floor(out_root, location, level)
        paths = plot_listed_surfaces(
            surfaces,
            csv_path,
            target_dir,
            height_fraction_min=height_fraction,
            end_offset_m=end_offset_m,
            min_width_for_ends_m=min_width_for_ends_m,
            openings_csv=openings_csv,
            geometry_dir=geometry_dir,
            force_mesh=force_mesh,
            mesh_vmin=mesh_vmin,
            mesh_vmax=mesh_vmax,
            mesh_use_absolute=mesh_use_absolute,
            output_stem_by_surface=stems,
            building_levels=cli_building_levels(),
        )
        written.extend(paths)

    return written


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Plot geometry and force meshes for all walls in the surface-set CSV. "
            "Output: <out-dir>/<Location>/<Floor>/Wand Position <set> - Fläche <surface>_*.png"
        )
    )
    parser.add_argument(
        "--location",
        help="Plot one surface set only (use with --set-number).",
    )
    parser.add_argument(
        "--set-number",
        help="Surface-set Wandansicht suffix (use with --location).",
    )
    parser.add_argument(
        "--trial",
        action="store_true",
        help="Trial cases only: Ostkern 1/201, Tower/05, Tower/16.",
    )
    parser.add_argument(
        "--critical-only",
        action="store_true",
        help=(
            "Plot only the governing wall per (location, floor, inner/outer, n_y min "
            "subgroup)—lowest min n_y in each band."
        ),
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
        help="Output root. Default: <csv_stem>_all_walls_n_y_plots or _critical_n_y_plots.",
    )
    parser.add_argument(
        "--openings-csv",
        type=Path,
        default=None,
        help="Optional openings CSV; auto-resolved beside wall CSV when omitted.",
    )
    parser.add_argument(
        "--geometry-dir",
        type=Path,
        default=None,
        help="RFEM wall geometry CSV folder (Nodes/Lines/Surfaces/Openings). Default: wall_geometry/",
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
        help="Height fraction from top for probe lines (default 0.33).",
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

    final_data = load_final_data(args.surface_sets_csv, args.outer_surfaces_csv)

    if args.trial:
        cases = list(TRIAL_CASES)
    elif args.location and args.set_number:
        cases = [(args.location, args.set_number)]
    else:
        cases = None
        n_sets = sum(len(sets) for sets in final_data.values())
        scope = (
            "critical wall(s) per n_y min subgroup"
            if args.critical_only
            else "all walls"
        )
        print(
            f"Plotting {scope} from {n_sets} surface set(s) across "
            f"{len(final_data)} location(s).",
            file=sys.stderr,
        )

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
        suffix = (
            "_critical_n_y_plots" if args.critical_only else "_all_walls_n_y_plots"
        )
        out_dir = csv_path.parent / f"{csv_path.stem}{suffix}"

    paths = plot_all_walls_n_y(
        final_data,
        csv_path,
        out_dir,
        height_fraction=args.height_fraction,
        end_offset_m=args.end_offset_m,
        min_width_for_ends_m=args.min_width_for_ends_m,
        openings_csv=args.openings_csv,
        geometry_dir=args.geometry_dir,
        force_mesh=args.force_mesh,
        mesh_vmin=mesh_vmin,
        mesh_vmax=mesh_vmax,
        mesh_use_absolute=mesh_abs,
        cases=cases,
        critical_only=args.critical_only,
    )

    for p in paths:
        print(p, file=sys.stderr)

    if not paths:
        print("No plots written.", file=sys.stderr)
        return 1

    print(f"Done: {len(paths)} plot(s) written under {out_dir}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
