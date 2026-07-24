"""Session persistence: AppState as a dict saved under ``~/LTD_Tool``."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from gui.backend import AppState, Grouping, LevelRow, MESH_CMAP_CHOICES, Subgroup

SESSION_VERSION = 1
SESSIONS_DIR_NAME = "LTD_Tool"


def sessions_dir() -> Path:
    """Return ``C:/Users/<user>/LTD_Tool`` (or the OS equivalent of ``~/LTD_Tool``).

    :returns: Sessions directory path (created if missing).
    """
    path = Path.home() / SESSIONS_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_session_stem() -> str:
    """Return the default session file stem ``YYMMDD_LTD_Tool``.

    :returns: Date-prefixed default name without extension.
    """
    return datetime.now().strftime("%y%m%d") + "_LTD_Tool"


def default_session_path() -> Path:
    """Return a default save path under the sessions folder.

    :returns: ``~/LTD_Tool/YYMMDD_LTD_Tool.json``.
    """
    return sessions_dir() / f"{default_session_stem()}.json"


def _path_str(path: Optional[Path]) -> Optional[str]:
    return str(path) if path is not None else None


def _path_from(value: Any) -> Optional[Path]:
    if value is None or value == "":
        return None
    return Path(str(value))


def _finite_or_inf(value: Any) -> float:
    if value is None:
        return float("-inf")
    if isinstance(value, str) and value.lower() in ("-inf", "-infinity"):
        return float("-inf")
    if isinstance(value, str) and value.lower() in ("inf", "infinity", "+inf"):
        return float("inf")
    number = float(value)
    if math.isinf(number):
        return number
    return number


def _json_float(value: float) -> Any:
    if math.isinf(value):
        return "-inf" if value < 0 else "inf"
    return value


def state_to_dict(
    state: AppState,
    *,
    created: Optional[str] = None,
    modified: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Serialize application state (and optional UI extras) to a plain dict.

    File uploads are stored as absolute path strings. Edit-box / control values
    are stored as their current data.

    :param state: Shared application state.
    :param created: ISO creation timestamp (kept when re-saving).
    :param modified: ISO modification timestamp.
    :param extra: Optional extras (e.g. output folder / checkbox selections).
    :returns: JSON-serialisable session dictionary.
    """
    now = datetime.now().isoformat(timespec="seconds")
    data: Dict[str, Any] = {
        "version": SESSION_VERSION,
        "created": created or now,
        "modified": modified or now,
        "geometry_files": {
            role: str(path) for role, path in state.geometry_files.items()
        },
        "results_csv": _path_str(state.results_csv),
        "exposition_csv": _path_str(state.exposition_csv),
        "surface_sets_csv": _path_str(state.surface_sets_csv),
        "force_component": state.force_component,
        "force_case": state.force_case,
        "height_pct": state.height_pct,
        "extra_steps": state.extra_steps,
        "min_wall_width_m": state.min_wall_width_m,
        "edge_distance_m": state.edge_distance_m,
        "levels": [
            {"name": lvl.name, "start_height": lvl.start_height}
            for lvl in state.levels
        ],
        "exposition_role": state.exposition_role,
        "z_min": state.z_min,
        "z_max": state.z_max,
        "lowest_ny_min": state.lowest_ny_min,
        "output_language": state.output_language,
        "plot_scale_lo_pct": state.plot_scale_lo_pct,
        "plot_scale_hi_pct": state.plot_scale_hi_pct,
        "plot_scale_vmin": state.plot_scale_vmin,
        "plot_scale_vmax": state.plot_scale_vmax,
        "plot_cmap": state.plot_cmap,
        "z_negative": state.z_negative,
        "groupings": [
            {
                "name": g.name,
                "height_min_m": g.height_min_m,
                "height_max_m": g.height_max_m,
                "inner": g.inner,
                "outer": g.outer,
                "subgroups": [
                    {
                        "index": sg.index,
                        "lo": _json_float(sg.lo),
                        "hi": _json_float(sg.hi),
                        "reinforcement": sg.reinforcement,
                        "thickness_cm": sg.thickness_cm,
                    }
                    for sg in g.subgroups
                ],
            }
            for g in state.groupings
        ],
    }
    if extra:
        data.update(extra)
    return data


