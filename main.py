"""CLI: write wall-forces summary Excel from RFEM CSV + surface sets."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from wall_forces.analysis import (
    DEFAULT_OUTER_SURFACES_CSV,
    DEFAULT_SURFACE_SETS_CSV,
    export_wall_forces_excel,
)
from wall_forces.config import DEFAULT_CSV


def _default_forces_csv() -> Path:
    return DEFAULT_CSV.with_suffix(".csv")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export n_y min/max summary Excel for all surfaces in the surface-set CSV."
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
        "--output",
        type=Path,
        default=None,
        help="Output .xlsx path (default: same name as forces CSV, .xlsx extension).",
    )
    parser.add_argument(
        "--height-fraction",
        type=float,
        default=0.33,
        help="Height from top for min n_y slice (default 0.33 = 33%%).",
    )
    parser.add_argument(
        "--end-offset-m",
        type=float,
        default=1.0,
        help="End offset along wall width [m] for wide walls.",
    )
    parser.add_argument(
        "--min-width-for-ends-m",
        type=float,
        default=3.0,
        help="Minimum wall width [m] to use end-offset probes.",
    )
    args = parser.parse_args()

    try:
        export_wall_forces_excel(
            args.csv,
            args.surface_sets_csv,
            excel_output_path=args.output,
            outer_surfaces_csv=args.outer_surfaces_csv,
            height_fraction=args.height_fraction,
            end_offset_m=args.end_offset_m,
            min_width_for_ends_m=args.min_width_for_ends_m,
        )
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
