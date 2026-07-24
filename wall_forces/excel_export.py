"""Write one Excel row per wall (surface-set location, level, inner/outer, n_y min/max bands)."""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from openpyxl import Workbook
from openpyxl.styles import Font

from location_maker import build_surface_lookup, load_final_data
from wall_forces.classification import level_elevation_for_sort
from wall_forces.config import (
    cli_building_levels,
    grundbewehrung_for_subgroup,
    subgroup_index_for_n_y_min,
    wandstaerke_cm_for_subgroup,
)
from wall_forces.csv_io import load_walls_streaming
from wall_forces.models import OpeningQuad3D
from wall_forces.summary_compute import build_wall_summary_for_surface


def _round_force(v: float) -> float:
    return round(v, 1)


def _innen_aussen_label(inner_outer: str) -> str:
    """``Inner`` / ``Outer`` from ``location_maker`` → German wall role."""
    if inner_outer == "Inner":
        return "Innenwand"
    if inner_outer == "Outer":
        return "Außenwand"
    return inner_outer


def _mark_critical_in_subgroup(
    rows: List[dict],
) -> None:
    """
    Within each (location, level, inner/outer, sub group) band, the wall with the lowest
    min n_y is critical (compression-critical for n_y min at the XX% slice).
    """
    by_group: Dict[Tuple[str, str, str, int], List[dict]] = defaultdict(list)
    for row in rows:
        sg = row.get("sub_group")
        if sg is None:
            continue
        key = (row["location"], row["level"], row["inner_outer"], int(sg))
        by_group[key].append(row)

    for group in by_group.values():
        if not group:
            continue
        crit = min(group, key=lambda r: (r["min_n_y"], r["surface"]))
        crit_surface = crit["surface"]
        for row in group:
            row["critical_in_subgroup"] = row["surface"] == crit_surface


def write_all_walls_excel(
    out_xlsx: Path,
    csv_path: Path,
    surface_sets_csv: Path,
    outer_surfaces_csv: Path,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    openings_by_surface: Dict[int, List[OpeningQuad3D]],
    allow_flaechen: Optional[Set[int]] = None,
) -> Path:
    """
    One sheet with one row per surface listed in the surface-set CSV (via ``location_maker``).

    Classification hierarchy for the critical flag: location → level → inner/outer → sub group.
    """
    final_data = load_final_data(surface_sets_csv, outer_surfaces_csv)
    surface_lookup = build_surface_lookup(final_data)

    if allow_flaechen is not None:
        surface_ids = sorted(surface_lookup.keys() & allow_flaechen)
    else:
        surface_ids = sorted(surface_lookup.keys())

    vt_min = "min"
    vt_max = "max"
    fk = "n_y"
    walls_min = load_walls_streaming(
        csv_path, vt_min, fk, allow_flaechen=set(surface_ids)
    )
    walls_max = load_walls_streaming(
        csv_path, vt_max, fk, allow_flaechen=set(surface_ids)
    )

    pct_xx = height_fraction * 100.0
    pct_comp = (1.0 - height_fraction) * 100.0
    col_min = f"min n_y (value at {pct_xx:g}%)"
    col_max = f"max n_y (value at {pct_comp:g}%)"

    rows_out: List[dict] = []
    building_levels = cli_building_levels()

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
            openings_by_surface.get(flaeche, []),
            plan_location=meta.location,
            building_levels=building_levels,
        )
        if sm_min is None:
            continue

        z_span = sm_min.z_max - sm_min.z_min
        z_target_max = sm_min.z_max - (1.0 - height_fraction) * z_span

        w_hi = walls_max.get(flaeche)
        max_val: Optional[float] = None
        if w_hi:
            sm_max = build_wall_summary_for_surface(
                flaeche,
                w_hi,
                vt_max,
                height_fraction,
                end_offset_m,
                min_width_for_ends_m,
                openings_by_surface.get(flaeche, []),
                z_target_override=z_target_max,
                plan_location=meta.location,
                building_levels=building_levels,
            )
            if sm_max is not None:
                max_val = sm_max.final_value

        sub_group = subgroup_index_for_n_y_min(
            sm_min.level, sm_min.final_value, meta.inner_outer
        )
        wall_height_m = abs(sm_min.z_max - sm_min.z_min)

        rows_out.append(
            {
                "surface": flaeche,
                "location": meta.location,
                "set_number": meta.set_number,
                "level": sm_min.level,
                "inner_outer": meta.inner_outer,
                "wall_height_m": wall_height_m,
                "sub_group": sub_group,
                "grundbewehrung": grundbewehrung_for_subgroup(
                    sm_min.level, sub_group, meta.inner_outer
                ),
                "wandstaerke_cm": wandstaerke_cm_for_subgroup(
                    sm_min.level, sub_group, meta.inner_outer
                ),
                "min_n_y": sm_min.final_value,
                "max_n_y": max_val,
                "critical_in_subgroup": False,
            }
        )

    _mark_critical_in_subgroup(rows_out)

    def row_sort_key(r: dict) -> tuple:
        sg = r["sub_group"] if r["sub_group"] is not None else 999
        ze = level_elevation_for_sort(r["level"], building_levels)
        io = 0 if r["inner_outer"] in ("Inner", "Innenwand") else 1
        return (r["location"], -ze, r["level"], io, sg, r["set_number"], r["surface"])

    rows_sorted = sorted(rows_out, key=row_sort_key)

    wb = Workbook()
    ws = wb.active
    ws.title = "walls"
    headers = [
        "Flächennr.",
        "Bereich",
        "set_number",
        "Geschoss",
        "Außen/Innenwand",
        "Wandhöhe (m)",
        "Gruppe",
        "Grundbewehrung",
        "Wandstärke [cm]",
        col_min,
        col_max,
        "Maßgebend",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for r in rows_sorted:
        ws.append(
            [
                r["surface"],
                r["location"],
                r["set_number"],
                r["level"],
                _innen_aussen_label(r["inner_outer"]),
                round(r["wall_height_m"], 2),
                r["sub_group"] if r["sub_group"] is not None else "",
                r["grundbewehrung"],
                r["wandstaerke_cm"],
                _round_force(r["min_n_y"]),
                _round_force(r["max_n_y"]) if r["max_n_y"] is not None else "",
                "ja" if r["critical_in_subgroup"] else "nein",
            ]
        )

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_xlsx)
    return out_xlsx


if __name__ == "__main__":
    from wall_forces.analysis import (
        DEFAULT_OUTER_SURFACES_CSV,
        DEFAULT_SURFACE_SETS_CSV,
        export_wall_forces_excel,
    )
    from wall_forces.config import DEFAULT_CSV

    export_wall_forces_excel(
        DEFAULT_CSV.with_suffix(".csv"),
        DEFAULT_SURFACE_SETS_CSV,
        outer_surfaces_csv=DEFAULT_OUTER_SURFACES_CSV,
    )
