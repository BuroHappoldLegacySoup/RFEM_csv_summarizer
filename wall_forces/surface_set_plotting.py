"""Orchestration for surface-set geometry and force mesh PNGs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from wall_forces.csv_io import (
    compute_force_mesh_color_limits,
    force_mesh_reverse_percentile,
    load_walls_streaming,
)
from wall_forces.openings import resolve_opening_polys_by_surface
from wall_forces.plots import (
    rounded_mesh_color_limits,
    write_surface_set_force_mesh_plot,
    write_surface_set_geometry_plot,
)
from wall_forces.wall_geometry_io import WallGeometryStore, get_wall_geometry_store

DEFAULT_SURFACE_SETS_CSV = Path(
    r"C:\Users\vmylavarapu\Downloads\Surface Sets (1).csv"
)
DEFAULT_OUTER_SURFACES_CSV = (
    Path(__file__).resolve().parent.parent / "OutsideSurfaces.csv"
)

TRIAL_CASES: Tuple[Tuple[str, str], ...] = (
    ("Ostkern 1", "201"),
    ("Ostkern 1", "205"),
    ("Ostkern 2", "301"),
    ("Ostkern 2", "310"),
    ("Tower", "05"),
    ("Tower", "16"),
    ("Tower", "03"),
    ("Tower", "31"),
    ("VFT Nord-Ost", "05"),
    ("VFT Nord", "01"),
    ("VFT Nord", "05"),
    ("Westkern 1", "401"),
    ("Westkern 2", "501"),
    ("Westkern 2", "504"),
    ("Westkern 3", "601"),
    ("Liftkern", "701"),
    ("Liftkern", "704"),
    ("Wurzel", "850"),
)


def parse_force_mesh_spec(spec: str) -> Tuple[str, str]:
    """``n_y_min`` → ``("n_y", "min")``; ``m_x_max`` → ``("m_x", "max")``."""
    text = spec.strip()
    if "_" in text:
        fk, vt = text.rsplit("_", 1)
        if vt in ("min", "max"):
            return fk, vt
    return text, "min"


def force_mesh_use_absolute(fk: str, vt: str) -> bool:
    """Legacy flag: GUI always plots real values (never |value|).

    Kept for CLI call-site compatibility; always returns ``False``.
    """
    del fk, vt
    return False


def surfaces_for_set(set_entry: Dict[str, List[int]]) -> List[Tuple[int, str]]:
    """Ordered ``(flaeche, role)`` list: inner walls first, then outer."""
    out: List[Tuple[int, str]] = []
    for fl in sorted(set_entry.get("inner", [])):
        out.append((fl, "inner"))
    for fl in sorted(set_entry.get("outer", [])):
        out.append((fl, "outer"))
    return out


def surfaces_for_named_set(
    flaechen: Sequence[int],
    *,
    outer_ids: Optional[set] = None,
    color_by_role: bool = False,
) -> List[Tuple[int, str]]:
    """Build ``(flaeche, role)`` pairs from a flat Fläche list.

    When ``color_by_role`` is False, roles are empty (black labels). When True,
    Flächen in ``outer_ids`` are ``outer``, all others ``inner``.
    """
    ids = sorted({int(fl) for fl in flaechen})
    if not color_by_role:
        return [(fl, "") for fl in ids]
    outer = outer_ids or set()
    inner = [fl for fl in ids if fl not in outer]
    outer_sorted = [fl for fl in ids if fl in outer]
    return [(fl, "inner") for fl in inner] + [(fl, "outer") for fl in outer_sorted]


def safe_filename_part(text: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", text.strip()).replace(" ", "_")


def compute_shared_mesh_scale(
    csv_path: Path,
    vt: str,
    fk: str,
    *,
    upper_percentile: float = 95.0,
    lower_percentile: float | None = None,
    use_absolute: bool = False,
    reverse_percentile: bool | None = None,
) -> Tuple[float, float]:
    if lower_percentile is None and reverse_percentile is None:
        reverse_percentile = force_mesh_reverse_percentile(fk, vt)
    elif reverse_percentile is None:
        reverse_percentile = False
    mesh_vmin, mesh_vmax = compute_force_mesh_color_limits(
        csv_path,
        vt,
        fk,
        upper_percentile=upper_percentile,
        lower_percentile=lower_percentile,
        use_absolute=use_absolute,
        reverse_percentile=reverse_percentile,
    )
    return rounded_mesh_color_limits(mesh_vmin, mesh_vmax)


def _resolve_plot_context(
    csv_path: Path,
    surface_ids: Sequence[int],
    *,
    openings_csv: Path | None,
    geometry_dir: Path | None,
    force_mesh: str,
) -> Tuple[
    str,
    str,
    bool,
    Dict[int, list],
    Dict,
    Optional[WallGeometryStore],
]:
    fk, vt = parse_force_mesh_spec(force_mesh)
    mesh_abs = force_mesh_use_absolute(fk, vt)
    walls = load_walls_streaming(
        csv_path, vt, fk, allow_flaechen=set(surface_ids)
    )
    openings_by_surface = resolve_opening_polys_by_surface(
        csv_path,
        geometry_dir=geometry_dir,
        openings_csv_path=openings_csv,
    )
    geometry_store = get_wall_geometry_store(
        str(geometry_dir) if geometry_dir is not None else None
    )
    return fk, vt, mesh_abs, walls, openings_by_surface, geometry_store


def plot_surface_set(
    surfaces: Sequence[Tuple[int, str]],
    csv_path: Path,
    out_dir: Path,
    *,
    title: str = "",
    location: str = "",
    set_number: str = "",
    height_fraction_min: float = 0.33,
    end_offset_m: float = 1.0,
    min_width_for_ends_m: float = 3.0,
    openings_csv: Path | None = None,
    geometry_dir: Path | None = None,
    force_mesh: str = "n_y_min",
    mesh_vmin: float | None = None,
    mesh_vmax: float | None = None,
    mesh_use_absolute: bool | None = None,
    geometry_stem: str | None = None,
    mesh_stem: str | None = None,
    color_by_role: bool = True,
    mesh_cmap: str = "turbo",
    building_levels: Sequence[Tuple[str, float]] | None = None,
    z_negative: bool = True,
) -> List[Path]:
    """Write geometry and force-mesh PNGs for one surface set.

    Identity is the ``title`` (CSV Name). ``location`` / ``set_number`` are
    optional legacy kwargs used only for CLI fallback titles and folder layout.
    """
    if not surfaces:
        return []

    surface_ids = [fl for fl, _role in surfaces]
    fk, vt, mesh_abs, walls, openings_by_surface, geometry_store = _resolve_plot_context(
        csv_path,
        surface_ids,
        openings_csv=openings_csv,
        geometry_dir=geometry_dir,
        force_mesh=force_mesh,
    )
    if mesh_use_absolute is None:
        mesh_use_absolute = mesh_abs

    display_title = title.strip()
    if not display_title and location and set_number:
        display_title = f"{location} Wandansicht {set_number}".strip()
    elif not display_title and set_number:
        display_title = str(set_number)

    name_part = safe_filename_part(display_title) if display_title else "surface_set"
    # Legacy CLI: nest under location folder when provided without a title stem override.
    if location and not title.strip():
        loc_out = out_dir / safe_filename_part(location)
    else:
        loc_out = out_dir
    geom_name = geometry_stem or f"{name_part}_geometry"
    mesh_name = mesh_stem or f"{name_part}_{fk}_{vt}"

    written: List[Path] = []

    geom_png = loc_out / f"{geom_name}.png"
    p_geom = write_surface_set_geometry_plot(
        walls,
        surfaces,
        geom_png,
        openings_by_surface=openings_by_surface or None,
        geometry_store=geometry_store,
        location=location,
        set_number=set_number,
        title=display_title,
        vt=vt,
        height_fraction=height_fraction_min,
        end_offset_m=end_offset_m,
        min_width_for_ends_m=min_width_for_ends_m,
        color_by_role=color_by_role,
        building_levels=building_levels,
        z_negative=z_negative,
    )
    if p_geom is not None:
        written.append(p_geom)

    mesh_png = loc_out / f"{mesh_name}.png"
    p_mesh = write_surface_set_force_mesh_plot(
        walls,
        surfaces,
        fk,
        vt,
        mesh_png,
        height_fraction_min,
        end_offset_m,
        min_width_for_ends_m,
        openings_by_surface=openings_by_surface or None,
        geometry_store=geometry_store,
        location=location,
        set_number=set_number,
        title=display_title,
        mesh_vmin=mesh_vmin,
        mesh_vmax=mesh_vmax,
        probe_height_fractions=[height_fraction_min, 1.0 - height_fraction_min],
        mesh_use_absolute=mesh_use_absolute,
        cmap=mesh_cmap,
        building_levels=building_levels,
        z_negative=z_negative,
    )
    if p_mesh is not None:
        written.append(p_mesh)

    return written


def plot_listed_surfaces(
    surfaces: Sequence[Tuple[int, str]],
    csv_path: Path,
    out_dir: Path,
    *,
    height_fraction_min: float = 0.33,
    end_offset_m: float = 1.0,
    min_width_for_ends_m: float = 3.0,
    openings_csv: Path | None = None,
    geometry_dir: Path | None = None,
    force_mesh: str = "n_y_min",
    mesh_vmin: float | None = None,
    mesh_vmax: float | None = None,
    mesh_use_absolute: bool | None = None,
    output_stem_by_surface: Optional[Dict[int, str]] = None,
    color_by_role: bool = True,
    mesh_cmap: str = "turbo",
    building_levels: Sequence[Tuple[str, float]] | None = None,
    z_negative: bool = True,
) -> List[Path]:
    """Write geometry and force-mesh PNGs for each listed Fläche."""
    fk, vt = parse_force_mesh_spec(force_mesh)
    written: List[Path] = []
    for fl, role in surfaces:
        stem = (
            output_stem_by_surface.get(fl, f"surface_{fl}")
            if output_stem_by_surface is not None
            else f"surface_{fl}"
        )
        written.extend(
            plot_surface_set(
                [(fl, role)],
                csv_path,
                out_dir,
                title=str(fl),
                height_fraction_min=height_fraction_min,
                end_offset_m=end_offset_m,
                min_width_for_ends_m=min_width_for_ends_m,
                openings_csv=openings_csv,
                geometry_dir=geometry_dir,
                force_mesh=force_mesh,
                mesh_vmin=mesh_vmin,
                mesh_vmax=mesh_vmax,
                mesh_use_absolute=mesh_use_absolute,
                geometry_stem=f"{stem}_geometry",
                mesh_stem=f"{stem}_{fk}_{vt}",
                color_by_role=color_by_role,
                mesh_cmap=mesh_cmap,
                building_levels=building_levels,
                z_negative=z_negative,
            )
        )
    return written
