"""Numeric label placement on mesh plots."""

from __future__ import annotations

from typing import Tuple


def annotate_mesh_numeric_label(
    ax,
    text: str,
    xy: Tuple[float, float],
    *,
    fontsize: int = 8,
    zorder: int = 12,
    edge_frac: float = 0.14,
    above: bool = False,
    right_of: bool = False,
    left_of: bool = False,
) -> None:
    """
    Draw a boxed numeric label near ``xy`` using offset points. Chooses offset and alignment so
    text near the left/right (or bottom/top) of the axes is pushed inward and not clipped.
    """
    x, y = xy
    pad = 11.0
    mid_dx = 5.0
    mid_dy = 9.0

    if left_of:
        dx = -pad
        dy = 0.0
        ha = "right"
        va = "center"
    elif right_of:
        dx = pad
        dy = 0.0
        ha = "left"
        va = "center"
    elif above:
        dx = 0.0
        dy = pad
        ha = "center"
        va = "bottom"
    else:
        x0, x1 = ax.get_xlim()
        y0, y1 = ax.get_ylim()
        sx = x1 - x0
        sy = y1 - y0
        fx = (x - x0) / sx if sx > 1e-15 else 0.5
        fy = (y - y0) / sy if sy > 1e-15 else 0.5
        fx = max(0.0, min(1.0, fx))
        fy = max(0.0, min(1.0, fy))

        if fx < edge_frac:
            dx = pad
            ha = "left"
        elif fx > 1.0 - edge_frac:
            dx = -pad
            ha = "right"
        else:
            dx = mid_dx
            ha = "left"

        if fy < edge_frac:
            dy = pad
            va = "bottom"
        elif fy > 1.0 - edge_frac:
            dy = -pad
            va = "top"
        else:
            dy = mid_dy
            va = "bottom"

    ax.annotate(
        text,
        xy,
        xytext=(dx, dy),
        textcoords="offset points",
        fontsize=fontsize,
        color="black",
        ha=ha,
        va=va,
        bbox=dict(boxstyle="round,pad=0.25", facecolor="white", alpha=0.85),
        zorder=zorder,
        annotation_clip=False,
    )
