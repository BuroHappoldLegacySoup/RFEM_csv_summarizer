"""Backend integration layer for the desktop UI.

This module isolates all file validation, data extraction and output generation
so the Qt widgets stay thin. It reuses the existing ``wall_forces`` package where
possible and builds levels/groupings from the UI. CLI project tables in
:mod:`wall_forces.config` are not used by the app.
"""

from __future__ import annotations

import csv
import math
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Canonical geometry roles mapped to their accepted file base-names (English +
#: German). Comparison is case-insensitive and ignores the ``.csv`` suffix.
GEOMETRY_ALIASES: Dict[str, Tuple[str, ...]] = {
    "Nodes": ("nodes", "knoten"),
    "Lines": ("lines", "linien"),
    "Surfaces": ("surfaces", "flächen", "flaechen"),
    "Openings": ("openings", "öffnungen", "oeffnungen"),
}

#: Geometry roles the user must provide before proceeding.
MANDATORY_GEOMETRY: Tuple[str, ...] = ("Nodes", "Lines", "Surfaces", "Openings")

#: Roles that may contain only headers and no data rows.
GEOMETRY_MAY_BE_EMPTY: Tuple[str, ...] = ("Openings",)

#: Force components selectable for the results evaluation.
FORCE_COMPONENTS: Tuple[str, ...] = (
    "m_x",
    "m_y",
    "m_xy",
    "v_x",
    "v_y",
    "n_x",
    "n_y",
    "n_xy",
)

#: Matplotlib colormaps offered in the Outputs → Plot scale dropdown.
MESH_CMAP_CHOICES: Tuple[str, ...] = (
    "turbo",
    "viridis",
    "plasma",
    "inferno",
    "magma",
    "cividis",
    "coolwarm",
    "RdYlBu_r",
    "seismic",
    "jet",
    "ibm_colorblind",
)

#: Hover text for colormap dropdown items (defaults to the cmap name).
MESH_CMAP_TOOLTIPS: Dict[str, str] = {
    "ibm_colorblind": "ibm_colorblind (colourblind friendly colourset)",
}

#: IBM Design Library colour-blind safe stops (ultramarine → gold).
_IBM_COLORBLIND_HEX: Tuple[str, ...] = (
    "#648FFF",
    "#785EF0",
    "#DC267F",
    "#FE6100",
    "#FFB000",
)


def ensure_mesh_colormaps_registered() -> None:
    """Register custom mesh colormaps (e.g. IBM colourblind) with matplotlib."""
    try:
        import matplotlib.pyplot as plt
        from matplotlib.colors import LinearSegmentedColormap
    except ImportError:
        return
    if "ibm_colorblind" not in plt.colormaps():
        cmap = LinearSegmentedColormap.from_list(
            "ibm_colorblind", list(_IBM_COLORBLIND_HEX)
        )
        try:
            plt.colormaps.register(cmap)
        except (ValueError, AttributeError):
            # Older matplotlib
            plt.register_cmap(name="ibm_colorblind", cmap=cmap)

#: Expected second-header-row tokens for the results CSV (order preserved).
RESULTS_EXPECTED_HEADERS: Tuple[str, ...] = (
    "X",
    "Y",
    "Z",
    "",
    "m_x",
    "m_y",
    "m_xy",
    "v_x",
    "v_y",
    "n_x",
    "n_y",
    "n_xy",
)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class Subgroup:
    """One reinforcement band inside a grouping.

    :param index: 1-based subgroup number.
    :param lo: Lower ``n_y`` min bound in kN/m (exclusive; ``lo < value``).
    :param hi: Upper ``n_y`` min bound in kN/m (inclusive; ``value <= hi``).
    :param reinforcement: Free-text reinforcement label (e.g. ``⌀16/15``).
    :param thickness_cm: Wall thickness in cm.
    """

    index: int
    lo: float
    hi: float
    reinforcement: str = ""
    thickness_cm: float = 0.0


FORCE_BIN_STEP = 50.0
THICKNESS_STEP_CM = 5.0
CONFIG_BAND_STEP = 1150.0


def snap_to_step(value: float, step: float) -> float:
    """Round ``value`` to the nearest multiple of ``step``.

    :param value: Input value.
    :param step: Step size (e.g. 50 for force bins).
    :returns: Snapped value.
    """
    return round(value / step) * step


def format_reinforcement(diameter: int, spacing: int) -> str:
    """Build a reinforcement label such as ``⌀16/15``.

    :param diameter: Bar diameter in mm.
    :param spacing: Bar spacing in cm.
    :returns: Formatted reinforcement string.
    """
    return f"\u2300{diameter}/{spacing}"


def parse_reinforcement(text: str) -> Tuple[int, int]:
    """Parse ``⌀16/15`` (or similar) into diameter and spacing.

    :param text: Reinforcement label text.
    :returns: ``(diameter_mm, spacing_cm)``; defaults to ``(16, 15)``.
    """
    cleaned = (text or "").strip().replace("\u2300", "").replace("⌀", "")
    if "/" in cleaned:
        left, right = cleaned.split("/", 1)
        try:
            return int(left.strip()), int(right.strip())
        except ValueError:
            pass
    return 16, 15


def default_subgroups(lowest_ny: float, count: int = 2) -> List[Subgroup]:
    """Create default cascading subgroups from the results force range.

    Subgroup 1 spans ``(lo, 0]``; each subsequent band uses the previous ``lo``
    as its upper bound; the last band extends to ``-inf``. Band spacing is
    derived from the lowest ``n_y`` min in the uploaded results (not from the
    CLI config tables).

    :param lowest_ny: Lowest ``n_y`` min in the results CSV (kN/m).
    :param count: Number of subgroups (minimum 2).
    :returns: Ordered list of :class:`Subgroup` instances.
    """
    n = max(count, 2)
    floor = snap_to_step(lowest_ny, FORCE_BIN_STEP)

    if floor < -5300.0:
        lo_first = -5300.0
    else:
        lo_first = snap_to_step(floor + FORCE_BIN_STEP, FORCE_BIN_STEP)
        if lo_first >= 0:
            lo_first = -FORCE_BIN_STEP

    los: List[float] = [lo_first]
    if n > 2:
        for i in range(1, n - 1):
            nxt = snap_to_step(lo_first - i * CONFIG_BAND_STEP, FORCE_BIN_STEP)
            if nxt <= floor:
                nxt = snap_to_step(floor + FORCE_BIN_STEP, FORCE_BIN_STEP)
            if nxt >= los[-1]:
                nxt = snap_to_step(los[-1] - FORCE_BIN_STEP, FORCE_BIN_STEP)
            los.append(nxt)
    los.append(float("-inf"))

    reinf_defaults = [(16, 15), (18, 15), (18, 15), (20, 15), (20, 15)]
    thick_defaults = [30, 35, 40, 45, 50]

    subgroups: List[Subgroup] = []
    prev_hi = 0.0
    for i in range(n):
        lo = los[i] if i < len(los) else float("-inf")
        subgroups.append(
            Subgroup(
                index=i + 1,
                lo=lo,
                hi=prev_hi,
                reinforcement=format_reinforcement(*reinf_defaults[min(i, len(reinf_defaults) - 1)]),
                thickness_cm=float(thick_defaults[min(i, len(thick_defaults) - 1)]),
            )
        )
        if lo != float("-inf"):
            prev_hi = lo
    return subgroups


def validate_subgroup_chain(subgroups: Sequence[Subgroup], lowest_ny: float) -> Optional[str]:
    """Return an error message when subgroup bounds are invalid, else ``None``.

    Bands must satisfy ``lo < value <= hi`` with ``hi`` of band *n* equal to ``lo``
    of band *n-1*, subgroup 1 ending at 0, and the last ``lo`` at or below ``lowest_ny``.

    :param subgroups: Ordered subgroups to validate.
    :param lowest_ny: Lowest allowed ``n_y`` min (kN/m).
    :returns: Human-readable error, or ``None`` when valid.
    """
    if len(subgroups) < 2:
        return "At least two subgroups are required."

    floor = snap_to_step(lowest_ny, FORCE_BIN_STEP)
    prev_lo = 0.0
    for i, sg in enumerate(subgroups):
        is_last = i == len(subgroups) - 1
        if abs(sg.hi - prev_lo) > 1e-6:
            return f"Subgroup {sg.index}: upper bound must be {prev_lo:g} kN/m."

        if is_last:
            if sg.lo != float("-inf") and sg.lo > floor + 1e-6:
                return f"Subgroup {sg.index}: lower bound must be at or below {floor:g} kN/m."
        else:
            if sg.lo >= sg.hi:
                return (
                    f"Subgroup {sg.index}: lower bound ({sg.lo:g}) must be "
                    f"below upper bound ({sg.hi:g})."
                )
            if sg.lo > 0:
                return f"Subgroup {sg.index}: lower bound must not exceed 0 kN/m."
            if abs(sg.lo - snap_to_step(sg.lo, FORCE_BIN_STEP)) > 1e-6:
                return f"Subgroup {sg.index}: lower bound must be a multiple of {FORCE_BIN_STEP:g}."
            prev_lo = sg.lo

    if subgroups[0].hi != 0:
        return "Subgroup 1 must end at 0 kN/m."
    return None


def height_span(state: AppState) -> Tuple[float, float]:
    """Return ``(min_height, max_height)`` across all surfaces in metres.

    :param state: Application state with geometry uploaded.
    :returns: Smallest and largest distinct surface height.
    """
    heights = distinct_heights(state)
    if not heights:
        return 0.0, 0.0
    return min(heights), max(heights)


@dataclass
class Grouping:
    """A set of cascading subgroups applied to walls within a height range.

    :param name: Display name (e.g. ``Grouping 1``).
    :param subgroups: Ordered subgroups (index 1..n) with cascading bounds.
    :param height_min_m: Minimum wall height [m] (inclusive).
    :param height_max_m: Maximum wall height [m] (inclusive).
    :param inner: Whether this grouping applies to inner walls (exposition split).
    :param outer: Whether this grouping applies to outer walls (exposition split).
    """

    name: str
    subgroups: List[Subgroup] = field(default_factory=list)
    height_min_m: float = 0.0
    height_max_m: float = 999.0
    inner: bool = True
    outer: bool = False

    def applies_to_role(self, role: Optional[str]) -> bool:
        """Return whether this grouping targets ``role``.

        :param role: ``Inner``/``Outer`` when exposition split is active, else ``None``.
        :returns: ``True`` when the grouping should be used for ``role``.
        """
        if role is None:
            return True
        if role == "Inner":
            return self.inner
        if role == "Outer":
            return self.outer
        return False

    def subgroup_for_value(self, value: float) -> Optional[int]:
        """Return the subgroup index whose band contains ``value``.

        :param value: ``n_y`` min force value in kN/m.
        :returns: 1-based subgroup index, or ``None`` when no band matches.
        """
        for sg in self.subgroups:
            if sg.lo < value <= sg.hi:
                return sg.index
        if value > 0.0 and self.subgroups:
            return self.subgroups[0].index
        return None


@dataclass
class LevelRow:
    """One row of the Levels table.

    :param name: Level name (free text, e.g. ``G03``).
    :param start_height: Global Z start height in metres (2 decimals).
    """

    name: str
    start_height: float


@dataclass
class ValidationResult:
    """Outcome of a file validation check.

    :param ok: ``True`` when the file passed validation.
    :param message: Human-readable detail (error text when ``ok`` is ``False``).
    """

    ok: bool
    message: str = ""


@dataclass
class AppState:
    """Shared mutable state across all UI tabs.

    :param geometry_files: Canonical role -> uploaded file path.
    :param results_csv: Uploaded results (grid-point forces) CSV path.
    :param exposition_csv: Optional exposition-class CSV path.
    :param surface_sets_csv: Optional surface-sets CSV path.
    :param force_component: Selected force component (default ``n_y``).
    :param force_case: ``Min`` or ``Max`` (default ``Min``).
    :param height_pct: Critical-value height fraction in percent (default 33).
    :param extra_steps: Whether long-wall extra steps are enabled.
    :param min_wall_width_m: Minimum wall width in metres for extra steps.
    :param edge_distance_m: Edge distance in metres for the critical point.
    :param levels: Ordered Levels table rows.
    :param exposition_role: ``Inner`` or ``Outer`` when an exposition CSV is set.
    :param z_min: Smallest global Z from the Nodes CSV.
    :param z_max: Largest global Z from the Nodes CSV.
    :param lowest_ny_min: Lowest ``n_y`` min value across the results CSV.
    :param groupings: Groupings created on the Grouping tab.
    :param work_dir: Ephemeral staging dir for canonical-named geometry copies.
    :param output_language: ``English`` or ``German`` for Excel column headers.
    :param plot_scale_lo_pct: Lower percentile for mesh plot color scale (default 0).
    :param plot_scale_hi_pct: Upper percentile for mesh plot color scale (default 95).
    :param plot_scale_vmin: Absolute lower mesh scale limit (kN/m), when set.
    :param plot_scale_vmax: Absolute upper mesh scale limit (kN/m), when set.
    :param plot_cmap: Matplotlib colormap name for mesh plots (default ``turbo``).
    :param z_negative: When True (default), surface plots use ``(u, -Z)`` for
        analysis exports with flipped Z; when False, plot ``(u, +Z)``.
    """

    geometry_files: Dict[str, Path] = field(default_factory=dict)
    results_csv: Optional[Path] = None
    exposition_csv: Optional[Path] = None
    surface_sets_csv: Optional[Path] = None

    force_component: str = "n_y"
    force_case: str = "Min"
    height_pct: int = 33
    extra_steps: bool = False
    min_wall_width_m: float = 3.0
    edge_distance_m: float = 1.0

    levels: List[LevelRow] = field(default_factory=list)
    exposition_role: Optional[str] = None

    z_min: Optional[float] = None
    z_max: Optional[float] = None
    lowest_ny_min: Optional[float] = None

    groupings: List[Grouping] = field(default_factory=list)
    work_dir: Optional[Path] = None
    output_language: str = "English"
    plot_scale_lo_pct: float = 0.0
    plot_scale_hi_pct: float = 95.0
    plot_scale_vmin: Optional[float] = None
    plot_scale_vmax: Optional[float] = None
    plot_cmap: str = "turbo"
    z_negative: bool = True

    # -- convenience -------------------------------------------------------

    def geometry_complete(self) -> bool:
        """Return ``True`` when every mandatory geometry role is uploaded."""
        return all(role in self.geometry_files for role in MANDATORY_GEOMETRY)

    def mandatory_ready(self) -> bool:
        """Return ``True`` when all mandatory inputs are provided and valid."""
        if not self.geometry_complete():
            return False
        if self.results_csv is None:
            return False
        if not self.levels:
            return False
        if self.z_min is None or self.z_max is None:
            return False
        for lvl in self.levels:
            if not lvl.name.strip():
                return False
            if not (self.z_min - 1e-6 <= lvl.start_height <= self.z_max + 1e-6):
                return False
        return True


# ---------------------------------------------------------------------------
# Geometry file identification & validation
# ---------------------------------------------------------------------------


def classify_geometry_file(path: Path) -> Optional[str]:
    """Return the canonical geometry role for a file, or ``None`` if unknown.

    :param path: Candidate CSV path; only the base name is inspected.
    :returns: One of ``Nodes``/``Lines``/``Surfaces``/``Openings`` or ``None``.
    """
    stem = path.stem.strip().lower()
    for role, aliases in GEOMETRY_ALIASES.items():
        if stem in aliases:
            return role
    return None


def _read_first_rows(path: Path, count: int) -> List[List[str]]:
    """Read up to ``count`` semicolon-delimited rows from ``path``.

    :param path: CSV file to read.
    :param count: Maximum number of rows to return.
    :returns: List of rows, each a list of cell strings.
    """
    rows: List[List[str]] = []
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=";")
        for i, row in enumerate(reader):
            if i >= count:
                break
            rows.append(row)
    return rows


