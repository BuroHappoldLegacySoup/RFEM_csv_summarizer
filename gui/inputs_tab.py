"""Inputs tab: geometric data, results, levels and optional inputs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gui import backend
from gui.backend import AppState
from gui.style import Card, fit_table_height, make_status_label

_LEVEL_HEIGHT_STEP = 3.0
_LEVEL_DIGIT_RE = re.compile(r"(\d+)(?!.*\d)")


def _next_level_name(previous: str) -> str:
    """Derive a new level name by incrementing the last number in ``previous``.

    :param previous: Name of the level above the one being created.
    :returns: Previous name with its trailing digit group increased by one
        (zero-padding preserved when possible), or ``previous`` + ``1`` when
        there is no digit.
    """
    match = _LEVEL_DIGIT_RE.search(previous)
    if not match:
        return f"{previous}1" if previous else "G1"
    number = int(match.group(1)) + 1
    width = len(match.group(1))
    return previous[: match.start(1)] + f"{number:0{width}d}" + previous[match.end(1) :]


class _FileRow(QFrame):
    """A single uploaded-file row showing its name and validation status.

    :param role: Canonical role or label for the file.
    :param filename: Display file name.
    :param ok: Whether validation passed.
    :param detail: Extra status detail text.
    """

    def __init__(self, role: str, filename: str, ok: bool, detail: str) -> None:
        """Build the row layout with a status icon and detail text."""
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        icon = QLabel("\u2714" if ok else "\u2716")
        icon.setObjectName("StatusOk" if ok else "StatusBad")
        icon.setFixedWidth(18)
        layout.addWidget(icon)
        name = QLabel(f"<b>{role}</b> — {filename}")
        layout.addWidget(name)
        layout.addStretch(1)
        status = QLabel(detail)
        status.setObjectName("Hint")
        layout.addWidget(status)


class InputsTab(QWidget):
    """The Inputs tab widget.

    Emits :attr:`proceedRequested` when the user clicks Proceed with all
    mandatory inputs satisfied.
    """

    proceedRequested = Signal()

    def __init__(self, state: AppState, on_changed: Callable[[], None]) -> None:
        """Create the tab.

        :param state: Shared application state to read from and write to.
        :param on_changed: Callback invoked whenever inputs change.
        """
        super().__init__()
        self.state = state
        self._on_changed = on_changed
        self._building_ui = True
        self._build_ui()
        self._building_ui = False
        self._refresh_proceed()

    # -- construction ------------------------------------------------------

    def _build_ui(self) -> None:
        """Assemble the scrollable card layout for the tab."""
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root.addWidget(scroll)

        container = QWidget()
        scroll.setWidget(container)
        self._col = QVBoxLayout(container)
        self._col.setContentsMargins(24, 24, 24, 24)
        self._col.setSpacing(18)

        self._build_geometry_card()
        self._build_results_card()
        self._build_levels_card()
        self._build_optional_card()
        self._build_proceed_row()
        # Seed a default G0 only for blank sessions. Opening a session already
        # has levels on ``state``; seeding here would overwrite them via sync.
        if not self.state.levels:
            self._add_level_row("G0", 0.0)
        self._col.addStretch(1)

    def _build_geometry_card(self) -> None:
        """Build the Geometric Data upload card."""
        card = Card(
            "Geometric Data",
            "Upload Nodes, Lines, Surfaces and Openings (or Knoten, Linien, "
            "Flächen, Öffnungen).",
            required=True,
        )
        btn = QPushButton("Upload Geometric Data")
        btn.clicked.connect(self._pick_geometry)
        card.add_widget(btn)

        self._geometry_list = QVBoxLayout()
        self._geometry_list.setSpacing(2)
        card.add_layout(self._geometry_list)

        self._geometry_hint = QLabel()
        self._geometry_hint.setObjectName("Hint")
        card.add_widget(self._geometry_hint)

        z_row = QHBoxLayout()
        self._z_negative_check = QCheckBox("Z- Negative?")
        self._z_negative_check.setChecked(True)
        self._z_negative_check.setEnabled(False)
        self._z_negative_check.setToolTip(
            "Checked when analysis results use a flipped Z axis "
            "(plots use −Z). Uncheck if Z is not flipped. "
            "Enabled after all geometric CSVs are uploaded."
        )
        self._z_negative_check.toggled.connect(self._sync_z_negative)
        z_row.addWidget(self._z_negative_check)
        z_row.addStretch(1)
        card.add_layout(z_row)

        self._col.addWidget(card)
        self._refresh_geometry_list()

    def _build_results_card(self) -> None:
        """Build the Results upload card and its dependent controls."""
        card = Card(
            "Results",
            "Upload the Results CSV (grid-point forces).",
            required=True,
        )
        btn = QPushButton("Upload Results")
        btn.clicked.connect(self._pick_results)
        card.add_widget(btn)

        self._results_status = make_status_label("No file uploaded.", ok=False)
        card.add_widget(self._results_status)

        # Dependent controls (hidden until a valid results file is uploaded).
        self._results_options = QWidget()
        opts = QVBoxLayout(self._results_options)
        opts.setContentsMargins(0, 6, 0, 0)
        opts.setSpacing(12)

        row = QHBoxLayout()
        row.addWidget(QLabel("Force component:"))
        self._force_combo = QComboBox()
        self._force_combo.addItems(list(backend.FORCE_COMPONENTS))
        self._force_combo.setCurrentText("n_y")
        self._force_combo.currentTextChanged.connect(self._sync_results_options)
        row.addWidget(self._force_combo)
        row.addSpacing(20)
        row.addWidget(QLabel("Case:"))
        self._case_combo = QComboBox()
        self._case_combo.addItems(["Max", "Min"])
        self._case_combo.setCurrentText("Min")
        self._case_combo.currentTextChanged.connect(self._sync_results_options)
        row.addWidget(self._case_combo)
        row.addStretch(1)
        opts.addLayout(row)

        h_row = QHBoxLayout()
        h_row.addWidget(QLabel("Check critical value at (%) of height:"))
        self._height_spin = QSpinBox()
        self._height_spin.setRange(0, 100)
        self._height_spin.setValue(33)
        self._height_spin.setSuffix(" %")
        self._height_spin.valueChanged.connect(self._sync_results_options)
        h_row.addWidget(self._height_spin)
        h_row.addStretch(1)
        opts.addLayout(h_row)

        self._extra_check = QCheckBox("Define Extra Steps for Long walls")
        self._extra_check.toggled.connect(self._toggle_extra_steps)
        opts.addWidget(self._extra_check)

        self._extra_box = QWidget()
        extra = QHBoxLayout(self._extra_box)
        extra.setContentsMargins(24, 0, 0, 0)
        extra.addWidget(QLabel("Minimum Wall Width (m):"))
        self._min_width_spin = self._make_float_spin(0.0, 999.0, 1, 3.0)
        self._min_width_spin.valueChanged.connect(self._sync_results_options)
        extra.addWidget(self._min_width_spin)
        extra.addSpacing(16)
        extra.addWidget(QLabel("Distance from Edge (m):"))
        self._edge_spin = self._make_float_spin(0.0, 999.0, 1, 1.0)
        self._edge_spin.valueChanged.connect(self._sync_results_options)
        extra.addWidget(self._edge_spin)
        extra.addStretch(1)
        self._extra_box.setVisible(False)
        opts.addWidget(self._extra_box)

        self._results_options.setVisible(False)
        card.add_widget(self._results_options)
        self._col.addWidget(card)

    def _build_levels_card(self) -> None:
        """Build the Levels table card."""
        card = Card(
            "Levels",
            "Define building levels. The first level is G0 at 0 m; each additional "
            f"level defaults to +{_LEVEL_HEIGHT_STEP:g} m.",
            required=True,
        )
        self._levels_hint = QLabel("Upload the Nodes CSV to enable height limits.")
        self._levels_hint.setObjectName("Hint")
        card.add_widget(self._levels_hint)

        self._levels_table = QTableWidget(0, 2)
        self._levels_table.setHorizontalHeaderLabels(["Name", "Start Height (m)"])
        self._levels_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self._levels_table.verticalHeader().setVisible(False)
        self._levels_table.setEditTriggers(
            QAbstractItemView.AllEditTriggers
        )
        self._levels_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._levels_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._levels_table.itemChanged.connect(self._on_level_name_changed)
        card.add_widget(self._levels_table)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add Level")
        add_btn.setObjectName("Secondary")
        add_btn.clicked.connect(self._add_level)
        del_btn = QPushButton("Delete Selected")
        del_btn.setObjectName("Danger")
        del_btn.clicked.connect(self._delete_selected_level)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(del_btn)
        btn_row.addStretch(1)
        card.add_layout(btn_row)
        self._col.addWidget(card)

    def _build_optional_card(self) -> None:
        """Build the optional inputs card (exposition class + surface sets)."""
        card = Card(
            "Optional Inputs",
            "Exposition class assigns Inner/Outer walls."
            "Surface Sets enable surface-set plots.",
        )
        exp_row = QHBoxLayout()
        exp_btn = QPushButton("Upload Exposition class")
        exp_btn.setObjectName("Secondary")
        exp_btn.clicked.connect(self._pick_exposition)
        exp_row.addWidget(exp_btn)
        self._exp_status = QLabel("Not uploaded.")
        self._exp_status.setObjectName("Hint")
        exp_row.addWidget(self._exp_status)
        exp_row.addStretch(1)
        card.add_layout(exp_row)

        self._exp_role_box = QWidget()
        role_layout = QHBoxLayout(self._exp_role_box)
        role_layout.setContentsMargins(24, 0, 0, 0)
        role_layout.addWidget(QLabel("These surfaces are:"))
        self._role_group = QButtonGroup(self)
        self._inner_radio = QRadioButton("Inner")
        self._outer_radio = QRadioButton("Outer")
        self._inner_radio.setChecked(True)
        self._role_group.addButton(self._inner_radio)
        self._role_group.addButton(self._outer_radio)
        self._inner_radio.toggled.connect(self._sync_exposition_role)
        role_layout.addWidget(self._inner_radio)
        role_layout.addWidget(self._outer_radio)
        role_layout.addStretch(1)
        self._exp_role_box.setVisible(False)
        card.add_widget(self._exp_role_box)

        sets_row = QHBoxLayout()
        sets_btn = QPushButton("Upload Surface Sets")
        sets_btn.setObjectName("Secondary")
        sets_btn.clicked.connect(self._pick_surface_sets)
        sets_row.addWidget(sets_btn)
        self._sets_status = QLabel("Not uploaded.")
        self._sets_status.setObjectName("Hint")
        sets_row.addWidget(self._sets_status)
        sets_row.addStretch(1)
        card.add_layout(sets_row)
        self._col.addWidget(card)

    def _build_proceed_row(self) -> None:
        """Build the Proceed button row."""
        row = QHBoxLayout()
        row.addStretch(1)
        self._proceed_note = QLabel()
        self._proceed_note.setObjectName("Hint")
        row.addWidget(self._proceed_note)
        self._proceed_btn = QPushButton("Proceed")
        self._proceed_btn.clicked.connect(self.proceedRequested.emit)
        row.addWidget(self._proceed_btn)
        self._col.addLayout(row)

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _make_float_spin(
        lo: float, hi: float, decimals: int, value: float
    ) -> QDoubleSpinBox:
        """Create a configured :class:`QDoubleSpinBox`.

        :param lo: Minimum value.
        :param hi: Maximum value.
        :param decimals: Number of decimal places.
        :param value: Initial value.
        :returns: The configured spin box.
        """
        spin = QDoubleSpinBox()
        spin.setDecimals(decimals)
        spin.setRange(lo, hi)
        spin.setSingleStep(0.1 if decimals == 1 else 0.01)
        spin.setValue(value)
        return spin

    # -- geometry ----------------------------------------------------------

    def _pick_geometry(self) -> None:
        """Open a multi-select dialog and validate the chosen geometry CSVs."""
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Upload Geometric Data", "", "CSV files (*.csv)"
        )
        if not paths:
            return
        errors: List[str] = []
        for raw in paths:
            path = Path(raw)
            role = backend.classify_geometry_file(path)
            if role is None:
                errors.append(f"{path.name}: unrecognised name (expected Nodes/"
                              f"Lines/Surfaces/Openings).")
                continue
            result = backend.validate_geometry_csv(path, role)
            if not result.ok:
                errors.append(f"{path.name}: {result.message}")
                continue
            self.state.geometry_files[role] = path
        if "Nodes" in self.state.geometry_files:
            self._update_z_range()
        self._geometry_hint.setText("\n".join(errors))
        self._refresh_geometry_list()
        self._emit_changed()

    def _refresh_geometry_list(self) -> None:
        """Redraw the list of uploaded geometry files with status icons."""
        while self._geometry_list.count():
            item = self._geometry_list.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for role in backend.MANDATORY_GEOMETRY:
            path = self.state.geometry_files.get(role)
            if path is None:
                row = _FileRow(role, "— required —", ok=False, detail="missing")
            else:
                result = backend.validate_geometry_csv(path, role)
                row = _FileRow(role, path.name, ok=result.ok, detail=result.message)
            self._geometry_list.addWidget(row)
        self._refresh_z_negative_enabled()

    def _refresh_z_negative_enabled(self) -> None:
        """Enable Z-negative only once all mandatory geometry CSVs are present."""
        ready = self.state.geometry_complete()
        self._z_negative_check.setEnabled(ready)
        if not ready:
            self._z_negative_check.setToolTip(
                "Upload Nodes, Lines, Surfaces and Openings to enable this option."
            )
        else:
            self._z_negative_check.setToolTip(
                "Checked when analysis results use a flipped Z axis "
                "(plots use −Z). Uncheck if Z is not flipped."
            )

    def _update_z_range(self) -> None:
        """Recompute the Nodes Z range and update level height limits."""
        try:
            z_min, z_max = backend.nodes_z_range(self.state.geometry_files["Nodes"])
        except (ValueError, OSError) as exc:
            self._levels_hint.setText(f"Could not read Nodes Z range: {exc}")
            return
        self.state.z_min = z_min
        self.state.z_max = z_max
        self._levels_hint.setText(
            f"Allowed Start Height range: {z_min:.2f} m to {z_max:.2f} m."
        )
        for row in range(self._levels_table.rowCount()):
            spin = self._levels_table.cellWidget(row, 1)
            if isinstance(spin, QDoubleSpinBox):
                spin.setRange(z_min, z_max)

    # -- results -----------------------------------------------------------

    def _pick_results(self) -> None:
        """Open a dialog to choose and validate the results CSV."""
        raw, _ = QFileDialog.getOpenFileName(
            self, "Upload Results", "", "CSV files (*.csv)"
        )
        if not raw:
            return
        path = Path(raw)
        result = backend.validate_results_csv(path)
        if not result.ok:
            self.state.results_csv = None
            self._results_status.setText(result.message)
            self._results_status.setObjectName("StatusBad")
            self._results_status.setStyleSheet("")
            self._results_options.setVisible(False)
        else:
            self.state.results_csv = path
            self._results_status.setText(f"\u2714 {path.name}")
            self._results_status.setObjectName("StatusOk")
            self._results_options.setVisible(True)
            try:
                self.state.lowest_ny_min = backend.lowest_ny_min(path)
            except ValueError:
                self.state.lowest_ny_min = None
            self._sync_results_options()
        self._results_status.style().unpolish(self._results_status)
        self._results_status.style().polish(self._results_status)
        self._emit_changed()

    def _sync_results_options(self) -> None:
        """Write the current results-option controls into the state."""
        self.state.force_component = self._force_combo.currentText()
        self.state.force_case = self._case_combo.currentText()
        self.state.height_pct = self._height_spin.value()
        self.state.extra_steps = self._extra_check.isChecked()
        self.state.min_wall_width_m = round(self._min_width_spin.value(), 1)
        self.state.edge_distance_m = round(self._edge_spin.value(), 1)
        self._emit_changed()

    def _sync_z_negative(self) -> None:
        """Store the Z-negative checkbox into application state."""
        self.state.z_negative = self._z_negative_check.isChecked()
        self._emit_changed()

    def _toggle_extra_steps(self, checked: bool) -> None:
        """Show or hide the extra-steps inputs.

        :param checked: Whether the extra-steps checkbox is active.
        """
        self._extra_box.setVisible(checked)
        self._sync_results_options()

    # -- levels ------------------------------------------------------------

    def _add_level(self) -> None:
        """Append a new level, naming it from the previous row (e.g. G4 → G5)."""
        row = self._levels_table.rowCount()
        if row == 0:
            name = "G0"
        else:
            prev_item = self._levels_table.item(row - 1, 0)
            prev_name = prev_item.text().strip() if prev_item else ""
            name = _next_level_name(prev_name)
        self._add_level_row(name, self._default_level_height(row))

    def _default_level_height(self, row: int) -> float:
        """Return the default start height for a new level row.

        :param row: Zero-based index of the row being added.
        :returns: ``0`` for the first level, otherwise previous + 3 m.
        """
        if row == 0:
            return 0.0
        prev_spin = self._levels_table.cellWidget(row - 1, 1)
        if isinstance(prev_spin, QDoubleSpinBox):
            return prev_spin.value() + _LEVEL_HEIGHT_STEP
        return _LEVEL_HEIGHT_STEP * row

    def _add_level_row(self, name: str, height: Optional[float]) -> None:
        """Append a new row to the Levels table.

        :param name: Initial level name.
        :param height: Initial start height, or ``None`` to use :meth:`_default_level_height`.
        """
        row = self._levels_table.rowCount()
        self._levels_table.insertRow(row)
        self._levels_table.setItem(row, 0, QTableWidgetItem(name))

        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        if self.state.z_min is not None and self.state.z_max is not None:
            spin.setRange(self.state.z_min, self.state.z_max)
            default = height if height is not None else self._default_level_height(row)
        else:
            spin.setRange(-100000.0, 100000.0)
            default = height if height is not None else self._default_level_height(row)
        spin.setValue(round(default, 2))
        spin.valueChanged.connect(self._sync_levels)
        self._levels_table.setCellWidget(row, 1, spin)
        self._sync_levels()
        fit_table_height(self._levels_table)

    def _delete_selected_level(self) -> None:
        """Remove the currently selected Levels rows."""
        rows = sorted({idx.row() for idx in self._levels_table.selectedIndexes()},
                      reverse=True)
        for row in rows:
            self._levels_table.removeRow(row)
        self._sync_levels()
        fit_table_height(self._levels_table)

    def _on_level_name_changed(self, _item: QTableWidgetItem) -> None:
        """Handle edits to a level name cell."""
        self._sync_levels()

    def _sync_levels(self) -> None:
        """Rebuild the state's Levels list from the table contents."""
        levels: List[backend.LevelRow] = []
        for row in range(self._levels_table.rowCount()):
            name_item = self._levels_table.item(row, 0)
            spin = self._levels_table.cellWidget(row, 1)
            name = name_item.text().strip() if name_item else ""
            height = round(spin.value(), 2) if isinstance(spin, QDoubleSpinBox) else 0.0
            levels.append(backend.LevelRow(name=name, start_height=height))
        self.state.levels = levels
        self._emit_changed()

    # -- optional ----------------------------------------------------------

    def _pick_exposition(self) -> None:
        """Open a dialog to choose the exposition-class CSV."""
        raw, _ = QFileDialog.getOpenFileName(
            self, "Upload Exposition class", "", "CSV files (*.csv)"
        )
        if not raw:
            return
        path = Path(raw)
        result = backend.validate_exposition_csv(path)
        if not result.ok:
            self._exp_status.setText(f"Invalid: {result.message}")
            return
        self.state.exposition_csv = path
        self._exp_status.setText(f"\u2714 {path.name}")
        self._exp_role_box.setVisible(True)
        self._sync_exposition_role()
        self._emit_changed()

    def _sync_exposition_role(self) -> None:
        """Store the selected exposition role (Inner/Outer)."""
        if self.state.exposition_csv is None:
            self.state.exposition_role = None
        else:
            self.state.exposition_role = (
                "Inner" if self._inner_radio.isChecked() else "Outer"
            )
        self._emit_changed()

    def _pick_surface_sets(self) -> None:
        """Open a dialog to choose the surface-sets CSV."""
        raw, _ = QFileDialog.getOpenFileName(
            self, "Upload Surface Sets", "", "CSV files (*.csv)"
        )
        if not raw:
            return
        path = Path(raw)
        if path.suffix.lower() != ".csv":
            self._sets_status.setText("Only .csv files are accepted.")
            return
        self.state.surface_sets_csv = path
        self._sets_status.setText(f"\u2714 {path.name}")
        self._emit_changed()

    # -- shared ------------------------------------------------------------

    def _emit_changed(self) -> None:
        """Refresh the Proceed gate and notify listeners of a state change."""
        self._refresh_proceed()
        if not self._building_ui:
            self._on_changed()

    def _refresh_proceed(self) -> None:
        """Enable/disable the Proceed button based on mandatory inputs."""
        ready = self.state.mandatory_ready()
        self._proceed_btn.setEnabled(ready)
        if ready:
            self._proceed_note.setText("")
        else:
            self._proceed_note.setText("Complete all required (*) inputs to proceed.")

    def load_from_state(self) -> None:
        """Refresh all Inputs controls from the current :attr:`state`."""
        self._building_ui = True
        self._refresh_geometry_list()
        if "Nodes" in self.state.geometry_files and (
            self.state.z_min is None or self.state.z_max is None
        ):
            self._update_z_range()
        elif self.state.z_min is not None and self.state.z_max is not None:
            self._levels_hint.setText(
                f"Allowed Start Height range: {self.state.z_min:.2f} m "
                f"to {self.state.z_max:.2f} m."
            )

        if self.state.results_csv is not None:
            path = self.state.results_csv
            result = backend.validate_results_csv(path)
            if result.ok:
                self._results_status.setText(f"\u2714 {path.name}")
                self._results_status.setObjectName("StatusOk")
                self._results_options.setVisible(True)
            else:
                self._results_status.setText(result.message)
                self._results_status.setObjectName("StatusBad")
                self._results_options.setVisible(False)
            self._results_status.style().unpolish(self._results_status)
            self._results_status.style().polish(self._results_status)
        else:
            self._results_status.setText("No file uploaded.")
            self._results_status.setObjectName("StatusBad")
            self._results_options.setVisible(False)
            self._results_status.style().unpolish(self._results_status)
            self._results_status.style().polish(self._results_status)

        self._force_combo.setCurrentText(self.state.force_component)
        self._case_combo.setCurrentText(self.state.force_case)
        self._height_spin.setValue(self.state.height_pct)
        self._extra_check.setChecked(self.state.extra_steps)
        self._extra_box.setVisible(self.state.extra_steps)
        self._min_width_spin.setValue(self.state.min_wall_width_m)
        self._edge_spin.setValue(self.state.edge_distance_m)
        self._z_negative_check.setChecked(bool(self.state.z_negative))
        self._refresh_z_negative_enabled()

        self._levels_table.blockSignals(True)
        self._levels_table.setRowCount(0)
        self._levels_table.blockSignals(False)
        # Copy first: each ``_add_level_row`` syncs and would shrink ``state.levels``
        # mid-loop if we iterated the live list.
        saved_levels = list(self.state.levels)
        if saved_levels:
            for lvl in saved_levels:
                self._add_level_row(lvl.name, lvl.start_height)
        else:
            self._add_level_row("G0", 0.0)

        if self.state.exposition_csv is not None:
            self._exp_status.setText(f"\u2714 {self.state.exposition_csv.name}")
            self._exp_role_box.setVisible(True)
            if self.state.exposition_role == "Outer":
                self._outer_radio.setChecked(True)
            else:
                self._inner_radio.setChecked(True)
        else:
            self._exp_status.setText("Not uploaded.")
            self._exp_role_box.setVisible(False)

        if self.state.surface_sets_csv is not None:
            self._sets_status.setText(f"\u2714 {self.state.surface_sets_csv.name}")
        else:
            self._sets_status.setText("Not uploaded.")

        self._building_ui = False
        self._refresh_proceed()
