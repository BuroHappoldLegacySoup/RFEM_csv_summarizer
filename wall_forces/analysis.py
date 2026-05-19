"""Main pipeline: load CSV, compute per-wall summaries, write text and optional plots."""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from wall_forces.config import NY_MIN_SUBGROUP_BINS_BY_LEVEL, subgroup_index_for_n_y_min

from wall_forces.csv_io import load_wall_allowlist, load_walls_streaming
from wall_forces.models import OpeningQuad3D, WallRow, WallSummary
from wall_forces.openings import load_openings_by_surface, resolve_openings_csv_path
from wall_forces.plots import (
    write_critical_wall_mesh_plots,
    write_location_bar_charts,
    write_n_y_min_subgroup_dual_mesh_plots,
)
from wall_forces.summary_writer import write_grouped_summary
from wall_forces.summary_compute import build_wall_summary_for_surface
from wall_forces.excel_export import write_all_walls_excel


def resolve_wall_allowlist(
    csv_path: Path, walls_json_path: Optional[str | Path]
) -> Tuple[Optional[Path], Optional[Set[int]]]:
    """
    If ``walls_json_path`` is set, load that file (must exist).
    Else if ``<csv_stem>/walls.json`` next to the CSV exists, load it.
    Otherwise no filtering (all walls from CSV that pass row filters).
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


def analyze_walls(
    csv_path: str | Path,
    output_path: Optional[str | Path] = None,
    walls_json_path: Optional[str | Path] = None,
    force_column: str = "n_y",
    value_type: str = "min",
    height_fraction: float = 0.33,
    end_offset_m: float = 1.0,
    min_width_for_ends_m: float = 3.0,
    write_charts: bool = True,
    write_mesh_plots: bool = True,
    write_excel: bool = True,
    excel_output_path: Optional[str | Path] = None,
    openings_csv_path: Optional[str | Path] = None,
) -> Path:
    """
    :param output_path: Text file written with the summary only. Default: ``<csv_stem>_summary.txt`` next to the CSV.
    :param walls_json_path: Optional path to ``walls.json``. If omitted, ``walls.json`` beside the CSV is used when present.
        Only Fläche numbers listed in the JSON are read from the CSV; all other rows are skipped during streaming.
    :param force_column: one of m_x, m_y, m_xy, v_x, v_y, n_x, n_y, n_xy
    :param value_type: 'max' or 'min' — selects which block of rows to use
    :param height_fraction: fraction of total wall height measured from the **top** (e.g. 0.33 → 33% down from top Z)
    :param end_offset_m: distance from each end along the wall width (arc length) for the two probe points
    :param min_width_for_ends_m: only apply end/middle logic when width >= this;
        below this width, only the wall-wide highest/lowest value at the target Z is reported.
    :param write_charts: If True (default), write one bar chart PNG per plan location (Lower West, Tower,
        Lower East) next to the summary file. Requires ``matplotlib``.
    :param write_mesh_plots: If True (default), write one filled contour ``(s, Z)`` mesh PNG per **critical**
        Fläche (from the grouped summary), with target-Z line, end-offset markers when applicable, and a text
        summary panel. Requires ``matplotlib``.
        When ``force_column`` is ``n_y`` and ``value_type`` is ``min``, additional dual-panel meshes are written
        under ``<summary_stem>_plots/n_y_min_subgroups/`` as ``<loc>_<level>_subgroup_<NN>_<Fläche>.png`` (same critical wall:
        ``min`` slice at ``height_fraction`` from top and ``max`` slice at ``1 - height_fraction`` from top).
    :param write_excel: If True (default), write ``<summary_stem>.xlsx`` next to the text summary with one row
        per classified wall: Fläche (surface number), Location, Level, Group, wall height, n_y subgroup (when applicable),
        min ``fk`` at ``height_fraction`` from top, and max ``fk`` at ``(1 - height_fraction)`` from top (requires ``openpyxl``).
    :param excel_output_path: Optional path for the workbook. Default: same folder/stem as the text summary, extension ``.xlsx``.
    :param openings_csv_path: Optional path to ``openings_with_pts.csv`` (semicolon-separated: surface number,
        ``P1``..``P4`` as ``x, y, z`` per cell). If omitted, ``openings_with_pts.csv`` / ``Openings_with_pts.csv``
        next to the wall CSV is used when present. Opening quads are drawn in white on mesh plots for matching surfaces.
        For summary min/max, probes inside those openings use **force 0** (same ``(s, Z)`` projection as the mesh overlay).

    CSV is read in a **single streaming pass** (suitable for ~900k+ rows). Only the selected force column
    and max/min rows are retained per wall to limit memory. With an allowlist, rows for other Fläche numbers
    are never stored.
    """
    path = Path(csv_path)
    out_path = Path(output_path) if output_path is not None else path.with_name(path.stem + "_summary.txt")

    vt = value_type.strip().lower()
    if vt not in ("max", "min"):
        raise ValueError("value_type must be 'max' or 'min'")

    fk = force_column.strip()
    allow_path, allow_ids = resolve_wall_allowlist(path, walls_json_path)
    walls = load_walls_streaming(path, vt, fk, allow_flaechen=allow_ids)
    if not walls:
        with open(out_path, "w", encoding="utf-8", newline="\n") as out:
            out.write("Wall forces summary\n")
            out.write(f"Source: {path}\n")
            if allow_path is not None and allow_ids is not None:
                out.write(
                    f"Wall allowlist: {allow_path} ({len(allow_ids)} Fläche numbers)\n"
                )
            out.write("\n")
            if allow_ids is not None and len(allow_ids) == 0:
                out.write("Wall allowlist is empty; no walls to process.\n")
            else:
                out.write(
                    "No data rows matched the selected force column, row type, and wall filter.\n"
                )
        print(f"Empty summary written to {out_path}", file=sys.stderr)
        return out_path

    openings_by_surface: Dict[int, List[OpeningQuad3D]] = {}
    op_resolved = resolve_openings_csv_path(path, openings_csv_path)
    if op_resolved is not None:
        openings_by_surface = load_openings_by_surface(op_resolved)

    summaries: List[WallSummary] = []

    for flaeche in sorted(walls.keys()):
        wrows = walls[flaeche]
        sm = build_wall_summary_for_surface(
            flaeche,
            wrows,
            vt,
            height_fraction,
            end_offset_m,
            min_width_for_ends_m,
            openings_by_surface.get(flaeche, []),
        )
        if sm is not None:
            summaries.append(sm)

    with open(out_path, "w", encoding="utf-8", newline="\n") as out:
        write_grouped_summary(
            out,
            summaries,
            fk,
            vt,
            path,
            height_fraction,
            end_offset_m,
            min_width_for_ends_m,
            walls_allowlist_path=allow_path,
            walls_allowlist_count=len(allow_ids) if allow_ids is not None else None,
        )

    print(
        f"Summary written to {out_path} ({len(summaries)} walls in summary).",
        file=sys.stderr,
    )

    if summaries and write_excel:
        xlsx_path = (
            Path(excel_output_path)
            if excel_output_path is not None
            else out_path.with_suffix(".xlsx")
        )
        write_all_walls_excel(
            xlsx_path,
            path,
            fk,
            height_fraction,
            end_offset_m,
            min_width_for_ends_m,
            openings_by_surface,
            allow_flaechen=allow_ids,
        )
        print(f"Excel written to {xlsx_path}", file=sys.stderr)

    if summaries and write_charts:
        for chart_path in write_location_bar_charts(summaries, fk, vt, out_path):
            print(f"Chart written to {chart_path}", file=sys.stderr)
    if summaries and write_mesh_plots:
        for mesh_path in write_critical_wall_mesh_plots(
            walls,
            summaries,
            fk,
            vt,
            out_path,
            height_fraction,
            end_offset_m,
            min_width_for_ends_m,
            openings_by_surface=openings_by_surface,
        ):
            print(f"Mesh plot written to {mesh_path}", file=sys.stderr)

    if summaries and write_mesh_plots and fk.strip().lower() == "n_y" and vt == "min":
        by_sg = defaultdict(list)
        for s in summaries:
            if s.level not in NY_MIN_SUBGROUP_BINS_BY_LEVEL:
                continue
            sg = subgroup_index_for_n_y_min(s.level, s.final_value)
            if sg is None:
                continue
            by_sg[(s.location, s.level, sg)].append(s)
        need_ids = set()
        for grp in by_sg.values():
            need_ids.add(min(grp, key=lambda w: w.final_value).flaeche)
        if need_ids:
            walls_max = load_walls_streaming(path, "max", fk, allow_flaechen=need_ids)
            for mesh_path in write_n_y_min_subgroup_dual_mesh_plots(
                walls,
                walls_max,
                summaries,
                fk,
                out_path,
                height_fraction,
                end_offset_m,
                min_width_for_ends_m,
                openings_by_surface=openings_by_surface,
            ):
                print(f"Subgroup dual mesh plot written to {mesh_path}", file=sys.stderr)
    return out_path