def validate_geometry_csv(path: Path, role: str) -> ValidationResult:
    """Validate a single geometry CSV (2 header rows, data from row 3).

    :param path: CSV file to validate.
    :param role: Canonical geometry role (controls the empty-allowed rule).
    :returns: :class:`ValidationResult` describing success or the first error.
    """
    if path.suffix.lower() != ".csv":
        return ValidationResult(False, "Only .csv files are accepted.")
    if not path.is_file():
        return ValidationResult(False, f"Filepath not found: {path}")
    try:
        first_three = _read_first_rows(path, 3)
    except OSError as exc:
        return ValidationResult(False, f"Could not read file: {exc}")

    if len(first_three) < 2:
        return ValidationResult(False, "File must have at least 2 header rows.")

    has_data = False
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=";")
        for i, row in enumerate(reader):
            if i < 2:
                continue
            if any((cell or "").strip() for cell in row):
                has_data = True
                break

    if not has_data and role not in GEOMETRY_MAY_BE_EMPTY:
        return ValidationResult(False, "No data rows found (data must start on row 3).")

    return ValidationResult(True, "Empty (headers only)" if not has_data else "OK")


def nodes_z_range(path: Path) -> Tuple[float, float]:
    """Return ``(z_min, z_max)`` from a Nodes CSV using global coordinates.

    Uses the same global ``X, Y, Z`` columns as the rest of the pipeline so the
    Z-range and per-surface heights stay consistent.

    :param path: Nodes CSV path.
    :returns: Smallest and largest global Z encountered.
    :raises ValueError: When no valid Z value can be parsed.
    """
    from wall_forces.wall_geometry_io import load_nodes

    nodes = load_nodes(path)
    zs = [xyz[2] for xyz in nodes.values()]
    if not zs:
        raise ValueError("No global Z values found in the Nodes CSV.")
    return min(zs), max(zs)