def state_from_dict(data: Dict[str, Any]) -> AppState:
    """Rebuild an :class:`AppState` from a session dictionary.

    :param data: Loaded session dict.
    :returns: Populated application state.
    """
    state = AppState()
    geometry = data.get("geometry_files") or {}
    if isinstance(geometry, dict):
        state.geometry_files = {
            str(role): Path(str(path))
            for role, path in geometry.items()
            if path
        }

    state.results_csv = _path_from(data.get("results_csv"))
    state.exposition_csv = _path_from(data.get("exposition_csv"))
    state.surface_sets_csv = _path_from(data.get("surface_sets_csv"))

    state.force_component = str(data.get("force_component") or "n_y")
    state.force_case = str(data.get("force_case") or "Min")
    state.height_pct = int(data.get("height_pct", 33))
    state.extra_steps = bool(data.get("extra_steps", False))
    state.min_wall_width_m = float(data.get("min_wall_width_m", 3.0))
    state.edge_distance_m = float(data.get("edge_distance_m", 1.0))

    levels_raw = data.get("levels") or []
    state.levels = [
        LevelRow(
            name=str(row.get("name", "")),
            start_height=float(row.get("start_height", 0.0)),
        )
        for row in levels_raw
        if isinstance(row, dict)
    ]

    role = data.get("exposition_role")
    state.exposition_role = str(role) if role else None
    state.z_min = (
        float(data["z_min"]) if data.get("z_min") is not None else None
    )
    state.z_max = (
        float(data["z_max"]) if data.get("z_max") is not None else None
    )
    state.lowest_ny_min = (
        float(data["lowest_ny_min"])
        if data.get("lowest_ny_min") is not None
        else None
    )
    state.output_language = str(data.get("output_language") or "English")
    if "plot_scale_lo_pct" in data or "plot_scale_hi_pct" in data:
        state.plot_scale_lo_pct = float(data.get("plot_scale_lo_pct", 0.0))
        state.plot_scale_hi_pct = float(data.get("plot_scale_hi_pct", 95.0))
    else:
        # Migrate legacy single upper-percentile slider.
        from wall_forces.csv_io import force_mesh_reverse_percentile

        hi = float(data.get("plot_scale_pct", 95.0))
        if force_mesh_reverse_percentile(
            state.force_component, state.force_case.lower()
        ):
            state.plot_scale_lo_pct = max(0.0, min(100.0, 100.0 - hi))
            state.plot_scale_hi_pct = 100.0
        else:
            state.plot_scale_lo_pct = 0.0
            state.plot_scale_hi_pct = hi
    if state.plot_scale_lo_pct >= state.plot_scale_hi_pct:
        state.plot_scale_hi_pct = min(100.0, state.plot_scale_lo_pct + 1.0)
    vmin_raw = data.get("plot_scale_vmin")
    vmax_raw = data.get("plot_scale_vmax")
    state.plot_scale_vmin = (
        float(vmin_raw) if vmin_raw is not None else None
    )
    state.plot_scale_vmax = (
        float(vmax_raw) if vmax_raw is not None else None
    )
    cmap = str(data.get("plot_cmap") or "turbo")
    state.plot_cmap = cmap if cmap in MESH_CMAP_CHOICES else "turbo"
    # Prefer top-level field; fall back to legacy Outputs-tab session extras.
    if "z_negative" in data:
        state.z_negative = bool(data.get("z_negative", True))
    else:
        outputs = data.get("outputs")
        if isinstance(outputs, dict) and "z_negative" in outputs:
            state.z_negative = bool(outputs.get("z_negative", True))
        else:
            state.z_negative = True

    groupings: List[Grouping] = []
    for g_raw in data.get("groupings") or []:
        if not isinstance(g_raw, dict):
            continue
        subgroups = [
            Subgroup(
                index=int(sg.get("index", i + 1)),
                lo=_finite_or_inf(sg.get("lo")),
                hi=_finite_or_inf(sg.get("hi", 0.0)),
                reinforcement=str(sg.get("reinforcement", "")),
                thickness_cm=float(sg.get("thickness_cm", 0.0)),
            )
            for i, sg in enumerate(g_raw.get("subgroups") or [])
            if isinstance(sg, dict)
        ]
        groupings.append(
            Grouping(
                name=str(g_raw.get("name", f"Grouping {len(groupings) + 1}")),
                subgroups=subgroups,
                height_min_m=float(g_raw.get("height_min_m", 0.0)),
                height_max_m=float(g_raw.get("height_max_m", 999.0)),
                inner=bool(g_raw.get("inner", True)),
                outer=bool(g_raw.get("outer", False)),
            )
        )
    state.groupings = groupings
    return state


