"""Grouped text summary output."""

from __future__ import annotations

import statistics
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, TextIO, Tuple

from wall_forces.classification import level_elevation_for_sort
from wall_forces.config import (
    NY_MIN_SUBGROUP_BINS_BY_LEVEL,
    _SUMMARY_LOCATION_ORDER,
    format_n_y_min_subgroup_heading,
    subgroup_index_for_n_y_min,
)
from wall_forces.models import WallSummary


def write_grouped_summary(
    out: TextIO,
    summaries: List[WallSummary],
    fk: str,
    vt: str,
    source_csv: Path,
    height_fraction: float,
    end_offset_m: float,
    min_width_for_ends_m: float,
    walls_allowlist_path: Optional[Path] = None,
    walls_allowlist_count: Optional[int] = None,
) -> None:
    """Write summary grouped by plan location then building level."""
    out.write("Wall forces summary\n")
    out.write(f"Source: {source_csv}\n")
    if walls_allowlist_path is not None and walls_allowlist_count is not None:
        out.write(
            f"Wall allowlist: {walls_allowlist_path} ({walls_allowlist_count} Fläche numbers)\n"
        )
    out.write(
        f"Force column: {fk}, row type: {vt}, height from top: {height_fraction * 100:.2f}%\n"
    )
    out.write(
        f"End offset: {end_offset_m} m (only if width >= {min_width_for_ends_m} m)\n"
    )
    out.write(
        "Walls with plan location 'Unclassified' were skipped (no contribution to summary).\n\n"
    )

    out.write("========== Summary by location and level ==========\n")
    if not summaries:
        out.write("No walls with a computed final value.\n")
        return

    by_key: Dict[Tuple[str, str], List[WallSummary]] = defaultdict(list)
    for s in summaries:
        by_key[(s.location, s.level)].append(s)

    crit_word = "Lowest" if vt == "min" else "Highest"
    crit_pick = min if vt == "min" else max
    use_ny_min_subgroups = fk.strip().lower() == "n_y" and vt == "min"

    if use_ny_min_subgroups:
        out.write(
            f"Within each location, level, and n_y min band subgroup: critical wall = Fläche with "
            f"{crit_word.lower()} final {fk} in that band; average and median use all final {fk} "
            f"values in that band. Storeys without a band table are summarized as a single block "
            f"per level (same as non–n_y-min runs).\n\n"
        )
    else:
        out.write(
            f"Within each location and level: critical wall = Fläche with {crit_word.lower()} "
            f"final {fk}; average and median use all final {fk} values in that subgroup.\n\n"
        )

    present: Set[str] = {s.location for s in summaries}
    loc_order = [x for x in _SUMMARY_LOCATION_ORDER if x in present]
    loc_order.extend(sorted(present - set(loc_order)))

    def write_level_or_subgroup_block(
        label_lines: List[str],
        group: List[WallSummary],
        *,
        list_all_surfaces: bool = False,
    ) -> None:
        vals = [w.final_value for w in group]
        wall_crit = crit_pick(group, key=lambda w: w.final_value)
        for line in label_lines:
            out.write(line)
        if list_all_surfaces:
            fl_nums = ", ".join(str(x) for x in sorted({w.flaeche for w in group}))
            out.write(f"    Surfaces (Fläche): {fl_nums}\n")
        out.write(
            f"    Critical (Fläche {wall_crit.flaeche}): {wall_crit.final_value:.6g}\n"
        )
        out.write(
            f"      Wall height (global Z span): {wall_crit.wall_height_m:.6g} m  "
            f"(Z_min={wall_crit.z_min:.6g} m, Z_max={wall_crit.z_max:.6g} m)\n"
        )
        out.write(
            f"      Plan width (arc along base polyline): {wall_crit.width:.6g} m  |  "
            f"Target Z for forces: {wall_crit.z_target:.6g} m\n"
        )
        out.write(f"      Where final {fk} comes from: {wall_crit.value_source}\n")
        out.write(f"    Average: {statistics.mean(vals):.6g}\n")
        out.write(f"    Median:  {statistics.median(vals):.6g}\n")

    for loc in loc_order:
        levels_here = sorted(
            {lvl for (lo, lvl) in by_key if lo == loc},
            key=level_elevation_for_sort,
            reverse=True,
        )
        if not levels_here:
            continue
        out.write(f"--- {loc} ---\n")
        for level in levels_here:
            walls_here = by_key[(loc, level)]
            if (
                use_ny_min_subgroups
                and level in NY_MIN_SUBGROUP_BINS_BY_LEVEL
            ):
                by_sg: Dict[Optional[int], List[WallSummary]] = defaultdict(list)
                for w in walls_here:
                    sg = subgroup_index_for_n_y_min(level, w.final_value)
                    by_sg[sg].append(w)

                ordered_sg = sorted(
                    (k for k in by_sg.keys() if k is not None),
                    key=int,
                )
                for sg_key in ordered_sg:
                    group = by_sg[sg_key]
                    title = format_n_y_min_subgroup_heading(level, sg_key)
                    write_level_or_subgroup_block(
                        [
                            f"  Level {level} — {title}\n",
                        ],
                        group,
                        list_all_surfaces=True,
                    )
                if None in by_sg:
                    group = by_sg[None]
                    write_level_or_subgroup_block(
                        [
                            f"  Level {level} — not assigned to a band\n",
                        ],
                        group,
                        list_all_surfaces=True,
                    )
                continue

            group = walls_here
            write_level_or_subgroup_block(
                [f"  Level {level}  ({len(group)} wall(s))\n"],
                group,
            )
        out.write("\n")
