"""CLI project constants and layout tables for wall-force processing.

Hard-coded building levels, n_y subgroup bands, reinforcement, and thickness
tables live here for command-line scripts only. The desktop app builds the same
concepts from the Inputs / Grouping tabs and must not import this module.
"""

from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

# Default CSV lives next to the project root (parent of this package).
DEFAULT_CSV = (
    Path(__file__).resolve().parent.parent
    / "RC15 ! Surfaces ! Basic Internal Forces in Grid Points"
)

# Re-export geometry tolerances for CLI scripts that historically imported them here.
from wall_forces.geometry import XY_ROUND, Z_TOL  # noqa: E402

# Building levels [m] (global Z). Sorted ascending (bottom slab ... top slab).
# CLI-only project table — the GUI builds its own levels from the Inputs tab.
_BUILDING_LEVELS_ASC: List[Tuple[str, float]] = [
    ("G11Z", -58.70),
    ("G11", -57.45),
    ("G10Z", -55.80),
    ("G10", -51.90),
    ("G9", -47.30),
    ("G8", -42.94),
    ("G7", -39.50),
    ("G6", -32.25),
    ("G5", -27.25),
    ("G4", -22.25),
    ("G3", -17.25),
    ("G2", -12.25),
    ("G1", -7.15),
    ("G0", -0.75),
    ("G01", 5.78),
    ("G02", 8.28),
    ("G03", 11.88),
]


def cli_building_levels() -> List[Tuple[str, float]]:
    """Return a copy of the CLI project building-level table.

    Used by CLI scripts and Excel/summary writers. The GUI must not call this;
    it builds levels from the Inputs tab instead.

    :returns: ``(name, slab_z)`` pairs sorted ascending by elevation.
    """
    return list(_BUILDING_LEVELS_ASC)


# --- n_y min level sub-groups (critical ``final_value`` bands in kN/m) -----------------
# Each level maps to ordered bins ``(subgroup_id, lo, hi)`` with rule ``lo < value <= hi``.
# Boundaries match the original tables: e.g. G03 subgroup 1 is (-4200, 0], subgroup 6 is (-inf, -8450].

g03_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g03_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}
g02_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g02_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}
g01_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g01_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}
g0_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g0_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}
g1_g6_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g1_g6_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}
g7_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g7_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}
g8_g9_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g8_g9_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}
g10_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g10_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}
g10z_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g10z_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}
g11_inner_reinf = {1 : '⌀16/15', 2 : '⌀18/15', 3 : '⌀18/15', 4 : '⌀20/15', 5 : '-'}
g11_inner_wall_thickness = {1 : 30, 2 : 35, 3 : 40, 4 : 45, 5 : '-'}


g03_outer_reinf = {1 : '⌀26/15', 2 : '⌀26/15', 3 : '⌀30/15', 4 : '⌀30/15', 5 : '⌀34/15', 6 : '-'}
g03_outer_wall_thickness = {1 : 40, 2 : 45, 3 : 50, 4 : 55, 5 : 60, 6 : '-'}
g02_outer_reinf = {1 : '⌀26/15', 2 : '⌀26/15', 3 : '⌀30/15', 4 : '⌀30/15', 5 : '⌀34/15', 6 : '-'}
g02_outer_wall_thickness = {1 : 40, 2 : 45, 3 : 50, 4 : 55, 5 : 60, 6 : '-'}
g01_outer_reinf = {1 : '⌀26/15', 2 : '⌀30/15', 3 : '⌀30/15', 4 : '⌀30/15', 5 : '⌀34/15', 6 : '-'}
g01_outer_wall_thickness = {1 : 40, 2 : 45, 3 : 50, 4 : 55, 5 : 60, 6 : '-'}
# for g0, g1_g6, g7, g8_g9, g10, g10z, g11, the outer reinforcement and wall thickness are the same as the inner reinforcement and wall thickness




ny_min_subgroup_bins_g03_inner: List[Tuple[int, float, float]] = [
    (1, -5300.0, 0),
    (2, -6450.0, -5300),
    (3, -7500.0, -6450),
    (4, -8500.0, -7500),
    (5, float("-inf"), -8500),
]



ny_min_subgroup_bins_g02_inner: List[Tuple[int, float, float]] = [
    (1, -5300.0, 0),
    (2, -6450.0, -5300),
    (3, -7500.0, -6450),
    (4, -8500.0, -7500),
    (5, float("-inf"), -8500),
]

ny_min_subgroup_bins_g01_inner: List[Tuple[int, float, float]] = [
    (1, -3500.0, 0),
    (2, -5150.0, -3500),
    (3, -6450.0, -5150),
    (4, -8000.0, -6450),
    (5, float("-inf"), -8000),

]

