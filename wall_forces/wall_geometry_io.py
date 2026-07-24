"""RFEM wall surface geometry from ``wall_geometry/`` CSV exports (nodes, lines, surfaces, openings)."""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

NodeXYZ = Tuple[float, float, float]
OpeningPoly3D = List[NodeXYZ]

# Nodes.csv: global X/Y/Z are columns 9–11 (1-based) = indices 8–10 (0-based).
NODE_GLOBAL_X_COL = 8
NODE_GLOBAL_Y_COL = 9
NODE_GLOBAL_Z_COL = 10


def default_wall_geometry_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "wall_geometry"


def parse_rfem_id_list(text: str) -> List[int]:
    """Parse comma-separated RFEM ids, expanding ranges like ``53383-53388``."""
    out: List[int] = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo_s, hi_s = part.split("-", 1)
            lo, hi = int(lo_s.strip()), int(hi_s.strip())
            if lo <= hi:
                out.extend(range(lo, hi + 1))
            else:
                out.extend(range(hi, lo + 1))
        else:
            out.append(int(part))
    return out


def chain_line_nodes(
    line_ids: Sequence[int],
    lines: Dict[int, Tuple[int, int]],
) -> List[int]:
    """Order node ids along a closed boundary loop defined by ``line_ids``."""
    if not line_ids:
        return []

    adj: Dict[int, List[int]] = defaultdict(list)
    for lid in line_ids:
        if lid not in lines:
            continue
        a, b = lines[lid]
        adj[a].append(b)
        adj[b].append(a)

    first_line = line_ids[0]
    if first_line not in lines:
        return []
    start, nxt = lines[first_line]
    path = [start, nxt]
    prev, cur = start, nxt

    for _ in range(len(line_ids) + 2):
        neighbours = adj.get(cur, [])
        nxt_node: Optional[int] = None
        for n in neighbours:
            if n != prev:
                nxt_node = n
                break
        if nxt_node is None:
            break
        if nxt_node == start:
            break
        path.append(nxt_node)
        prev, cur = cur, nxt_node

    return path


def nodes_to_xyz(
    node_ids: Sequence[int],
    nodes: Dict[int, NodeXYZ],
) -> List[NodeXYZ]:
    return [nodes[n] for n in node_ids if n in nodes]


@dataclass
class SurfaceOutline:
    """Outer boundary and opening cut-outs for one Fläche."""

    boundary: List[NodeXYZ]
    openings: List[OpeningPoly3D] = field(default_factory=list)


@dataclass
class WallGeometryStore:
    nodes: Dict[int, NodeXYZ]
    lines: Dict[int, Tuple[int, int]]
    surface_line_ids: Dict[int, List[int]]
    openings_by_surface: Dict[int, List[OpeningPoly3D]]

    def surface_outline(self, flaeche: int) -> Optional[SurfaceOutline]:
        line_ids = self.surface_line_ids.get(flaeche)
        if not line_ids:
            return None
        node_ids = chain_line_nodes(line_ids, self.lines)
        boundary = nodes_to_xyz(node_ids, self.nodes)
        if len(boundary) < 3:
            return None
        return SurfaceOutline(
            boundary=boundary,
            openings=list(self.openings_by_surface.get(flaeche, [])),
        )


def _read_data_rows(path: Path) -> csv.reader:
    f = open(path, encoding="utf-8-sig", newline="")
    reader = csv.reader(f, delimiter=";")
    next(reader, None)
    next(reader, None)
    return reader


def load_nodes(path: Path) -> Dict[int, NodeXYZ]:
    """Load node global coordinates from ``Nodes.csv`` (columns 9–11)."""
    nodes: Dict[int, NodeXYZ] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        next(reader, None)
        next(reader, None)
        for row in reader:
            if not row or not row[0].strip().isdigit():
                continue
            if len(row) <= NODE_GLOBAL_Z_COL:
                continue
            nid = int(row[0].strip())
            nodes[nid] = (
                float(row[NODE_GLOBAL_X_COL]),
                float(row[NODE_GLOBAL_Y_COL]),
                float(row[NODE_GLOBAL_Z_COL]),
            )
    return nodes


