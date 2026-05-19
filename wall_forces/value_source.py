"""Human-readable descriptions for where the governing wall value was taken."""

from __future__ import annotations

import math
from typing import List, Optional, Tuple


def narrow_wall_value_source(width: float, min_width_for_ends_m: float, vt: str) -> str:
    return (
        f"{vt.upper()} over full wall at target Z (plan width {width:.6g} m < {min_width_for_ends_m:g} m; "
        f"vertices + samples along polyline)"
    )


def opening_fallback_value_source(vt: str, *, narrow: bool) -> str:
    """Source label used when standard probes all fall inside openings and the value is taken from
    the most extreme point of the XX% line outside any opening."""
    word = "MAX" if vt == "max" else "MIN"
    rule = "narrow-wall rule" if narrow else "standard wide-wall probes"
    return (
        f"{word} along (s, target Z) at points outside all openings "
        f"(fallback: {rule} all lie inside openings)"
    )


def wide_wall_value_source(
    final_wall: float,
    end_offset_m: float,
    width: float,
    v_end_a: float,
    v_end_b: float,
    band_ext: Optional[float],
) -> str:
    labels_vals: List[Tuple[str, float]] = [
        (f"{end_offset_m:g} m from start (along plan width)", v_end_a),
        (f"{end_offset_m:g} m from end (along plan width)", v_end_b),
    ]
    if band_ext is not None and not math.isnan(band_ext):
        labels_vals.append(
            (
                f"middle range ({end_offset_m:g} m < s < {width - end_offset_m:.6g} m)",
                band_ext,
            )
        )
    tol = max(1e-6 * max(abs(final_wall), 1.0), 1e-9)
    matched = [
        lab
        for lab, v in labels_vals
        if not math.isnan(v) and abs(v - final_wall) <= tol
    ]
    if matched:
        if len(matched) > 1:
            return "; ".join(matched) + " (tied)"
        return matched[0]
    best = None
    best_d = float("inf")
    for lab, v in labels_vals:
        if math.isnan(v):
            continue
        d = abs(v - final_wall)
        if d < best_d:
            best_d = d
            best = lab
    return best + " (nearest match)" if best else "end / interior aggregation"
