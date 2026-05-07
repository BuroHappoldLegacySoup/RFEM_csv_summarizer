"""Opening quads (CSV) and (s, Z) projection for masks."""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from wall_forces.csv_io import parse_float
from wall_forces.geometry import xy_to_s_on_polyline
from wall_forces.models import OpeningQuad3D


def parse_xyz_triplet(cell: str) -> Tuple[float, float, float]:
    """Parse one ``P*`` cell: three comma-separated coordinates (e.g. ``x, y, z``)."""
    parts = [p.strip() for p in (cell or "").split(",")]
    if len(parts) != 3:
        raise ValueError("expected three comma-separated coordinates")
    xs = parse_float(parts[0])
    ys = parse_float(parts[1])
    zs = parse_float(parts[2])
    if xs is None or ys is None or zs is None:
        raise ValueError("invalid coordinate")
    return (xs, ys, zs)


def resolve_openings_csv_path(
    wall_csv: Path, openings_csv_path: Optional[str | Path]
) -> Optional[Path]:
    if openings_csv_path is not None:
        p = Path(openings_csv_path)
        if not p.is_file():
            raise FileNotFoundError(f"Openings file not found: {p}")
        return p
    for name in ("openings_with_pts.csv", "Openings_with_pts.csv"):
        p = wall_csv.parent / name
        if p.is_file():
            return p
    return None


def load_openings_by_surface(path: Path) -> Dict[int, List[OpeningQuad3D]]:
    """
    Read semicolon-separated CSV: ``Surface_Number``; ``P1``; ``P2``; ``P3``; ``P4``.
    Each ``P*`` cell is ``x, y, z`` (comma-separated). Multiple rows per surface are allowed.
    """
    out: Dict[int, List[OpeningQuad3D]] = defaultdict(list)
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        next(reader, None)  # header
        for row in reader:
            if len(row) < 5:
                continue
            try:
                sid = int(row[0].strip())
                q: OpeningQuad3D = (
                    parse_xyz_triplet(row[1]),
                    parse_xyz_triplet(row[2]),
                    parse_xyz_triplet(row[3]),
                    parse_xyz_triplet(row[4]),
                )
                out[sid].append(q)
            except (ValueError, IndexError):
                continue
    return dict(out)


def point_in_polygon_2d(px: float, py: float, poly: Sequence[Tuple[float, float]]) -> bool:
    """Even-odd ray test for a simple polygon in the plane (closed implicitly)."""
    n = len(poly)
    if n < 3:
        return False
    inside = False
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > py) != (y2 > py):
            xinters = (x2 - x1) * (py - y1) / (y2 - y1 + 1e-30) + x1
            if px < xinters:
                inside = not inside
    return inside


def sz_polys_from_opening_quads(
    poly: List[Tuple[float, float]],
    cum: List[float],
    quads: Sequence[OpeningQuad3D],
) -> List[List[Tuple[float, float]]]:
    """Project each opening quad from global (x,y,z) to wall plot coordinates (arc length s, z)."""
    w_arc = cum[-1] if cum else 0.0
    out: List[List[Tuple[float, float]]] = []
    for quad in quads:
        verts: List[Tuple[float, float]] = []
        for x, y, z in quad:
            s_i = xy_to_s_on_polyline(poly, cum, x, y)
            s_i = max(0.0, min(w_arc, s_i))
            verts.append((s_i, z))
        if len(verts) >= 3:
            out.append(verts)
    return out


def probe_inside_openings_sz(
    s: float,
    z: float,
    sz_polys: Sequence[Sequence[Tuple[float, float]]],
) -> bool:
    if not sz_polys:
        return False
    for pg in sz_polys:
        if point_in_polygon_2d(s, z, pg):
            return True
    return False