# ---------------------------------------------------------------------------
# Results CSV validation
# ---------------------------------------------------------------------------


def results_name_ok(path: Path) -> bool:
    """Return ``True`` when the results filename matches the expected keywords.

    Accepts a name containing both ``Surfaces`` and ``Grid Points`` (English) or
    either ``Flächen``/``Flaechen`` or ``Netzknoten`` (German).

    :param path: Candidate results CSV path.
    :returns: Whether the filename is acceptable.
    """
    name = path.name.lower()
    if "surfaces" in name and "grid points" in name:
        return True
    if "flächen" in name or "flaechen" in name:
        return True
    if "netzknoten" in name:
        return True
    return False


def _norm_header(cell: str) -> str:
    """Normalise a header cell for comparison (strip + lower + de-underscore)."""
    return (cell or "").strip().lower().replace("_", "")


def validate_results_csv(path: Path) -> ValidationResult:
    """Validate the results CSV name and its second-row headers.

    :param path: Results CSV path.
    :returns: :class:`ValidationResult` describing success or the error.
    """
    if path.suffix.lower() != ".csv":
        return ValidationResult(False, "Only .csv files are accepted.")
    if not path.is_file():
        return ValidationResult(False, f"Filepath not found: {path}")
    if not results_name_ok(path):
        return ValidationResult(
            False,
            "Name must contain 'Surfaces' and 'Grid Points' "
            "(or 'Flächen' / 'Netzknoten').",
        )
    try:
        rows = _read_first_rows(path, 2)
    except OSError as exc:
        return ValidationResult(False, f"Could not read file: {exc}")
    if len(rows) < 2:
        return ValidationResult(False, "File must have 2 header rows.")

    header = [_norm_header(c) for c in rows[1]]
    expected = [_norm_header(c) for c in RESULTS_EXPECTED_HEADERS]
    required = [tok for tok in expected if tok]
    missing = [tok for tok in required if tok not in header]
    if missing:
        return ValidationResult(
            False,
            "Second header row is missing columns: " + ", ".join(missing) + ".",
        )
    return ValidationResult(True, "OK")


def validate_exposition_csv(path: Path) -> ValidationResult:
    """Validate exposition-class CSV (same layout as the Surfaces geometry export).

    Two header rows; data from row 3. Must contain at least one surface row.
    No filename check is applied.

    :param path: Exposition class CSV path.
    :returns: :class:`ValidationResult` describing success or the first error.
    """
    return validate_geometry_csv(path, "Surfaces")


def exposition_surface_ids(path: Path) -> set[int]:
    """Return Fläche numbers listed in an exposition-class CSV.

    :param path: Exposition class CSV (Surfaces export layout).
    :returns: Set of surface numbers parsed from the file.
    """
    from wall_forces.wall_geometry_io import load_surface_line_ids

    return set(load_surface_line_ids(path).keys())


# ---------------------------------------------------------------------------
# Geometry staging & derived quantities
# ---------------------------------------------------------------------------


def stage_geometry(state: AppState, work_dir: Path) -> Path:
    """Copy uploaded geometry files into ``work_dir`` under canonical names.

    :param state: Application state holding uploaded geometry paths.
    :param work_dir: Destination directory (created if needed).
    :returns: The geometry directory containing ``Nodes.csv`` etc.
    """
    geom_dir = work_dir / "wall_geometry"
    geom_dir.mkdir(parents=True, exist_ok=True)
    for role, src in state.geometry_files.items():
        shutil.copyfile(src, geom_dir / f"{role}.csv")
    return geom_dir


