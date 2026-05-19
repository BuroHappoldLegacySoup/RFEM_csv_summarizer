"""Write one Excel row per wall for sorting/filtering (min at top XX%, max at top (100−XX)%)."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Set

from openpyxl import Workbook
from openpyxl.styles import Font

from wall_forces.classification import level_elevation_for_sort
from wall_forces.config import (
    NY_MIN_SUBGROUP_BINS_BY_LEVEL,
    _SUMMARY_LOCATION_ORDER,
    format_n_y_min_subgroup_heading,
    subgroup_index_for_n_y_min,
)
from wall_forces.csv_io import load_walls_streaming
from wall_forces.models import OpeningQuad3D
from wall_forces.summary_compute import build_wall_summary_for_surface


def write_all_walls_excel(
    out_xlsx: Path,
    csv_path: Path,
    fk: str,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    openings_by_surface: Dict[int, List[OpeningQuad3D]],
    allow_flaechen: Optional[Set[int]] = None,
) -> Path:
    """
    One sheet with all classified walls: primary probe uses **min** rows at ``height_fraction``
    from the top; complementary probe uses **max** rows at ``(1 - height_fraction)`` from the top.
    ``Group`` / ``sub group`` are filled only when ``fk`` is ``n_y`` and the storey has subgroup bins.
    """
    vt_min = "min"
    vt_max = "max"
    walls_min = load_walls_streaming(csv_path, vt_min, fk, allow_flaechen=allow_flaechen)
    walls_max = load_walls_streaming(csv_path, vt_max, fk, allow_flaechen=allow_flaechen)

    pct_xx = height_fraction * 100.0
    pct_comp = (1.0 - height_fraction) * 100.0
    col_min = f"min {fk} at {pct_xx:.2f}%"
    col_max = f"{fk} max at {pct_comp:.2f}%"

    fk_l = fk.strip().lower()
    use_subgroups = fk_l == "n_y"

    rows_out: List[tuple] = []
    all_ids = sorted(set(walls_min.keys()) | set(walls_max.keys()))

    for flaeche in all_ids:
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
            )
            if sm_max is not None:
                max_val = sm_max.final_value

        group_s = ""
        sub_s: Optional[int] = None
        if use_subgroups and sm_min.level in NY_MIN_SUBGROUP_BINS_BY_LEVEL:
            sub_s = subgroup_index_for_n_y_min(sm_min.level, sm_min.final_value)
            if sub_s is not None:
                group_s = format_n_y_min_subgroup_heading(sm_min.level, sub_s)

        rows_out.append(
            (
                flaeche,
                sm_min.location,
                sm_min.level,
                group_s,
                sm_min.wall_height_m,
                sub_s if sub_s is not None else "",
                sm_min.final_value,
                max_val,
            )
        )

    present_locs = {r[1] for r in rows_out}
    loc_order = [x for x in _SUMMARY_LOCATION_ORDER if x in present_locs]
    loc_order.extend(sorted(present_locs - set(loc_order)))

    def row_sort_key(t: tuple) -> tuple:
        flaeche, loc, level = t[0], t[1], t[2]
        li = loc_order.index(loc) if loc in loc_order else 999
        ze = level_elevation_for_sort(level)
        return (li, -ze, level, flaeche)

    rows_sorted = sorted(rows_out, key=row_sort_key)

    wb = Workbook()
    ws = wb.active
    ws.title = "walls"
    headers = [
        "Fläche",
        "Location",
        "Level",
        "Group",
        "Wall ht (z difference)",
        "sub group",
        col_min,
        col_max,
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for t in rows_sorted:
        fl_nr, loc, level, group_s, wall_ht, sub_sg, v_min, v_max = t
        row = [
            fl_nr,
            loc,
            level,
            group_s,
            wall_ht,
            sub_sg,
            v_min,
            v_max if v_max is not None else "",
        ]
        ws.append(row)

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_xlsx)
    return out_xlsx