def load_lines(path: Path) -> Dict[int, Tuple[int, int]]:
    lines: Dict[int, Tuple[int, int]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        next(reader, None)
        next(reader, None)
        for row in reader:
            if not row or not row[0].strip().isdigit():
                continue
            lid = int(row[0].strip())
            node_ids = [int(x.strip()) for x in row[1].split(",") if x.strip()]
            if len(node_ids) >= 2:
                lines[lid] = (node_ids[0], node_ids[1])
    return lines


def load_surface_line_ids(path: Path) -> Dict[int, List[int]]:
    surfaces: Dict[int, List[int]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        next(reader, None)
        next(reader, None)
        for row in reader:
            if not row or not row[0].strip().isdigit():
                continue
            sid = int(row[0].strip())
            if len(row) < 2:
                continue
            surfaces[sid] = parse_rfem_id_list(row[1])
    return surfaces


def load_opening_polys_by_surface(
    path: Path,
    lines: Dict[int, Tuple[int, int]],
    nodes: Dict[int, NodeXYZ],
) -> Dict[int, List[OpeningPoly3D]]:
    by_surface: Dict[int, List[OpeningPoly3D]] = defaultdict(list)
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        next(reader, None)
        next(reader, None)
        for row in reader:
            if not row or not row[0].strip().isdigit():
                continue
            if len(row) < 3:
                continue
            surface_no = int(row[2].strip())
            line_ids = parse_rfem_id_list(row[1])
            node_ids = chain_line_nodes(line_ids, lines)
            poly = nodes_to_xyz(node_ids, nodes)
            if len(poly) >= 3:
                by_surface[surface_no].append(poly)
    return dict(by_surface)


def load_wall_geometry_store(geometry_dir: Path) -> WallGeometryStore:
    nodes = load_nodes(geometry_dir / "Nodes.csv")
    lines = load_lines(geometry_dir / "Lines.csv")
    surface_line_ids = load_surface_line_ids(geometry_dir / "Surfaces.csv")
    openings_by_surface = load_opening_polys_by_surface(
        geometry_dir / "Openings.csv", lines, nodes
    )
    return WallGeometryStore(
        nodes=nodes,
        lines=lines,
        surface_line_ids=surface_line_ids,
        openings_by_surface=openings_by_surface,
    )


@lru_cache(maxsize=2)
def get_wall_geometry_store(geometry_dir: Optional[str] = None) -> Optional[WallGeometryStore]:
    """Load and cache the geometry store; returns ``None`` if the folder is missing."""
    root = Path(geometry_dir) if geometry_dir else default_wall_geometry_dir()
    required = [root / "Nodes.csv", root / "Lines.csv", root / "Surfaces.csv"]
    if not all(p.is_file() for p in required):
        return None
    return load_wall_geometry_store(root)


def outline_uz_polygon(
    outline: Sequence[NodeXYZ],
    frame,
) -> List[Tuple[float, float]]:
    """Project a 3D boundary loop to plot coordinates ``(u, z_sign*Z)``."""
    return [(frame.xy_to_u(x, y), frame.z_to_plot(z)) for x, y, z in outline]


def _min_uz_dist(
    us: Sequence[float],
    zs: Sequence[float],
    u: float,
    z: float,
) -> float:
    if not us:
        return float("inf")
    return min(math.hypot(u - ui, z - zi) for ui, zi in zip(us, zs))


def extend_mesh_to_boundary(
    ua: List[float],
    za: List[float],
    va: List[float],
    wrows: Sequence,
    boundary_xyz: Sequence[NodeXYZ],
    frame,
    xy_to_zv: Dict,
    *,
    fill_tol_m: float = 0.08,
    edge_step_m: float = 0.75,
) -> Tuple[List[float], List[float], List[float]]:
    """
    Add mesh points on the geometric boundary when force data does not reach it.

    New points copy the value from the closest lateral station (same rule as probes).
    """
    from wall_forces.geometry import value_at_xy_z

    if not boundary_xyz:
        return ua, za, va

    out_u = list(ua)
    out_z = list(za)
    out_v = list(va)

    def _maybe_add(x: float, y: float, z: float) -> None:
        u = frame.xy_to_u(x, y)
        if _min_uz_dist(out_u, out_z, u, z) <= fill_tol_m:
            return
        val = value_at_xy_z(xy_to_zv, x, y, z)
        if not math.isfinite(val):
            return
        out_u.append(u)
        out_z.append(z)
        out_v.append(val)

    for x, y, z in boundary_xyz:
        _maybe_add(x, y, z)

    n = len(boundary_xyz)
    for i in range(n):
        x0, y0, z0 = boundary_xyz[i]
        x1, y1, z1 = boundary_xyz[(i + 1) % n]
        seg_len = math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2)
        if seg_len < edge_step_m:
            continue
        steps = max(1, int(seg_len / edge_step_m))
        for k in range(1, steps):
            t = k / steps
            _maybe_add(
                x0 + t * (x1 - x0),
                y0 + t * (y1 - y0),
                z0 + t * (z1 - z0),
            )

    return out_u, out_z, out_v