def per_surface_heights(state: AppState) -> Dict[int, float]:
    """Compute each surface's top-to-bottom height from the geometry CSVs.

    Height is ``max(Z) - min(Z)`` over the surface's boundary nodes, rounded to
    two decimals.

    :param state: Application state with uploaded geometry files.
    :returns: Mapping of Fläche number to its height in metres.
    """
    from wall_forces.wall_geometry_io import (
        chain_line_nodes,
        load_lines,
        load_nodes,
        load_surface_line_ids,
        nodes_to_xyz,
    )

    nodes = load_nodes(state.geometry_files["Nodes"])
    lines = load_lines(state.geometry_files["Lines"])
    surface_line_ids = load_surface_line_ids(state.geometry_files["Surfaces"])

    heights: Dict[int, float] = {}
    for flaeche, line_ids in surface_line_ids.items():
        node_ids = chain_line_nodes(line_ids, lines)
        boundary = nodes_to_xyz(node_ids, nodes)
        if len(boundary) < 2:
            continue
        zs = [p[2] for p in boundary]
        heights[flaeche] = round(max(zs) - min(zs), 1)
    return heights


def distinct_heights(state: AppState) -> List[float]:
    """Return the sorted distinct surface heights (descending).

    :param state: Application state with uploaded geometry files.
    :returns: Sorted list of unique heights in metres (largest first).
    """
    values = set(per_surface_heights(state).values())
    return sorted(values, reverse=True)


def surface_roles(state: AppState) -> Dict[int, str]:
    """Return ``Inner``/``Outer`` for every surface based on the exposition CSV.

    When no exposition CSV is provided, every surface defaults to ``Inner``.
    The exposition CSV lists surfaces of the chosen role; all others take the
    opposite role.

    :param state: Application state.
    :returns: Mapping of Fläche number to ``Inner`` or ``Outer``.
    """
    all_heights = per_surface_heights(state)
    if state.exposition_csv is None or state.exposition_role is None:
        return {fl: "Inner" for fl in all_heights}

    listed = exposition_surface_ids(state.exposition_csv)

    listed_role = state.exposition_role
    other_role = "Outer" if listed_role == "Inner" else "Inner"
    return {
        fl: (listed_role if fl in listed else other_role) for fl in all_heights
    }


def heights_grouped(state: AppState) -> Dict[Optional[str], List[float]]:
    """Return distinct surface heights, split by role when exposition is set.

    :param state: Application state.
    :returns: Mapping of role (``Inner``/``Outer``/``None``) to sorted heights
        (largest first).
    """
    heights = per_surface_heights(state)
    if state.exposition_csv is None:
        return {None: sorted(set(heights.values()), reverse=True)}

    roles = surface_roles(state)
    inner = {heights[fl] for fl, role in roles.items() if role == "Inner"}
    outer = {heights[fl] for fl, role in roles.items() if role == "Outer"}
    return {
        "Inner": sorted(inner, reverse=True),
        "Outer": sorted(outer, reverse=True),
    }


def force_values_for_plots(state: AppState) -> List[float]:
    """Return force values for the selected component/case (signed, not absolute).

    :param state: Application state with a results CSV and force selection.
    :returns: Values used for histogram and mesh scale preview; empty when unavailable.
    """
    if state.results_csv is None:
        return []
    from wall_forces.csv_io import iter_force_values_streaming

    vt = state.force_case.lower()
    fk = state.force_component
    try:
        return iter_force_values_streaming(state.results_csv, vt, fk)
    except ValueError:
        return []


def plot_mesh_scale_limits(
    state: AppState,
    lower_percentile: Optional[float] = None,
    upper_percentile: Optional[float] = None,
) -> Tuple[float, float]:
    """Compute rounded mesh color limits for plot generation.

    Prefers absolute :attr:`AppState.plot_scale_vmin` /
    :attr:`AppState.plot_scale_vmax` when both are set; otherwise uses
    percentiles (from arguments or the state).

    :param state: Application state with results and force selection.
    :param lower_percentile: Optional lower percentile override.
    :param upper_percentile: Optional upper percentile override.
    :returns: ``(vmin, vmax)`` rounded to the nearest 10.
    :raises ValueError: When no force values are available.
    """
    if (
        state.plot_scale_vmin is not None
        and state.plot_scale_vmax is not None
        and lower_percentile is None
        and upper_percentile is None
    ):
        from wall_forces.plots.common import rounded_mesh_color_limits

        return rounded_mesh_color_limits(
            float(state.plot_scale_vmin), float(state.plot_scale_vmax)
        )

    if state.results_csv is None:
        raise ValueError("No results CSV uploaded.")
    from wall_forces.surface_set_plotting import (
        compute_shared_mesh_scale,
        parse_force_mesh_spec,
    )

    lo = (
        float(lower_percentile)
        if lower_percentile is not None
        else float(state.plot_scale_lo_pct)
    )
    hi = (
        float(upper_percentile)
        if upper_percentile is not None
        else float(state.plot_scale_hi_pct)
    )
    force_mesh = f"{state.force_component}_{state.force_case.lower()}"
    fk, vt = parse_force_mesh_spec(force_mesh)
    return compute_shared_mesh_scale(
        state.results_csv,
        vt,
        fk,
        lower_percentile=lo,
        upper_percentile=hi,
        use_absolute=False,
    )


def resolve_mesh_scale_limits(state: AppState) -> Tuple[float, float]:
    """Return rounded mesh color limits from absolute values or percentiles.

    :param state: Application state.
    :returns: ``(vmin, vmax)`` for mesh plots.
    """
    return plot_mesh_scale_limits(state)

def lowest_ny_min(results_csv: Path) -> float:
    """Return the lowest ``n_y`` min value across the results CSV.

    :param results_csv: Results (grid-point forces) CSV path.
    :returns: The minimum ``n_y`` value found for the ``min`` case.
    :raises ValueError: When no ``n_y`` min values are present.
    """
    from wall_forces.csv_io import iter_force_values_streaming

    values = iter_force_values_streaming(results_csv, "min", "n_y")
    if not values:
        raise ValueError("No n_y min values found in the results CSV.")
    return float(min(values))


# ---------------------------------------------------------------------------
# Output generation
# ---------------------------------------------------------------------------


def height_key(role: Optional[str], height: float) -> str:
    """Build the string key used to identify a draggable height item.

    :param role: ``Inner``/``Outer`` when exposition split is active, else ``None``.
    :param height: Surface height in metres.
    :returns: Stable string key (e.g. ``Inner|3.0`` or ``3.0``).
    """
    if role:
        return f"{role}|{height:.1f}"
    return f"{height:.1f}"


#: Backwards-compatible private alias.
_height_key = height_key


@dataclass
class OutputSelection:
    """User selections from the Outputs tab.

    :param excel: Whether to generate the Excel summary.
    :param top_views: Whether to generate top-view plots.
    :param top_view_levels: Level names to include in top views (empty = none).
    :param surfaces: Whether to generate per-surface elevation plots.
    :param surfaces_all: ``True`` for all surfaces, ``False`` for a specific list.
    :param specific_surfaces: Explicit Fläche numbers when ``surfaces_all`` is ``False``.
    :param surface_sets: Whether to generate surface-set plots (needs the CSV).
    """

    excel: bool = False
    top_views: bool = False
    top_view_levels: List[str] = field(default_factory=list)
    surfaces: bool = False
    surfaces_all: bool = True
    specific_surfaces: List[int] = field(default_factory=list)
    surface_sets: bool = False


