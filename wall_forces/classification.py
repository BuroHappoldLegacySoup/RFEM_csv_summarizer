"""Plan location and building-level classification.

Level tables are caller-supplied. The GUI passes Inputs-tab levels; CLI scripts
pass the project table from :mod:`wall_forces.config`. This module does not
import config.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

BuildingLevels = Sequence[Tuple[str, float]]


def _levels_asc(levels: Optional[BuildingLevels] = None) -> List[Tuple[str, float]]:
    """Return building levels sorted by elevation ascending.

    :param levels: Optional ``(name, slab_z)`` pairs.
    :returns: Sorted level list (empty when none provided).
    """
    if not levels:
        return []
    return sorted(
        [(str(name).strip(), float(z)) for name, z in levels if str(name).strip()],
        key=lambda item: item[1],
    )


def classify_building_level(
    z: float,
    levels: Optional[BuildingLevels] = None,
) -> str:
    """
    Map global Z to the building level whose slab is the upper bound of the storey band:
    (elevation below, elevation of named level] e.g. 8.28 < z <= 11.88 m -> G03;
    z at/below the lowest listed slab -> bottom level; z above the top slab -> top level.

    :param z: Global Z coordinate [m].
    :param levels: ``(name, slab_z)`` table from the GUI or CLI. Required for a
        meaningful label; when omitted or empty, returns ``"unknown"``.
    :returns: Matching level name, or ``"unknown"``.
    """
    lv = _levels_asc(levels)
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


def building_level_description(
    z: float,
    levels: Optional[BuildingLevels] = None,
) -> str:
    code = classify_building_level(z, levels)
    z_level = next((ze for name, ze in _levels_asc(levels) if name == code), None)
    if z_level is not None:
        return f"{code} (slab {z_level:.2f} m)"
    return code


def wall_centroid_xy(poly: List[Tuple[float, float]]) -> Tuple[float, float]:
    if not poly:
        return (float("nan"), float("nan"))
    n = len(poly)
    return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)


def level_elevation_for_sort(
    level_name: str,
    levels: Optional[BuildingLevels] = None,
) -> float:
    """Return slab elevation for sorting level names bottom-to-top.

    :param level_name: Level label to look up.
    :param levels: Optional ``(name, slab_z)`` table.
    :returns: Matching elevation, or ``0.0`` when the name is unknown.
    """
    for n, z in _levels_asc(levels):
        if n == level_name:
            return z
    return 0.0
