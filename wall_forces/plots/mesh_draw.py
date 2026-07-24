"""Shared filled-contour / scatter mesh rendering."""

from __future__ import annotations

from typing import List, Optional, Sequence


def draw_contour_or_scatter_mesh(
    ax,
    xs: Sequence[float],
    ys: Sequence[float],
    values: Sequence[float],
    *,
    cmap: str,
    vmin: float,
    vmax: float,
    extend: str = "both",
):
    """Draw a triangulated contour fill, falling back to scatter when triangulation fails.

    ``extend`` should normally be ``\"both\"`` so values outside ``[vmin, vmax]``
    (from percentile clipping at either end) still fill with the end colors
    instead of leaving blank holes in the mesh.
    """
    import matplotlib.tri as mtri

    nlev = 24
    levels = [vmin + i * (vmax - vmin) / nlev for i in range(nlev + 1)]

    use_tr = len({round(x, 3) for x in xs}) >= 2 and len({round(y, 3) for y in ys}) >= 2
    if use_tr:
        try:
            triang = mtri.Triangulation(xs, ys)
            return ax.tricontourf(triang, values, levels=levels, cmap=cmap, extend=extend)
        except (ValueError, RuntimeError):
            pass

    return ax.scatter(
        xs,
        ys,
        c=values,
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
        s=80,
        edgecolors="k",
        linewidths=0.3,
    )


def finite_mesh_limits(
    values: List[float],
    *,
    vmin: Optional[float] = None,
    vmax: Optional[float] = None,
) -> Optional[tuple[float, float]]:
    """Return plot ``(vmin, vmax)`` or ``None`` when values are not plottable."""
    import math

    if not values:
        return None
    local_vmin, local_vmax = min(values), max(values)
    if not math.isfinite(local_vmin) or not math.isfinite(local_vmax):
        return None
    plot_vmin = vmin if vmin is not None else local_vmin
    plot_vmax = vmax if vmax is not None else local_vmax
    if not math.isfinite(plot_vmin) or not math.isfinite(plot_vmax):
        return None
    if abs(plot_vmax - plot_vmin) < 1e-12:
        plot_vmax = plot_vmin + 1e-9
    return plot_vmin, plot_vmax