def generate_outputs(
    state: AppState,
    selection: OutputSelection,
    output_dir: Path,
    progress=None,
) -> Tuple[List[Path], List[str]]:
    """Run the selected outputs and return produced files plus messages.

    :param state: Fully-populated application state.
    :param selection: Output choices from the Outputs tab.
    :param output_dir: Directory where results are written.
    :param progress: Optional callable ``progress(message: str)`` for status text.
    :returns: ``(written_paths, messages)``.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    # Plotters expect Nodes.csv / Lines.csv / … under fixed names. Stage into a
    # system temp dir (not the user output folder) and discard after the run.
    staging = tempfile.TemporaryDirectory(prefix="rfem_csv_")
    try:
        work_dir = Path(staging.name)
        state.work_dir = work_dir
        geom_dir = stage_geometry(state, work_dir)
        return _generate_outputs_body(
            state, selection, output_dir, geom_dir, progress
        )
    finally:
        state.work_dir = None
        staging.cleanup()


def _generate_outputs_body(
    state: AppState,
    selection: OutputSelection,
    output_dir: Path,
    geom_dir: Path,
    progress=None,
) -> Tuple[List[Path], List[str]]:
    """Inner body of :func:`generate_outputs` (runs while staging exists)."""

    def _log(msg: str) -> None:
        if progress is not None:
            progress(msg)

    written: List[Path] = []
    messages: List[str] = []
    height_fraction = state.height_pct / 100.0

    if selection.excel:
        _log("Building Excel summary…")
        try:
            xlsx = _write_ui_excel(state, output_dir / "wall_forces_summary.xlsx")
            written.append(xlsx)
            messages.append(f"Excel summary: {xlsx.name}")
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI
            messages.append(f"Excel failed: {exc}")

    if selection.surfaces:
        _log("Rendering surface elevation plots…")
        try:
            from wall_forces.surface_set_plotting import (
                force_mesh_use_absolute,
                parse_force_mesh_spec,
                plot_listed_surfaces,
            )

            heights = per_surface_heights(state)
            if selection.surfaces_all:
                surface_ids = sorted(heights.keys())
            else:
                surface_ids = sorted(set(selection.specific_surfaces))
            force_mesh = f"{state.force_component}_{state.force_case.lower()}"
            fk, vt = parse_force_mesh_spec(force_mesh)
            mesh_abs = force_mesh_use_absolute(fk, vt)
            vmin, vmax = resolve_mesh_scale_limits(state)
            color_by_role = state.exposition_csv is not None
            if color_by_role:
                roles = surface_roles(state)
                surfaces = [
                    (fl, roles.get(fl, "Inner").lower()) for fl in surface_ids
                ]
            else:
                # No exposition → do not assign Inner/Outer; labels stay black.
                surfaces = [(fl, "") for fl in surface_ids]
            paths = plot_listed_surfaces(
                surfaces,
                state.results_csv,
                output_dir / "surface_plots",
                height_fraction_min=height_fraction,
                end_offset_m=state.edge_distance_m,
                min_width_for_ends_m=state.min_wall_width_m,
                geometry_dir=geom_dir,
                force_mesh=force_mesh,
                mesh_vmin=vmin,
                mesh_vmax=vmax,
                mesh_use_absolute=mesh_abs,
                color_by_role=color_by_role,
                mesh_cmap=state.plot_cmap,
                building_levels=ui_building_levels(state),
                z_negative=state.z_negative,
            )
            written.extend(paths)
            messages.append(f"Surface plots: {len(paths)} file(s)")
        except Exception as exc:  # noqa: BLE001
            messages.append(f"Surface plots failed: {exc}")

    if selection.top_views:
        _log("Rendering top-view plots…")
        if not selection.top_view_levels:
            messages.append("Top views skipped: no levels selected.")
        else:
            try:
                paths = _run_top_views(
                    state,
                    geom_dir,
                    output_dir / "top_views",
                    levels=selection.top_view_levels,
                )
                written.extend(paths)
                messages.append(f"Top views: {len(paths)} file(s)")
            except Exception as exc:  # noqa: BLE001
                messages.append(f"Top views failed: {exc}")

    if selection.surface_sets:
        _log("Rendering surface-set plots…")
        if state.surface_sets_csv is None:
            messages.append("Surface-set plots skipped: no Surface Sets CSV uploaded.")
        else:
            try:
                paths = _run_surface_set_plots(
                    state,
                    geom_dir,
                    output_dir / "surface_set_plots",
                )
                written.extend(paths)
                messages.append(f"Surface-set plots: {len(paths)} file(s)")
            except Exception as exc:  # noqa: BLE001
                messages.append(f"Surface-set plots failed: {exc}")

    _log("Done.")
    return written, messages


def _outer_surface_ids(state: AppState) -> set:
    """Return the set of outer Fläche numbers from the exposition CSV.

    The exposition CSV lists surfaces of the chosen role. When the user chose
    ``Outer``, those IDs are outer walls. When they chose ``Inner``, every other
    surface in the geometry is treated as outer.

    :param state: Application state.
    :returns: Set of Fläche numbers flagged as outer (empty when not applicable).
    """
    if state.exposition_csv is None or state.exposition_role is None:
        return set()
    listed = exposition_surface_ids(state.exposition_csv)
    if state.exposition_role == "Outer":
        return listed
    try:
        all_ids = set(per_surface_heights(state).keys())
    except Exception:  # noqa: BLE001 - geometry may be incomplete
        return set()
    return all_ids - listed


def _role_for_surface(state: AppState, flaeche: int, outer_ids: set) -> str:
    """Return ``Inner``/``Outer`` for a surface based on exposition data.

    :param state: Application state.
    :param flaeche: Fläche number.
    :param outer_ids: Precomputed set of outer Fläche numbers.
    :returns: ``Outer`` when the surface is listed as outer, else ``Inner``.
    """
    if flaeche in outer_ids:
        return "Outer"
    return "Inner"


def _grouping_for(state: AppState, role: Optional[str], height: float) -> Optional[Grouping]:
    """Return the grouping whose height range contains ``height``.

    When multiple groupings match, the narrowest range wins. When exposition
    split is active, only groupings with a matching ``role`` are considered.

    :param state: Application state.
    :param role: ``Inner``/``Outer`` when exposition split is active, else ``None``.
    :param height: Surface height in metres.
    :returns: Matching :class:`Grouping` or ``None``.
    """
    split_roles = state.exposition_csv is not None
    matches: List[Tuple[float, Grouping]] = []
    for grp in state.groupings:
        if grp.height_min_m - 1e-6 <= height <= grp.height_max_m + 1e-6:
            if split_roles and not grp.applies_to_role(role):
                continue
            span = grp.height_max_m - grp.height_min_m
            matches.append((span, grp))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0])
    return matches[0][1]


def covered_height_pairs(state: AppState) -> set[tuple[Optional[str], float]]:
    """Return ``(role, height)`` pairs already covered by a grouping.

    :param state: Application state.
    :returns: Set of covered role/height combinations.
    """
    covered: set[tuple[Optional[str], float]] = set()
    try:
        grouped = heights_grouped(state)
    except Exception:  # noqa: BLE001 - geometry may be incomplete
        return covered
    for role, heights in grouped.items():
        for height in heights:
            if _grouping_for(state, role, height) is not None:
                covered.add((role, height))
    return covered


def validate_grouping_coverage(state: AppState) -> Optional[str]:
    """Return an error when wall heights lack a valid grouping, else ``None``.

    Every distinct height (per Inner/Outer when exposition is set) must fall
    inside at least one grouping's height range with a matching role. Each
    grouping must also have a valid subgroup chain.

    :param state: Application state.
    :returns: Human-readable error, or ``None`` when coverage is complete.
    """
    if not state.groupings:
        return "Create at least one grouping."

    lowest = state.lowest_ny_min if state.lowest_ny_min is not None else -10000.0
    split_roles = state.exposition_csv is not None
    for grp in state.groupings:
        err = validate_subgroup_chain(grp.subgroups, lowest)
        if err:
            return f"{grp.name}: {err}"
        if split_roles and not grp.inner and not grp.outer:
            return f"{grp.name}: select Inner and/or Outer."

    try:
        grouped = heights_grouped(state)
    except Exception:  # noqa: BLE001 - geometry may be incomplete
        return "Upload geometry to validate grouping coverage."

    uncovered: List[str] = []
    for role, heights in grouped.items():
        for height in heights:
            if _grouping_for(state, role, height) is None:
                if role is not None:
                    uncovered.append(f"{role} {height:.1f} m")
                else:
                    uncovered.append(f"{height:.1f} m")
    if uncovered:
        return "Uncovered wall heights: " + ", ".join(uncovered)
    return None


def excel_summary_headers(state: AppState) -> List[str]:
    """Return localized Excel summary column headers.

    When no exposition CSV is uploaded, the Inner/Outer column is omitted.
    When a Surface Sets CSV is uploaded, Position is included; if at least one
    set name matches ``XXX Wandansicht YY``, Location / Bereich is included too.
    Floor / Geschoss always comes from the Inputs-tab levels.

    :param state: Application state (language, force component, height %).
    :returns: Ordered header labels for the walls sheet (without Notes).
    """
    force_col = f"min {state.force_component} (at {state.height_pct}%)"
    split_roles = state.exposition_csv is not None
    include_sets = state.surface_sets_csv is not None
    split_location = False
    if include_sets:
        _, split_location = _surface_set_location_position_lookups(state)
    if state.output_language == "German":
        headers = ["Flächenummer"]
        if split_roles:
            headers.append("Innen/Außen")
        if include_sets:
            if split_location:
                headers.append("Bereich")
            headers.append("Position")
        headers.extend(
            [
                "Wandhöhe",
                "Geschoss",
                "Wandgruppe",
                "Untergruppe",
                "Grundbewehrung",
                "Wandstärke",
                force_col,
                "Maßgebend",
            ]
        )
        return headers
    headers = ["Surface Number"]
    if split_roles:
        headers.append("Inner/Outer")
    if include_sets:
        if split_location:
            headers.append("Location")
        headers.append("Position")
    headers.extend(
        [
            "Wall Height",
            "Floor",
            "Grouping",
            "Sub Group",
            "Reinforcement",
            "Thickness",
            force_col,
            "Critical",
        ]
    )
    return headers


def _surface_set_location_position_lookups(
    state: AppState,
) -> Tuple[Dict[int, Tuple[str, str]], bool]:
    """Map Fläche → ``(location, position)`` from the Surface Sets CSV Names.

    When at least one Name matches ``XXX Wandansicht YY``, ``split_location`` is
    True and matching names become Location=``XXX``, Position=``Wandansicht YY``.
    Non-matching names keep an empty Location and the full Name as Position.
    When no names match that pattern, Location is unused and Position is the
    full Name for every surface.

    When a surface appears in more than one set, the first Name wins.

    :param state: Application state with optional ``surface_sets_csv``.
    :returns: ``(lookup, split_location)``.
    """
    if state.surface_sets_csv is None:
        return {}, False
    from location_maker import load_named_surface_sets, parse_wandansicht_parts

    try:
        named_sets = load_named_surface_sets(state.surface_sets_csv)
    except (OSError, ValueError, csv.Error):
        return {}, False

    split_location = any(
        parse_wandansicht_parts(named.name) is not None for named in named_sets
    )
    lookup: Dict[int, Tuple[str, str]] = {}
    for named in named_sets:
        parts = parse_wandansicht_parts(named.name) if split_location else None
        if parts is not None:
            location, position = parts
        else:
            location, position = ("", named.name)
        for flaeche in named.flaechen:
            lookup.setdefault(int(flaeche), (location, position))
    return lookup, split_location


def _surface_set_position_lookup(state: AppState) -> Dict[int, str]:
    """Map Fläche number → Position string from the Surface Sets CSV.

    :param state: Application state with optional ``surface_sets_csv``.
    :returns: Lookup dict (empty when no surface-sets file is set).
    """
    lookup, _split = _surface_set_location_position_lookups(state)
    return {fl: position for fl, (_loc, position) in lookup.items()}


def _mark_critical_walls(rows: List[dict], *, use_location: bool, use_role: bool) -> None:
    """Flag the governing wall within each critical band.

    Hierarchy: location (optional) → level → inner/outer (optional) → subgroup.
    Critical = lowest ``min_n_y`` in that band (tie-break: smaller surface number).
    Rows without a subgroup stay non-critical.

    :param rows: Summary row dicts (mutated in place).
    :param use_location: Include Location/Bereich in the band key when True.
    :param use_role: Include Inner/Outer in the band key when True.
    """
    by_band: Dict[tuple, List[dict]] = {}
    for row in rows:
        sg = row.get("sub_group")
        if sg == "" or sg is None:
            row["critical"] = False
            continue
        level = str(row.get("floor") or "").strip()
        key_parts: list = []
        if use_location:
            key_parts.append(str(row.get("location") or "").strip())
        key_parts.append(level)
        if use_role:
            key_parts.append(str(row.get("role") or "").strip())
        key_parts.append(int(sg))
        key = tuple(key_parts)
        by_band.setdefault(key, []).append(row)

    for group in by_band.values():
        crit = min(group, key=lambda r: (float(r["min_n_y"]), int(r["surface"])))
        crit_surface = crit["surface"]
        for row in group:
            row["critical"] = row["surface"] == crit_surface


def build_excel_summary_rows(state: AppState) -> Tuple[List[str], List[dict]]:
    """Build Excel-equivalent summary headers and row dicts for the UI/table.

    :param state: Application state (geometry, results, groupings, exposition).
    :returns: ``(headers, rows)`` where each row includes display fields plus
        ``surface`` / ``critical`` for plotting and filtering.
    :raises FileNotFoundError: When results or geometry are missing.
    """
    from wall_forces.csv_io import load_walls_streaming
    from wall_forces.summary_compute import build_wall_summary_for_surface

    if state.results_csv is None:
        raise FileNotFoundError("Results CSV is required.")
    if not state.geometry_complete():
        raise FileNotFoundError("Geometry CSVs are required.")

    heights = per_surface_heights(state)
    surface_ids = sorted(heights.keys())
    outer_ids = _outer_surface_ids(state)
    split_roles = state.exposition_csv is not None
    include_sets = state.surface_sets_csv is not None
    set_lookup: Dict[int, Tuple[str, str]] = {}
    split_location = False
    if include_sets:
        set_lookup, split_location = _surface_set_location_position_lookups(state)
    height_fraction = state.height_pct / 100.0
    yes_label = "ja" if state.output_language == "German" else "yes"
    no_label = "nein" if state.output_language == "German" else "no"

    walls_min = load_walls_streaming(
        state.results_csv, "min", "n_y", allow_flaechen=set(surface_ids)
    )

    rows_out: List[dict] = []
    for flaeche in surface_ids:
        wrows = walls_min.get(flaeche)
        if not wrows:
            continue
        summary = build_wall_summary_for_surface(
            flaeche,
            wrows,
            "min",
            height_fraction,
            state.edge_distance_m,
            state.min_wall_width_m,
            [],
            allow_unclassified=True,
            plan_location="UI",
            building_levels=ui_building_levels(state),
        )
        if summary is None:
            continue
        role = _role_for_surface(state, flaeche, outer_ids) if split_roles else None
        grouping = _grouping_for(state, role, heights[flaeche])
        sub_group = grouping.subgroup_for_value(summary.final_value) if grouping else None
        reinf = ""
        thickness: object = ""
        if grouping and sub_group is not None:
            for sg in grouping.subgroups:
                if sg.index == sub_group:
                    reinf = sg.reinforcement
                    thickness = sg.thickness_cm
                    break
        floor = summary.level
        row: dict = {
            "surface": flaeche,
            "role": role or "",
            "height": heights[flaeche],
            "floor": floor,
            "grouping": grouping.name if grouping else "",
            "sub_group": sub_group if sub_group is not None else "",
            "reinforcement": reinf,
            "thickness_cm": thickness,
            "min_n_y": round(summary.final_value, 1),
            "critical": False,
            "location": "",
            "position": "",
        }
        if include_sets:
            location, position = set_lookup.get(flaeche, ("", ""))
            row["location"] = location
            row["position"] = position
        rows_out.append(row)

    _mark_critical_walls(
        rows_out,
        use_location=split_location,
        use_role=split_roles,
    )

    if split_roles:
        rows_out.sort(key=lambda r: (str(r["role"]), -float(r["height"]), r["surface"]))
    else:
        rows_out.sort(key=lambda r: (-float(r["height"]), r["surface"]))

    for row in rows_out:
        row["critical_label"] = yes_label if row["critical"] else no_label

    return excel_summary_headers(state), rows_out


def excel_row_display_values(state: AppState, row: dict) -> List[object]:
    """Return one summary row as ordered cell values matching Excel headers.

    :param state: Application state (controls whether Inner/Outer is included).
    :param row: Row dict from :func:`build_excel_summary_rows`.
    :returns: Cell values in header order (without the Excel-only Notes column).
    """
    split_roles = state.exposition_csv is not None
    include_sets = state.surface_sets_csv is not None
    split_location = False
    if include_sets:
        _, split_location = _surface_set_location_position_lookups(state)
    values: List[object] = [row["surface"]]
    if split_roles:
        values.append(row["role"])
    if include_sets:
        if split_location:
            values.append(row.get("location", ""))
        values.append(row.get("position", ""))
    values.extend(
        [
            row["height"],
            row.get("floor", ""),
            row["grouping"],
            row["sub_group"],
            row["reinforcement"],
            row["thickness_cm"],
            row["min_n_y"],
            row.get("critical_label", ""),
        ]
    )
    return values


def _write_ui_excel(state: AppState, out_xlsx: Path) -> Path:
    """Write a one-row-per-surface Excel using the UI grouping model.

    Always appends a blank Notes / Bemerkung column at the end.

    :param state: Application state (geometry, results, groupings, exposition).
    :param out_xlsx: Destination ``.xlsx`` path.
    :returns: The written path.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font

    headers, rows_out = build_excel_summary_rows(state)
    notes_header = "Bemerkung" if state.output_language == "German" else "Notes"
    excel_headers = list(headers) + [notes_header]

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "walls"
    sheet.append(excel_headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows_out:
        sheet.append(list(excel_row_display_values(state, row)) + [""])
    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out_xlsx)
    return out_xlsx


