"""Datatypes for CSV rows and aggregated wall summaries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

# Four corner points (global XYZ) for one opening quad on a wall surface (CSV P1..P4).
OpeningQuad3D = Tuple[
    Tuple[float, float, float],
    Tuple[float, float, float],
    Tuple[float, float, float],
    Tuple[float, float, float],
]


@dataclass
class WallSummary:
    flaeche: int
    location: str
    level: str
    final_value: float
    z_target: float
    width: float
    wall_height_m: float
    z_min: float
    z_max: float
    value_source: str  # where final_value was taken from (start / end / interior / narrow wall rule)


@dataclass(slots=True)
class WallRow:
    """One CSV row for the selected force case (max/min) and force column only — minimal memory."""

    punkt: int
    x: float
    y: float
    z: float
    value: float