ny_min_subgroup_bins_g0_inner: List[Tuple[int, float, float]] = [
    (1, -3500.0, 0),
    (2, -5150.0, -3500),
    (3, -6450.0, -5150),
    (4, -8000.0, -6450),
    (5, float("-inf"), -8000),
]

ny_min_subgroup_bins_g1_g6_inner: List[Tuple[int, float, float]] = [
    (1, -4250.0, 0),
    (2, -5800.0, -4250),
    (3, -6950.0, -5800),
    (4, -8500.0, -6950),
    (5, float("-inf"), -8500),

]

ny_min_subgroup_bins_g7_inner: List[Tuple[int, float, float]] = [
    (1, -5300.0, 0),
    (2, -6450.0, -5300),
    (3, -7500.0, -6450),
    (4, -8500.0, -7500),
    (5, float("-inf"), -8500)
]

ny_min_subgroup_bins_g8_g9_inner: List[Tuple[int, float, float]] = [
    (1, -4900.0, 0),
    (2, -6450.0, -4900),
    (3, -7500.0, -6450),
    (4, -8900.0, -7500),
    (5, float("-inf"), -8900),
]

ny_min_subgroup_bins_g10_inner: List[Tuple[int, float, float]] = [
    (1, -4250.0, 0),
    (2, -5800.0, -4250),
    (3, -6950.0, -5800),
    (4, -8500.0, -6950),
    (5, float("-inf"), -8500),
]

ny_min_subgroup_bins_g10z_inner: List[Tuple[int, float, float]] = [
    (1, -5300.0, 0),
    (2, -6450.0, -5300),
    (3, -7500.0, -6450),
    (4, -8500.0, -7500),
    (5, float("-inf"), -8500)
]

ny_min_subgroup_bins_g11_inner: List[Tuple[int, float, float]] = [
    (1, -5300.0, 0),
    (2, -6450.0, -5300),
    (3, -7500.0, -6450),
    (4, -8500.0, -7500),
    (5, float("-inf"), -8500)

]


ny_min_subgroup_bins_g03_outer: List[Tuple[int, float, float]] = [
    (1, -3900.0, 0),
    (2, -5700.0, -3900),
    (3, -7750.0, -5700),
    (4, -9000.0, -7750),
    (5, -10300.0, -9000),
    (6, float("-inf"), -10300),
]

ny_min_subgroup_bins_g02_outer: List[Tuple[int, float, float]] = [
    (1, -9000.0, 0),
    (2, -10300.0, -9000),
    (3, -11600.0, -10300),
    (4, -12900.0, -11600),
    (5, -14150.0, -12900),
    (6, float("-inf"), -14150),
]

ny_min_subgroup_bins_g01_outer: List[Tuple[int, float, float]] = [
    (1, -4150.0, 0),
    (2, -5400.0, -4150),
    (3, -7100.0, -5400),
    (4, -8400.0, -7100),
    (5, -10300.0, -8400),
    (6, float("-inf"), -10300),
]

NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL: Dict[str, List[Tuple[int, float, float]]] = {}
NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL: Dict[str, List[Tuple[int, float, float]]] = {}

for _lvl in ("G03",):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g03_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g03_outer
for _lvl in ("G02",):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g02_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g02_outer
for _lvl in ("G01",):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g01_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g01_outer
for _lvl in ("G0",):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g0_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g0_inner
for _lvl in ("G1", "G2", "G3", "G4", "G5", "G6"):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g1_g6_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g1_g6_inner
for _lvl in ("G7",):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g7_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g7_inner
for _lvl in ("G8", "G9"):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g8_g9_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g8_g9_inner
for _lvl in ("G10",):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g10_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g10_inner
for _lvl in ("G10Z",):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g10z_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g10z_inner
for _lvl in ("G11",):
    NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g11_inner
    NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g11_inner

SubgroupSpec = Union[str, int]

NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL: Dict[str, Dict[int, str]] = {}
NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL: Dict[str, Dict[int, str]] = {}
NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL: Dict[str, Dict[int, SubgroupSpec]] = {}
NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL: Dict[str, Dict[int, SubgroupSpec]] = {}

