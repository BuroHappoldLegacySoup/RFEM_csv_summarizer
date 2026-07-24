"""Shared plot utilities, constants, and summary selection helpers."""

from __future__ import annotations

import statistics
import sys
from collections import defaultdict
from typing import Dict, List, Sequence, Set, Tuple

from wall_forces.models import WallRow, WallSummary

DEFAULT_MESH_CMAP = "turbo"

# ISO A4 page [in]; landscape = 297 × 210 mm.
A4_PAGE_SHORT_IN = 210.0 / 25.4
A4_PAGE_LONG_IN = 297.0 / 25.4
SURFACE_SET_SAVE_DPI = 150


def require_matplotlib(*, message: str):
    """Return ``matplotlib.pyplot`` after selecting the Agg backend, or ``None``."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        return plt
    except ImportError:
        print(message, file=sys.stderr)
        return None


def dedupe_s_z_mesh(
    ss: List[float], zz: List[float], vv: List[float]
) -> Tuple[List[float], List[float], List[float]]:
    bucket: Dict[Tuple[float, float], List[float]] = defaultdict(list)
    for a, b, c in zip(ss, zz, vv):
        bucket[(round(a, 4), round(b, 6))].append(c)
    sa, za, va = [], [], []
    for (a, b), vals in bucket.items():
        sa.append(a)
        za.append(b)
        va.append(statistics.mean(vals))
    return sa, za, va


def mesh_values_for_rows(wrows: List[WallRow]) -> List[float]:
    return [r.value for r in wrows]


def critical_flaechen_per_level(
    entries: Sequence[Tuple[str, WallSummary]],
    vt: str,
) -> Set[int]:
    """
    Fläche numbers whose ``final_value`` governs each (building level, inner/outer) group.

    ``entries`` is ``(role, summary)`` with ``role`` ``"inner"`` or ``"outer"``.
    """
    by_level_role: Dict[Tuple[str, str], List[WallSummary]] = defaultdict(list)
    for role, sm in entries:
        by_level_role[(sm.level, role)].append(sm)
    chosen: Set[int] = set()
    for group in by_level_role.values():
        if vt == "min":
            crit = min(group, key=lambda w: (w.final_value, w.flaeche))
        else:
            crit = max(group, key=lambda w: (w.final_value, -w.flaeche))
        chosen.add(crit.flaeche)
    return chosen


def round_mesh_limit_nearest_10(value: float) -> float:
    """Round a mesh color limit to the nearest multiple of 10."""
    return round(value / 10.0) * 10.0


def rounded_mesh_color_limits(vmin: float, vmax: float) -> Tuple[float, float]:
    """Return mesh color limits with endpoints rounded to the nearest 10."""
    lo = round_mesh_limit_nearest_10(vmin)
    hi = round_mesh_limit_nearest_10(vmax)
    if hi <= lo:
        hi = lo + 10.0
    return lo, hi