def drop_missing_file_paths(state: AppState) -> List[str]:
    """Clear stored uploads whose files are no longer on disk.

    Session JSON keeps absolute paths; after moves/renames those files may be
    gone. Missing entries are removed so the UI stays usable and the user can
    re-upload later.

    :param state: Application state (mutated in place).
    :returns: Human-readable warnings, one per missing path.
    """
    warnings: List[str] = []

    for role, path in list(state.geometry_files.items()):
        if path is not None and path.is_file():
            continue
        warnings.append(f"{role}: filepath not found — {path}")
        del state.geometry_files[role]
        if role == "Nodes":
            state.z_min = None
            state.z_max = None

    if state.results_csv is not None and not state.results_csv.is_file():
        warnings.append(f"Results: filepath not found — {state.results_csv}")
        state.results_csv = None
        state.lowest_ny_min = None

    if state.exposition_csv is not None and not state.exposition_csv.is_file():
        warnings.append(
            f"Exposition: filepath not found — {state.exposition_csv}"
        )
        state.exposition_csv = None
        state.exposition_role = None

    if state.surface_sets_csv is not None and not state.surface_sets_csv.is_file():
        warnings.append(
            f"Surface Sets: filepath not found — {state.surface_sets_csv}"
        )
        state.surface_sets_csv = None

    return warnings


def save_session(
    path: Path,
    state: AppState,
    *,
    created: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Write a session JSON file and return the dict that was saved.

    :param path: Destination ``.json`` path.
    :param state: Application state to persist.
    :param created: Existing creation timestamp to preserve.
    :param extra: Optional UI extras to merge into the dict.
    :returns: The written session dictionary.
    """
    path = Path(path)
    if path.suffix.lower() != ".json":
        path = path.with_suffix(".json")
    path.parent.mkdir(parents=True, exist_ok=True)

    existing_created = created
    if existing_created is None and path.is_file():
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
            existing_created = previous.get("created")
        except (OSError, json.JSONDecodeError):
            existing_created = None

    data = state_to_dict(
        state,
        created=existing_created,
        modified=datetime.now().isoformat(timespec="seconds"),
        extra=extra,
    )
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data


def load_session(path: Path) -> Dict[str, Any]:
    """Load a session JSON file.

    :param path: Session file path.
    :returns: Parsed session dictionary.
    :raises ValueError: When the file is missing or invalid JSON.
    """
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"Session file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid session JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Session file must contain a JSON object.")
    return data


@dataclass
class SessionInfo:
    """One session file listed in the startup dialog.

    :param path: Full path to the JSON file.
    :param name: Display file name.
    :param created: Creation timestamp string.
    :param modified: Last-modified timestamp string.
    """

    path: Path
    name: str
    created: str
    modified: str


def list_sessions(directory: Optional[Path] = None) -> List[SessionInfo]:
    """List ``*.json`` session files in ``directory`` (newest modified first).

    :param directory: Folder to scan; defaults to :func:`sessions_dir`.
    :returns: Session metadata rows.
    """
    folder = Path(directory) if directory is not None else sessions_dir()
    if not folder.is_dir():
        return []

    rows: List[SessionInfo] = []
    for path in folder.glob("*.json"):
        created = ""
        modified = ""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                created = str(data.get("created") or "")
                modified = str(data.get("modified") or "")
        except (OSError, json.JSONDecodeError):
            pass
        if not created:
            created = datetime.fromtimestamp(path.stat().st_ctime).isoformat(
                timespec="seconds"
            )
        if not modified:
            modified = datetime.fromtimestamp(path.stat().st_mtime).isoformat(
                timespec="seconds"
            )
        rows.append(
            SessionInfo(
                path=path,
                name=path.name,
                created=created,
                modified=modified,
            )
        )
    rows.sort(key=lambda info: info.modified, reverse=True)
    return rows
