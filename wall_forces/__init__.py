"""Wall force extraction from semicolon-delimited CSV (RSTAB-style raster points).

Eager imports stay free of :mod:`wall_forces.config` so the GUI can use shared
helpers without loading CLI project tables. CLI convenience names are available
via lazy ``__getattr__``.
"""

from __future__ import annotations

from typing import Any

from wall_forces.csv_io import load_wall_allowlist, load_walls_streaming
from wall_forces.models import OpeningQuad3D, WallRow, WallSummary
from wall_forces.openings import load_openings_by_surface

__all__ = [
    "DEFAULT_CSV",
    "DEFAULT_OUTER_SURFACES_CSV",
    "DEFAULT_SURFACE_SETS_CSV",
    "OpeningQuad3D",
    "WallRow",
    "WallSummary",
    "export_wall_forces_excel",
    "load_openings_by_surface",
    "load_wall_allowlist",
    "load_walls_streaming",
    "resolve_wall_allowlist",
]


def __getattr__(name: str) -> Any:
    """Lazy CLI helpers (may load :mod:`wall_forces.config`)."""
    if name == "DEFAULT_CSV":
        from wall_forces.config import DEFAULT_CSV

        return DEFAULT_CSV
    if name in (
        "DEFAULT_OUTER_SURFACES_CSV",
        "DEFAULT_SURFACE_SETS_CSV",
        "export_wall_forces_excel",
        "resolve_wall_allowlist",
    ):
        from wall_forces import analysis

        return getattr(analysis, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