def _write_outer_surfaces_csv(state: AppState, dest: Path) -> Path:
    """Write an ``OutsideSurfaces``-style CSV from the exposition data.

    :param state: Application state.
    :param dest: Destination CSV path.
    :returns: The written path.
    """
    outer_ids = _outer_surface_ids(state)
    with open(dest, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(["Fläche"])
        for fl in sorted(outer_ids):
            writer.writerow([fl])
    return dest


def classify_level_from_ui(z: float, levels: Sequence[LevelRow]) -> str:
    """Map global Z to a UI-defined building level.

    Uses the same storey-band rule as :func:`wall_forces.classification.classify_building_level`:
    each level's ``start_height`` is the upper slab of that storey
    ``(elevation below, start_height]``.

    :param z: Global Z coordinate [m].
    :param levels: Levels table from the Inputs tab.
    :returns: Matching level name, or ``"unknown"`` when no levels are defined.
    """
    from wall_forces.classification import classify_building_level

    return classify_building_level(z, ui_building_levels_from_rows(levels))


def ui_building_levels_from_rows(
    levels: Sequence[LevelRow],
) -> List[Tuple[str, float]]:
    """Convert Inputs-tab level rows to ``(name, start_height)`` pairs.

    :param levels: Levels table rows.
    :returns: Non-empty named levels as elevation table for classification/plots.
    """
    return [
        (lvl.name.strip(), float(lvl.start_height))
        for lvl in levels
        if lvl.name.strip()
    ]


def ui_building_levels(state: AppState) -> List[Tuple[str, float]]:
    """Return the UI levels table for plot/summary classification.

    :param state: Application state.
    :returns: ``(name, start_height)`` pairs from :attr:`AppState.levels`.
    """
    return ui_building_levels_from_rows(state.levels)


def _thickness_for_surface(
    state: AppState,
    *,
    role: Optional[str],
    height_m: float,
    force_value: float,
) -> object:
    """Return wall thickness [cm] from the height-based grouping, or ``""``.

    :param state: Application state with groupings.
    :param role: ``Inner``/``Outer`` when exposition split is active, else ``None``.
    :param height_m: Wall height in metres.
    :param force_value: Critical ``n_y`` min force [kN/m] for subgroup selection.
    :returns: Thickness in cm, or ``""`` when unassigned.
    """
    grouping = _grouping_for(state, role, height_m)
    if grouping is None:
        return ""
    sub_group = grouping.subgroup_for_value(force_value)
    if sub_group is None:
        return ""
    for sg in grouping.subgroups:
        if sg.index == sub_group:
            return sg.thickness_cm
    return ""


def _collect_top_view_records(state: AppState) -> List[dict]:
    """Build top-view wall records from results + geometry + UI groupings.

    Does not require surface sets. Each record has plan polyline, UI level name,
    and thickness from the height-based grouping that applies to the wall.

    :param state: Application state (geometry, results, levels, groupings).
    :returns: List of plot records for :func:`top_view_plots.write_top_view_plots`.
    """
    from wall_forces.csv_io import load_walls_streaming
    from wall_forces.geometry import build_lateral_profile
    from wall_forces.summary_compute import build_wall_summary_for_surface

    heights = per_surface_heights(state)
    surface_ids = sorted(heights.keys())
    if not surface_ids:
        return []

    outer_ids = _outer_surface_ids(state)
    split_roles = state.exposition_csv is not None
    height_fraction = state.height_pct / 100.0

    walls_min = load_walls_streaming(
        state.results_csv, "min", "n_y", allow_flaechen=set(surface_ids)
    )

    records: List[dict] = []
    for flaeche in surface_ids:
        wrows = walls_min.get(flaeche)
        if not wrows:
            continue
        summary = build_wall_summary_for_surface(
            flaeche,
            wrows,
            "min",
            height_fraction,
            state.edge_distance_m,
            state.min_wall_width_m,
            [],
            allow_unclassified=True,
            plan_location="UI",
            building_levels=ui_building_levels(state),
        )
        if summary is None:
            continue

        poly, _cum, _width = build_lateral_profile(wrows)
        if len(poly) < 2:
            continue

        level = classify_level_from_ui(summary.z_target, state.levels)
        role = _role_for_surface(state, flaeche, outer_ids) if split_roles else None
        thickness = _thickness_for_surface(
            state,
            role=role,
            height_m=heights[flaeche],
            force_value=summary.final_value,
        )
        records.append(
            {
                "surface": flaeche,
                "location": "",
                "level": level,
                "thickness_cm": thickness,
                "polyline": poly,
            }
        )
    return records


def _run_top_views(
    state: AppState,
    geom_dir: Path,
    out_dir: Path,
    *,
    levels: Optional[List[str]] = None,
) -> List[Path]:
    """Generate top-view plots: one PNG per selected building level.

    Walls on the same UI level are drawn as X–Y polylines. Line width/colour
    follow the thickness from the height-based grouping (same as Excel).

    :param state: Application state (geometry, results, levels, groupings).
    :param geom_dir: Staged geometry directory (unused; kept for call-site parity).
    :param out_dir: Output directory for PNGs.
    :param levels: Optional level-name filter; ``None`` includes all levels.
    :returns: List of written PNG paths.
    """
    del geom_dir  # geometry is read via state.geometry_files
    from top_view_plots import write_top_view_plots

    if state.results_csv is None:
        raise FileNotFoundError("Results CSV is required for top-view plots.")

    records = _collect_top_view_records(state)
    elevations = {
        lvl.name.strip(): float(lvl.start_height)
        for lvl in state.levels
        if lvl.name.strip()
    }
    return write_top_view_plots(
        records,
        out_dir,
        levels=levels,
        level_elevations=elevations,
    )


def _run_surface_set_plots(
    state: AppState,
    geom_dir: Path,
    out_dir: Path,
) -> List[Path]:
    """Generate one geometry + force-mesh plot pair per Surface Sets CSV Name.

    The app has no location / set-number concept: each CSV row is identified only
    by its Name (column 2) and Surfaces list (column 3).

    :param state: Application state (requires a surface-sets CSV).
    :param geom_dir: Staged geometry directory.
    :param out_dir: Output directory for PNGs.
    :returns: List of written PNG paths.
    """
    from location_maker import load_named_surface_sets
    from wall_forces.surface_set_plotting import (
        force_mesh_use_absolute,
        parse_force_mesh_spec,
        plot_surface_set,
        surfaces_for_named_set,
    )

    if state.surface_sets_csv is None:
        raise FileNotFoundError("Surface Sets CSV is required for surface-set plots.")

    named_sets = load_named_surface_sets(state.surface_sets_csv)
    force_mesh = f"{state.force_component}_{state.force_case.lower()}"
    fk, vt = parse_force_mesh_spec(force_mesh)
    mesh_abs = force_mesh_use_absolute(fk, vt)
    vmin, vmax = resolve_mesh_scale_limits(state)
    color_by_role = state.exposition_csv is not None
    outer_ids = _outer_surface_ids(state) if color_by_role else set()

    written: List[Path] = []
    for named in named_sets:
        surfaces = surfaces_for_named_set(
            named.flaechen,
            outer_ids=outer_ids,
            color_by_role=color_by_role,
        )
        if not surfaces:
            continue
        written.extend(
            plot_surface_set(
                surfaces,
                state.results_csv,
                out_dir,
                title=named.name,
                height_fraction_min=state.height_pct / 100.0,
                end_offset_m=state.edge_distance_m,
                min_width_for_ends_m=state.min_wall_width_m,
                geometry_dir=geom_dir,
                force_mesh=force_mesh,
                mesh_vmin=vmin,
                mesh_vmax=vmax,
                mesh_use_absolute=mesh_abs,
                color_by_role=color_by_role,
                mesh_cmap=state.plot_cmap,
                building_levels=ui_building_levels(state),
                z_negative=state.z_negative,
            )
        )
    return written


def preview_surface_plots(
    state: AppState,
    flaeche: int,
    out_dir: Path,
) -> List[Path]:
    """Write geometry + force-mesh PNGs for one surface (quick-summary popup).

    :param state: Application state.
    :param flaeche: Surface number to plot.
    :param out_dir: Destination directory for temporary PNGs.
    :returns: Written PNG paths (geometry and/or mesh).
    """
    from wall_forces.surface_set_plotting import (
        force_mesh_use_absolute,
        parse_force_mesh_spec,
        plot_listed_surfaces,
    )

    if state.results_csv is None:
        raise FileNotFoundError("Results CSV is required.")
    if not state.geometry_complete():
        raise FileNotFoundError("Geometry CSVs are required.")

    with tempfile.TemporaryDirectory(prefix="rfem_csv_") as tmp:
        geom_dir = stage_geometry(state, Path(tmp))
        force_mesh = f"{state.force_component}_{state.force_case.lower()}"
        fk, vt = parse_force_mesh_spec(force_mesh)
        mesh_abs = force_mesh_use_absolute(fk, vt)
        vmin, vmax = resolve_mesh_scale_limits(state)
        color_by_role = state.exposition_csv is not None
        if color_by_role:
            roles = surface_roles(state)
            role = roles.get(flaeche, "Inner").lower()
        else:
            role = ""
        return plot_listed_surfaces(
            [(flaeche, role)],
            state.results_csv,
            out_dir,
            height_fraction_min=state.height_pct / 100.0,
            end_offset_m=state.edge_distance_m,
            min_width_for_ends_m=state.min_wall_width_m,
            geometry_dir=geom_dir,
            force_mesh=force_mesh,
            mesh_vmin=vmin,
            mesh_vmax=vmax,
            mesh_use_absolute=mesh_abs,
            color_by_role=color_by_role,
            mesh_cmap=state.plot_cmap,
            building_levels=ui_building_levels(state),
            z_negative=state.z_negative,
        )