for _lvl in ("G03",):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g03_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g03_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g03_outer_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g03_outer_wall_thickness
for _lvl in ("G02",):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g02_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g02_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g02_outer_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g02_outer_wall_thickness
for _lvl in ("G01",):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g01_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g01_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g01_outer_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g01_outer_wall_thickness
for _lvl in ("G0",):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g0_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g0_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g0_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g0_inner_wall_thickness
for _lvl in ("G1", "G2", "G3", "G4", "G5", "G6"):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g1_g6_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g1_g6_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g1_g6_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g1_g6_inner_wall_thickness
for _lvl in ("G7",):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g7_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g7_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g7_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g7_inner_wall_thickness
for _lvl in ("G8", "G9"):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g8_g9_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g8_g9_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g8_g9_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g8_g9_inner_wall_thickness
for _lvl in ("G10",):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g10_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g10_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g10_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g10_inner_wall_thickness
for _lvl in ("G10Z",):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g10z_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g10z_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g10z_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g10z_inner_wall_thickness
for _lvl in ("G11",):
    NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL[_lvl] = g11_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL[_lvl] = g11_inner_wall_thickness
    NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL[_lvl] = g11_inner_reinf
    NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL[_lvl] = g11_inner_wall_thickness

# Backward-compatible alias (inner-wall tables only).
NY_MIN_SUBGROUP_BINS_BY_LEVEL = NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL


def _ny_min_subgroup_bins_for(
    level: str, inner_outer: str
) -> Optional[List[Tuple[int, float, float]]]:
    """Resolve band table for ``level`` and ``Inner``/``Outer`` (or German labels)."""
    if inner_outer in ("Inner", "Innenwand"):
        return NY_MIN_SUBGROUP_BINS_INNER_BY_LEVEL.get(level)
    if inner_outer in ("Outer", "Außenwand"):
        return NY_MIN_SUBGROUP_BINS_OUTER_BY_LEVEL.get(level)
    return None


def _ny_min_subgroup_reinf_for(
    level: str, inner_outer: str
) -> Optional[Dict[int, str]]:
    if inner_outer in ("Inner", "Innenwand"):
        return NY_MIN_SUBGROUP_REINF_INNER_BY_LEVEL.get(level)
    if inner_outer in ("Outer", "Außenwand"):
        return NY_MIN_SUBGROUP_REINF_OUTER_BY_LEVEL.get(level)
    return None


def _ny_min_subgroup_thickness_for(
    level: str, inner_outer: str
) -> Optional[Dict[int, SubgroupSpec]]:
    if inner_outer in ("Inner", "Innenwand"):
        return NY_MIN_SUBGROUP_THICKNESS_INNER_BY_LEVEL.get(level)
    if inner_outer in ("Outer", "Außenwand"):
        return NY_MIN_SUBGROUP_THICKNESS_OUTER_BY_LEVEL.get(level)
    return None


def grundbewehrung_for_subgroup(
    level: str, subgroup_id: Optional[int], inner_outer: str
) -> str:
    """Base reinforcement label for a wall subgroup, or ``""`` if unassigned."""
    if subgroup_id is None:
        return ""
    table = _ny_min_subgroup_reinf_for(level, inner_outer)
    if not table:
        return ""
    return table.get(subgroup_id, "")


def wandstaerke_cm_for_subgroup(
    level: str, subgroup_id: Optional[int], inner_outer: str
) -> SubgroupSpec:
    """Wall thickness [cm] for a wall subgroup, or ``""`` if unassigned."""
    if subgroup_id is None:
        return ""
    table = _ny_min_subgroup_thickness_for(level, inner_outer)
    if not table:
        return ""
    return table.get(subgroup_id, "")


def format_n_y_min_subgroup_heading(
    level: str, subgroup_id: int, inner_outer: str = "Inner"
) -> str:
    """Human-readable band label for summary output (uses half-open bounds ``lo < n_y ≤ hi``)."""
    bins = _ny_min_subgroup_bins_for(level, inner_outer)
    if not bins:
        return f"Subgroup {subgroup_id}"
    for sid, lo, hi in bins:
        if sid != subgroup_id:
            continue
        lo_s = "-inf" if lo == float("-inf") else f"{lo:g}"
        return f"Subgroup {subgroup_id} ({lo_s} < n_y,min <= {hi:g} kN/m)"
    return f"Subgroup {subgroup_id}"


def subgroup_index_for_n_y_min(
    level: str, value: float, inner_outer: str = "Inner"
) -> Optional[int]:
    """
    Map a critical ``n_y`` **min** ``final_value`` [kN/m] to a subgroup index for ``level``
    and wall role (inner vs outer), or ``None`` if that combination has no band table (or the
    value falls outside all bands).
    """
    bins = _ny_min_subgroup_bins_for(level, inner_outer)
    if not bins:
        return None
    for sg_id, lo, hi in bins:
        if lo < value <= hi:
            return sg_id
    if value > 0.0:
        return 1
    return None
