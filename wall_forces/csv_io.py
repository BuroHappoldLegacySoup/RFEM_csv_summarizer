"""Streaming CSV load and wall allowlist."""

from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from wall_forces.models import WallRow


def parse_float(s: str) -> Optional[float]:
    s = (s or "").strip().replace(",", ".")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def load_wall_allowlist(path: Path) -> Set[int]:
    """
    Load wall (Fläche) numbers from JSON. Expected shapes: ``[[2066], [5322], ...]`` or ``[2066, 5322, ...]``.
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"{path.name} must contain a JSON array.")
    out: Set[int] = set()
    for item in data:
        if isinstance(item, list):
            if not item:
                continue
            v = item[0]
        else:
            v = item
        if isinstance(v, bool):
            continue
        if isinstance(v, int):
            out.add(v)
        elif isinstance(v, float) and v.is_integer():
            out.add(int(v))
        elif isinstance(v, str):
            t = v.strip()
            if t.lstrip("-").isdigit():
                out.add(int(t))
    return out


def force_column_names(header: Sequence[str]) -> Dict[str, int]:
    """Map m_x, n_y, ... to 0-based column index in the full row."""
    names = [
        "m_x",
        "m_y",
        "m_xy",
        "v_x",
        "v_y",
        "n_x",
        "n_y",
        "n_xy",
    ]
    idx_map: Dict[str, int] = {}
    lower = [h.strip().lower() for h in header]
    for name in names:
        target = name.lower()
        for j, cell in enumerate(lower):
            if cell == target or cell.replace("_", "") == target.replace("_", ""):
                idx_map[name] = j
                break
    if len(idx_map) != len(names):
        base = None
        for j, cell in enumerate(lower):
            if cell in ("m_x",):
                base = j
                break
        if base is None:
            raise ValueError(f"Could not map force columns; header={header!r}")
        for k, name in enumerate(names):
            idx_map[name] = base + k
    return idx_map


def load_walls_streaming(
    path: Path,
    vt: str,
    fk: str,
    allow_flaechen: Optional[Set[int]] = None,
) -> Dict[int, List[WallRow]]:
    """
    Single-pass read: no full-file row list in memory. Keeps only rows matching vt with a valid force value.
    If ``allow_flaechen`` is set, rows for other Fläche numbers are skipped immediately (not stored).
    """
    try:
        csv.field_size_limit(min(2_147_483_647, sys.maxsize))
    except (OverflowError, AttributeError, TypeError):
        pass

    vt = vt.strip().lower()
    walls: Dict[int, List[WallRow]] = {}
    force_idx: Optional[int] = None

    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        for cells in reader:
            if force_idx is None:
                joined = ";".join(cells).lower()
                has_point_col = "punkt" in joined or "point no" in joined
                if has_point_col and "x" in joined and "y" in joined and "z" in joined:
                    col_map = force_column_names(cells)
                    if fk not in col_map:
                        raise ValueError(f"Force column {fk!r} not found in CSV header.")
                    force_idx = col_map[fk]
                continue

            if not cells:
                continue
            if all(not (c or "").strip() for c in cells[:5]):
                continue
            if len(cells) < 6:
                continue
            try:
                flaeche_s = (cells[0] or "").strip()
                if not flaeche_s or not flaeche_s.replace("-", "").isdigit():
                    continue
                flaeche = int(flaeche_s)
                if allow_flaechen is not None and flaeche not in allow_flaechen:
                    continue
                punkt = int(str(cells[1]).strip())
                x = parse_float(cells[2])
                y = parse_float(cells[3])
                z = parse_float(cells[4])
                if x is None or y is None or z is None:
                    continue
                kind = (cells[5] or "").strip().lower()
                if kind != vt:
                    continue
                if force_idx >= len(cells):
                    continue
                val = parse_float(cells[force_idx])
                if val is None:
                    continue
                row = WallRow(punkt=punkt, x=x, y=y, z=z, value=val)
                walls.setdefault(flaeche, []).append(row)
            except (ValueError, IndexError):
                continue

    if force_idx is None:
        raise ValueError("Could not locate header row (punkt / X / Y / Z).")
    return walls


def iter_force_values_streaming(
    path: Path,
    vt: str,
    fk: str,
) -> List[float]:
    """
    Collect all valid ``fk`` values for ``vt`` from the wall-forces CSV (single pass).

    Used for global mesh color-scale limits across surface-set plots.
    """
    try:
        csv.field_size_limit(min(2_147_483_647, sys.maxsize))
    except (OverflowError, AttributeError, TypeError):
        pass

    vt = vt.strip().lower()
    values: List[float] = []
    force_idx: Optional[int] = None

    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        for cells in reader:
            if force_idx is None:
                joined = ";".join(cells).lower()
                has_point_col = "punkt" in joined or "point no" in joined
                if has_point_col and "x" in joined and "y" in joined and "z" in joined:
                    col_map = force_column_names(cells)
                    if fk not in col_map:
                        raise ValueError(f"Force column {fk!r} not found in CSV header.")
                    force_idx = col_map[fk]
                continue

            if not cells or all(not (c or "").strip() for c in cells[:5]):
                continue
            if len(cells) < 6:
                continue
            try:
                kind = (cells[5] or "").strip().lower()
                if kind != vt:
                    continue
                if force_idx >= len(cells):
                    continue
                val = parse_float(cells[force_idx])
                if val is not None:
                    values.append(val)
            except (ValueError, IndexError):
                continue

    if force_idx is None:
        raise ValueError("Could not locate header row (punkt / X / Y / Z).")
    return values


def force_mesh_reverse_percentile(fk: str, vt: str) -> bool:
    """Reverse percentile window for ``n_y`` min (scale from low P to max ≈ 0)."""
    return fk == "n_y" and vt == "min"


def compute_force_mesh_color_limits(
    path: Path,
    vt: str,
    fk: str,
    *,
    upper_percentile: float = 95.0,
    lower_percentile: float | None = None,
    use_absolute: bool = False,
    reverse_percentile: bool = False,
) -> Tuple[float, float]:
    """
    Return ``(vmin, vmax)`` for shared mesh plots.

    When ``lower_percentile`` is set, both ends are clipped:
    ``vmin = P(lower)``, ``vmax = P(upper)``.

    Otherwise (CLI / legacy):
    - Default: ``vmin`` is the global minimum; ``vmax`` is the given percentile.
    - When ``reverse_percentile`` is True (e.g. ``n_y`` min), the scale runs
      from the low-end percentile up to the global maximum:
      ``vmin = P(100 - upper_percentile)``, ``vmax = max``.

    ``use_absolute`` is retained for CLI callers but should be False for the GUI.
    """
    import numpy as np

    values = iter_force_values_streaming(path, vt, fk)
    if not values:
        raise ValueError(f"No {fk!r} values found for vt={vt!r} in {path}")

    arr = np.asarray(values, dtype=float)
    if use_absolute:
        arr = np.abs(arr)
    if lower_percentile is not None:
        lo_pct = max(0.0, min(100.0, float(lower_percentile)))
        hi_pct = max(0.0, min(100.0, float(upper_percentile)))
        if hi_pct < lo_pct:
            lo_pct, hi_pct = hi_pct, lo_pct
        vmin = float(np.percentile(arr, lo_pct))
        vmax = float(np.percentile(arr, hi_pct))
    elif reverse_percentile:
        lo_pct = max(0.0, min(100.0, 100.0 - float(upper_percentile)))
        vmin = float(np.percentile(arr, lo_pct))
        vmax = float(np.max(arr))
    else:
        vmin = float(np.min(arr))
        vmax = float(np.percentile(arr, upper_percentile))
    if not math.isfinite(vmin) or not math.isfinite(vmax):
        raise ValueError(f"Non-finite color limits for {fk!r} ({vt})")
    if abs(vmax - vmin) < 1e-12:
        vmax = vmin + 1e-9
    return vmin, vmax
