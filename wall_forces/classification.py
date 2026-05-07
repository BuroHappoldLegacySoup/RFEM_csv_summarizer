"""Plan location and building-level classification."""

from __future__ import annotations

import math
from typing import List, Tuple

from wall_forces.config import _BUILDING_LEVELS_ASC, _LOCATION_ZONES


def classify_building_level(z: float) -> str:
    """
    Map global Z to the building level whose slab is the upper bound of the storey band:
    (elevation below, elevation of named level] e.g. 8.28 < z <= 11.88 m -> G03;
    z at/below the lowest listed slab -> bottom level; z above the top slab -> top level (G03).
    """
    lv = _BUILDING_LEVELS_ASC
    n = len(lv)
    if n == 0:
        return "unknown"
    if n == 1:
        return lv[0][0]
    if z <= lv[0][1]:
        return lv[0][0]
    for i in range(1, n):
        if z <= lv[i][1]:
            return lv[i][0]
    return lv[-1][0]


def building_level_description(z: float) -> str:
    code = classify_building_level(z)
    z_level = next((ze for name, ze in _BUILDING_LEVELS_ASC if name == code), None)
    if z_level is not None:
        return f"{code} (slab {z_level:.2f} m)"
    return code


def classify_plan_location(x: float, y: float) -> str:
    if math.isnan(x) or math.isnan(y):
        return "Unclassified"
    for name, x_lo, x_hi, y_lo, y_hi in _LOCATION_ZONES:
        if x_lo <= x <= x_hi and y_lo <= y <= y_hi:
            return name
    return "Unclassified"


def wall_centroid_xy(poly: List[Tuple[float, float]]) -> Tuple[float, float]:
    if not poly:
        return (float("nan"), float("nan"))
    n = len(poly)
    return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)


def level_elevation_for_sort(level_name: str) -> float:
    for n, z in _BUILDING_LEVELS_ASC:
        if n == level_name:
            return z
    return 0.0
