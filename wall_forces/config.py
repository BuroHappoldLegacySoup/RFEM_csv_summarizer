"""Constants and layout tables for wall-force processing."""

from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Default CSV lives next to the project root (parent of this package).
DEFAULT_CSV = (
    Path(__file__).resolve().parent.parent
    / "Flächen ! Grundschnittgrößen in Rasterpunkten.csv"
)

XY_ROUND = 6  # key for grouping same lateral station
Z_TOL = 1e-6

# Building levels [m] (global Z). Sorted ascending (bottom slab ... top slab).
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

# Plan location [m], axis-aligned boxes (inclusive). First match wins.
_LOCATION_ZONES: List[Tuple[str, float, float, float, float]] = [
    ("Lower West", 420.0, 445.0, 64.0, 120.0),
    ("Tower", 422.0, 520.0, 13.0, 54.0),
    ("Lower East", 463.0, 600.0, 70.0, 180.0),
]

_SUMMARY_LOCATION_ORDER: Tuple[str, ...] = ("Lower West", "Tower", "Lower East")

# --- n_y min level sub-groups (critical ``final_value`` bands in kN/m) -----------------
# Each level maps to ordered bins ``(subgroup_id, lo, hi)`` with rule ``lo < value <= hi``.
# Boundaries match the original tables: e.g. G03 subgroup 1 is (-4200, 0], subgroup 6 is (-inf, -8450].

ny_min_subgroup_bins_g03: List[Tuple[int, float, float]] = [
    (1, -4200.0, 0.0),
    (2, -5400.0, -4200.0),
    (3, -6400.0, -5400.0),
    (4, -7450.0, -6400.0),
    (5, -8450.0, -7450.0),
    (6, float("-inf"), -8450.0),
]

ny_min_subgroup_bins_g02: List[Tuple[int, float, float]] = [
    (1, -4100.0, 0.0),
    (2, -5100.0, -4100.0),
    (3, -6150.0, -5100.0),
    (4, -7200.0, -6150.0),
    (5, -8200.0, -7200.0),
    (6, float("-inf"), -8200.0),
]

ny_min_subgroup_bins_g01: List[Tuple[int, float, float]] = [
    (1, -2000.0, 0.0),
    (2, -3300.0, -2000.0),
    (3, -4700.0, -3300.0),
    (4, -6300.0, -4700.0),
    (5, -7700.0, -6300.0),
    (6, float("-inf"), -7700.0),
]

ny_min_subgroup_bins_g0: List[Tuple[int, float, float]] = [
    (1, -3800.0, 0.0),
    (2, -5400.0, -3800.0),
    (3, -6400.0, -5400.0),
    (4, -7400.0, -6400.0),
    (5, -8450.0, -7400.0),
    (6, float("-inf"), -8450.0),
]

ny_min_subgroup_bins_g1_g6: List[Tuple[int, float, float]] = [
    (1, -3950.0, 0.0),
    (2, -5500.0, -3950.0),
    (3, -6400.0, -5500.0),
    (4, -7400.0, -6400.0),
    (5, -8450.0, -7400.0),
    (6, float("-inf"), -8450.0),
]

ny_min_subgroup_bins_g7: List[Tuple[int, float, float]] = [
    (1, -2300.0, 0.0),
    (2, -3800.0, -2300.0),
    (3, -5400.0, -3800.0),
    (4, -7050.0, -5400.0),
    (5, -8450.0, -7050.0),
    (6, float("-inf"), -8450.0),
]

ny_min_subgroup_bins_g8_g9: List[Tuple[int, float, float]] = [
    (1, -4500.0, 0.0),
    (2, -5500.0, -4500.0),
    (3, -6400.0, -5500.0),
    (4, -7400.0, -6400.0),
    (5, -8450.0, -7400.0),
    (6, float("-inf"), -8450.0),
]

ny_min_subgroup_bins_g10: List[Tuple[int, float, float]] = [
    (1, -1800.0, 0.0),
    (2, -2900.0, -1800.0),
    (3, -4350.0, -2900.0),
    (4, -6000.0, -4350.0),
    (5, -7550.0, -6000.0),
    (6, float("-inf"), -7550.0),
]

NY_MIN_SUBGROUP_BINS_BY_LEVEL: Dict[str, List[Tuple[int, float, float]]] = {}
for _lvl in ("G03",):
    NY_MIN_SUBGROUP_BINS_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g03
for _lvl in ("G02",):
    NY_MIN_SUBGROUP_BINS_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g02
for _lvl in ("G01",):
    NY_MIN_SUBGROUP_BINS_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g01
for _lvl in ("G0",):
    NY_MIN_SUBGROUP_BINS_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g0
for _lvl in ("G1", "G2", "G3", "G4", "G5", "G6"):
    NY_MIN_SUBGROUP_BINS_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g1_g6
for _lvl in ("G7",):
    NY_MIN_SUBGROUP_BINS_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g7
for _lvl in ("G8", "G9"):
    NY_MIN_SUBGROUP_BINS_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g8_g9
for _lvl in ("G10",):
    NY_MIN_SUBGROUP_BINS_BY_LEVEL[_lvl] = ny_min_subgroup_bins_g10


def format_n_y_min_subgroup_heading(level: str, subgroup_id: int) -> str:
    """Human-readable band label for summary output (uses half-open bounds ``lo < n_y ≤ hi``)."""
    bins = NY_MIN_SUBGROUP_BINS_BY_LEVEL.get(level)
    if not bins:
        return f"Subgroup {subgroup_id}"
    for sid, lo, hi in bins:
        if sid != subgroup_id:
            continue
        lo_s = "-inf" if lo == float("-inf") else f"{lo:g}"
        return f"Subgroup {subgroup_id} ({lo_s} < n_y,min <= {hi:g} kN/m)"
    return f"Subgroup {subgroup_id}"


def subgroup_index_for_n_y_min(level: str, value: float) -> Optional[int]:
    """
    Map a critical ``n_y`` **min** ``final_value`` [kN/m] to a subgroup index for ``level``, or
    ``None`` if that storey has no band table (or the value falls outside all bands).
    """
    bins = NY_MIN_SUBGROUP_BINS_BY_LEVEL.get(level)
    if not bins:
        return None
    for sg_id, lo, hi in bins:
        if lo < value <= hi:
            return sg_id
    if value > 0.0:
        return 1
    return None
