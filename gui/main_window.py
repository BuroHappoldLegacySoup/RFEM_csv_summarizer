"""Top-level window wiring the Inputs, Grouping and Outputs tabs together."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox, QTabWidget

from gui.backend import AppState, validate_grouping_coverage
from gui.grouping_tab import GroupingTab
from gui.inputs_tab import InputsTab
from gui.outputs_tab import OutputsTab
from gui.session import (
    default_session_path,
    drop_missing_file_paths,
    load_session,
    save_session,
    state_from_dict,
)


class MainWindow(QMainWindow):
    """Main application window hosting the three workflow tabs."""

    def __init__(
        self,
        session_path: Optional[Path] = None,
        session_data: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Build the window, tabs and shared state.

        :param session_path: Path of an opened session file, if any.
        :param session_data: Loaded session dictionary (when opening existing).
        """
        super().__init__()
        self.setWindowTitle("Wall Data Hub")
        self.resize(1100, 820)

        self._session_path: Optional[Path] = session_path
        self._session_created: Optional[str] = None
        self._missing_file_warnings: List[str] = []
        if session_data is not None:
            self.state = state_from_dict(session_data)
            self._missing_file_warnings = drop_missing_file_paths(self.state)
            self._session_created = (
                str(session_data.get("created"))
                if session_data.get("created")
                else None
            )
        else:
            self.state = AppState()

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.inputs_tab = InputsTab(self.state, self._on_state_changed)
        self.grouping_tab = GroupingTab(self.state, self._on_state_changed)
        self.outputs_tab = OutputsTab(self.state, self._on_state_changed)

        self.tabs.addTab(self.inputs_tab, "Inputs")
        self._grouping_index = self.tabs.addTab(self.grouping_tab, "Grouping")
        self._outputs_index = self.tabs.addTab(self.outputs_tab, "Outputs")

        self.inputs_tab.proceedRequested.connect(self._on_inputs_proceed)
        self.grouping_tab.proceedRequested.connect(self._on_grouping_proceed)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self._build_menu()

        if session_data is not None:
            self.inputs_tab.load_from_state()
            self.grouping_tab.load_from_state()
            self.outputs_tab.load_from_state(session_data)
            self._update_window_title()

        self._update_tab_gating()

    def show_missing_file_warnings(self) -> None:
        """Warn about session file paths that were missing on disk."""
        if not self._missing_file_warnings:
            return
        detail = "\n".join(self._missing_file_warnings)
        QMessageBox.warning(
            self,
            "Filepath not found",
            "Some files from this session could not be found.\n"
            "Re-upload the missing files on the Inputs tab.\n\n"
            f"{detail}",
        )

    def _build_menu(self) -> None:
        """Create the Session menu for save / save-as."""
        menu = self.menuBar().addMenu("&Session")
        save_action = QAction("Save Session", self)
        save_action.setShortcut("Ctrl+S")
        save_action.triggered.connect(self._save_session)
        menu.addAction(save_action)

        save_as_action = QAction("Save Session As…", self)
        save_as_action.setShortcut("Ctrl+Shift+S")
        save_as_action.triggered.connect(self._save_session_as)
        menu.addAction(save_as_action)

    def _update_window_title(self) -> None:
        """Show the active session file name in the window title."""
        base = "Wall Data Hub"
        if self._session_path is not None:
            self.setWindowTitle(f"{base} — {self._session_path.name}")
        else:
            self.setWindowTitle(base)

    def _session_extra(self) -> Dict[str, Any]:
        """Collect Outputs-tab fields for the session JSON."""
        return self.outputs_tab.session_extra()

    def _save_session(self) -> None:
        """Save to the current session path, or prompt for Save As."""
        if self._session_path is None:
            self._save_session_as()
            return
        try:
            data = save_session(
                self._session_path,
                self.state,
                created=self._session_created,
                extra=self._session_extra(),
            )
            self._session_created = str(data.get("created") or self._session_created)
            self._update_window_title()
        except OSError as exc:
            QMessageBox.critical(self, "Save session", str(exc))

    def _save_session_as(self) -> None:
        """Prompt for a path and save the session JSON."""
        default = self._session_path or default_session_path()
        raw, _ = QFileDialog.getSaveFileName(
            self,
            "Save Session",
            str(default),
            "Session JSON (*.json)",
        )
        if not raw:
            return
        path = Path(raw)
        if path.suffix.lower() != ".json":
            path = path.with_suffix(".json")
        try:
            data = save_session(
                path,
                self.state,
                created=self._session_created,
                extra=self._session_extra(),
            )
            self._session_path = path
            self._session_created = str(data.get("created") or self._session_created)
            self._update_window_title()
        except OSError as exc:
            QMessageBox.critical(self, "Save session", str(exc))

    def _on_state_changed(self) -> None:
        """React to any input change by refreshing tab gating."""
        self._update_tab_gating()

    def _update_tab_gating(self) -> None:
        """Enable tabs based on mandatory inputs and grouping coverage."""
        inputs_ready = self.state.mandatory_ready()
        groupings_ready = validate_grouping_coverage(self.state) is None
        self.tabs.setTabEnabled(self._grouping_index, inputs_ready)
        self.tabs.setTabEnabled(self._outputs_index, inputs_ready and groupings_ready)

    def _on_inputs_proceed(self) -> None:
        """Advance to the Grouping tab when the user clicks Proceed."""
        self._update_tab_gating()
        if self.state.mandatory_ready():
            self.tabs.setCurrentIndex(self._grouping_index)

    def _on_grouping_proceed(self) -> None:
        """Advance to the Outputs tab when grouping coverage is complete."""
        self._update_tab_gating()
        if validate_grouping_coverage(self.state) is None:
            self.tabs.setCurrentIndex(self._outputs_index)

    def _on_tab_changed(self, index: int) -> None:
        """Refresh a tab's dynamic content when it becomes visible.

        :param index: The newly-selected tab index.
        """
        if index == self._grouping_index:
            self.grouping_tab.refresh()
        elif index == self._outputs_index:
            self.outputs_tab.refresh()


def open_main_window(
    session_path: Optional[Path] = None,
) -> MainWindow:
    """Create the main window, optionally loading ``session_path``.

    :param session_path: Existing session to open, or ``None`` for a blank session.
    :returns: Configured :class:`MainWindow`.
    """
    if session_path is None:
        return MainWindow()
    data = load_session(session_path)
    return MainWindow(session_path=session_path, session_data=data)
