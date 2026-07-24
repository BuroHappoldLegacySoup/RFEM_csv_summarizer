"""Excel-only wall-force summary from RFEM CSV and surface-set metadata."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from wall_forces.csv_io import load_wall_allowlist
from wall_forces.models import OpeningQuad3D
from wall_forces.openings import load_openings_by_surface, resolve_openings_csv_path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTER_SURFACES_CSV = _PROJECT_ROOT / "OutsideSurfaces.csv"
DEFAULT_SURFACE_SETS_CSV = _PROJECT_ROOT / "Surface Sets.csv"

def resolve_wall_allowlist(
    csv_path: Path, walls_json_path: Optional[str | Path]
) -> Tuple[Optional[Path], Optional[Set[int]]]:
    """
    If ``walls_json_path`` is set, load that file (must exist).
    Else if ``<csv_stem>/walls.json`` next to the CSV exists, load it.
    Otherwise no filtering (surface-set list defines which walls are exported).
    """
    if walls_json_path is not None:
        p = Path(walls_json_path)
        if not p.is_file():
            raise FileNotFoundError(f"Wall allowlist file not found: {p}")
        return p, load_wall_allowlist(p)
    sibling = csv_path.with_name("walls.json")
    if sibling.is_file():
        return sibling, load_wall_allowlist(sibling)
    return None, None


def export_wall_forces_excel(
    csv_path: str | Path,
    surface_sets_csv: str | Path,
    *,
    excel_output_path: Optional[str | Path] = None,
    outer_surfaces_csv: Optional[str | Path] = None,
    walls_json_path: Optional[str | Path] = None,
    height_fraction: float = 0.33,
    end_offset_m: float = 1.0,
    min_width_for_ends_m: float = 3.0,
    openings_csv_path: Optional[str | Path] = None,
) -> Path:
    """
    Write the wall-forces summary workbook (one row per surface in the surface-set CSV).

    :param csv_path: RFEM grid-point forces CSV (semicolon-separated).
    :param surface_sets_csv: RFEM Surface Sets export used by ``location_maker``.
    :param excel_output_path: Output ``.xlsx`` path. Default: ``<csv_stem>.xlsx`` beside the forces CSV.
    :param outer_surfaces_csv: CSV of outer Fläche numbers. Default: ``OutsideSurfaces.csv`` in the project root.
    :param walls_json_path: Optional allowlist of Fläche numbers to restrict rows (intersected with surface sets).
    :param height_fraction: Fraction of wall height from the top for the min n_y slice (e.g. 0.33 → 33%).
    :param openings_csv_path: Optional openings CSV; probes inside openings use force 0 when present.
    """
    path = Path(csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"Forces CSV not found: {path}")

    sets_path = Path(surface_sets_csv)
    if not sets_path.is_file():
        raise FileNotFoundError(f"Surface sets CSV not found: {sets_path}")

    xlsx_path = (
        Path(excel_output_path)
        if excel_output_path is not None
        else path.with_suffix(".xlsx")
    )
    outer_path = (
        Path(outer_surfaces_csv)
        if outer_surfaces_csv is not None
        else DEFAULT_OUTER_SURFACES_CSV
    )
    if not outer_path.is_file():
        raise FileNotFoundError(f"Outer surfaces CSV not found: {outer_path}")

    _, allow_ids = resolve_wall_allowlist(path, walls_json_path)

    openings_by_surface: Dict[int, List[OpeningQuad3D]] = {}
    op_resolved = resolve_openings_csv_path(path, openings_csv_path)
    if op_resolved is not None:
        openings_by_surface = load_openings_by_surface(op_resolved)

    from wall_forces.excel_export import write_all_walls_excel

    write_all_walls_excel(
        xlsx_path,
        path,
        sets_path,
        outer_path,
        height_fraction,
        end_offset_m,
        min_width_for_ends_m,
        openings_by_surface,
        allow_flaechen=allow_ids,
    )
    print(f"Excel written to {xlsx_path}", file=sys.stderr)
    return xlsx_path
