"""Grouping tab: height-range groupings with cascading force subgroups."""

from __future__ import annotations

from typing import Callable, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gui import backend
from gui.backend import (
    FORCE_BIN_STEP,
    THICKNESS_STEP_CM,
    AppState,
    Grouping,
    Subgroup,
    default_subgroups,
    format_reinforcement,
    parse_reinforcement,
    snap_to_step,
    validate_subgroup_chain,
    validate_grouping_coverage,
    covered_height_pairs,
)
from gui.style import Card, fit_table_height

#: Fixed pixel widths for subgroup table columns (subgroup, range, ⌀, spacing, thickness).
_SUBGROUP_COL_WIDTHS = (100, 275, 150, 150, 150)
#: Default row height for subgroup table rows.
_SUBGROUP_ROW_HEIGHT = 45

class HeightBadge(QLabel):
    """Read-only label for one distinct wall height.

    :param height_m: Wall height in metres.
    :param role: ``Inner``/``Outer`` for colouring, or ``None``.
    :param covered: When ``True``, the badge is shown grayed out.
    """

    def __init__(
        self,
        height_m: float,
        role: Optional[str],
        covered: bool = False,
    ) -> None:
        """Build a coloured height badge."""
        super().__init__(f"{height_m:.1f} m")
        if covered:
            bg, fg, border = "#e4e7eb", "#9aa5b1", "#cbd2d9"
        elif role == "Inner":
            bg, fg, border = "#eef2f7", "#2f6fed", "#c3d3ee"
        elif role == "Outer":
            bg, fg, border = "#e8f6ee", "#1e7d46", "#a8dabd"
        else:
            bg, fg, border = "#eef2f7", "#2f6fed", "#c3d3ee"
        self.setStyleSheet(
            f"padding:4px 10px;border-radius:12px;background:{bg};"
            f"color:{fg};border:1px solid {border};font-weight:600;"
        )


class CollapsiblePanel(QFrame):
    """Titled panel whose body can be collapsed."""

    def __init__(self, title: str, subtitle: str = "") -> None:
        """Create the panel with a clickable header toggle.

        :param title: Header title text.
        :param subtitle: Optional description shown below the header.
        """
        super().__init__()
        self.setObjectName("Card")
        self._title = title
        self._expanded = True
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        self._toggle_btn = QPushButton(f"\u25be {title}")
        self._toggle_btn.setObjectName("Secondary")
        self._toggle_btn.setFlat(True)
        self._toggle_btn.setStyleSheet(
            "text-align:left;font-size:16px;font-weight:700;color:#1f2933;padding:0;"
        )
        self._toggle_btn.clicked.connect(self._toggle)
        outer.addWidget(self._toggle_btn)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("CardSubtitle")
            sub.setWordWrap(True)
            outer.addWidget(sub)

        self._content = QWidget()
        self._body = QVBoxLayout(self._content)
        self._body.setContentsMargins(0, 0, 0, 0)
        self._body.setSpacing(10)
        outer.addWidget(self._content)

    def _toggle(self) -> None:
        """Expand or collapse the panel body."""
        self._expanded = not self._expanded
        self._content.setVisible(self._expanded)
        arrow = "\u25be" if self._expanded else "\u25b8"
        self._toggle_btn.setText(f"{arrow} {self._title}")

    def add_widget(self, widget: QWidget) -> None:
        """Add a widget to the collapsible body."""
        self._body.addWidget(widget)

    def add_layout(self, layout) -> None:
        """Add a layout to the collapsible body."""
        self._body.addLayout(layout)


class GroupingCard(Card):
    """One grouping: wall-height range + cascading force subgroups."""

    def __init__(
        self,
        grouping: Grouping,
        lowest_ny: float,
        height_bounds: tuple[float, float],
        split_roles: bool,
        on_changed: Callable[[], None],
        on_delete: Callable[["GroupingCard"], None],
    ) -> None:
        """Build the grouping card UI.

        :param grouping: Backing :class:`Grouping` instance.
        :param lowest_ny: Lowest ``n_y`` min in the results CSV [kN/m].
        :param height_bounds: ``(min_height_m, max_height_m)`` across all surfaces.
        :param split_roles: Whether Inner/Outer role selection is shown.
        :param on_changed: Callback when the grouping is edited.
        :param on_delete: Callback to remove this card.
        """
        super().__init__(
            grouping.name,
            "Force bands use lo < n_y \u2264 hi (kN/m). Upper bounds cascade; "
            f"lower-bound steps are multiples of {FORCE_BIN_STEP:g}. "
            "Click the title to rename this grouping.",
            editable_title=True,
        )
        self.grouping = grouping
        self._lowest = snap_to_step(lowest_ny, FORCE_BIN_STEP)
        self._height_bounds = height_bounds
        self._split_roles = split_roles
        self._on_changed = on_changed
        self._syncing = False

        if self.title_edit is not None:
            self.title_edit.setPlaceholderText("Grouping name")
            self.title_edit.editingFinished.connect(self._on_name_changed)

        height_row = QHBoxLayout()
        height_row.addWidget(QLabel("Wall height range (m):"))
        self._height_min = QDoubleSpinBox()
        self._height_min.setDecimals(1)
        self._height_min.setSingleStep(0.1)
        self._height_min.setRange(height_bounds[0], height_bounds[1])
        self._height_min.setValue(grouping.height_min_m)
        self._height_min.valueChanged.connect(self._on_height_range_changed)
        height_row.addWidget(self._height_min)
        height_row.addWidget(QLabel("to"))
        self._height_max = QDoubleSpinBox()
        self._height_max.setDecimals(1)
        self._height_max.setSingleStep(0.1)
        self._height_max.setRange(height_bounds[0], height_bounds[1])
        self._height_max.setValue(grouping.height_max_m)
        self._height_max.valueChanged.connect(self._on_height_range_changed)
        height_row.addWidget(self._height_max)

        self._role_box = QWidget()
        role_layout = QHBoxLayout(self._role_box)
        role_layout.setContentsMargins(12, 0, 0, 0)
        role_layout.setSpacing(10)
        role_layout.addWidget(QLabel("Walls:"))
        self._inner_check = QCheckBox("Inner")
        self._outer_check = QCheckBox("Outer")
        self._inner_check.setChecked(grouping.inner)
        self._outer_check.setChecked(grouping.outer)
        self._inner_check.toggled.connect(self._on_role_changed)
        self._outer_check.toggled.connect(self._on_role_changed)
        role_layout.addWidget(self._inner_check)
        role_layout.addWidget(self._outer_check)
        height_row.addWidget(self._role_box)
        self._role_box.setVisible(split_roles)

        height_row.addStretch(1)
        self.add_layout(height_row)

        self._validation_label = QLabel()
        self._validation_label.setObjectName("Hint")
        self.add_widget(self._validation_label)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Subgroup", "Range (kN/m)", "\u2300", "spacing (cm)", "Thickness (cm)"]
        )
        self._configure_table_columns()
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.add_widget(self.table)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add Subgroup")
        add_btn.setObjectName("Secondary")
        add_btn.clicked.connect(self._add_subgroup)
        del_btn = QPushButton("Delete Subgroup")
        del_btn.setObjectName("Danger")
        del_btn.clicked.connect(self._delete_subgroup)
        btn_row.addWidget(add_btn)
        del_btn_group = QPushButton("Delete Grouping")
        del_btn_group.setObjectName("Danger")
        del_btn_group.clicked.connect(lambda: on_delete(self))
        btn_row.addWidget(del_btn)
        btn_row.addWidget(del_btn_group)
        btn_row.addStretch(1)
        self.add_layout(btn_row)

        if not grouping.subgroups:
            grouping.subgroups = default_subgroups(self._lowest, 2)
        self._rebuild_table()

    def _configure_table_columns(self) -> None:
        """Apply fixed, balanced widths so every column stays readable."""
        header = self.table.horizontalHeader()
        for col, width in enumerate(_SUBGROUP_COL_WIDTHS):
            header.setSectionResizeMode(col, QHeaderView.Fixed)
            header.resizeSection(col, width)
        self.table.setMinimumWidth(sum(_SUBGROUP_COL_WIDTHS) + 24)
        self.table.verticalHeader().setDefaultSectionSize(_SUBGROUP_ROW_HEIGHT)

    @staticmethod
    def _centered_cell(widget: QWidget) -> QWidget:
        """Wrap a widget so it sits centred inside a table cell."""
        wrap = QWidget()
        layout = QHBoxLayout(wrap)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.addStretch(1)
        layout.addWidget(widget, 0, Qt.AlignCenter)
        layout.addStretch(1)
        return wrap

    @staticmethod
    def _spin_from_cell(cell: QWidget | None) -> QSpinBox | None:
        """Return the :class:`QSpinBox` inside a centred cell wrapper."""
        if cell is None:
            return None
        if isinstance(cell, QSpinBox):
            return cell
        layout = cell.layout()
        if layout is None:
            return None
        for idx in range(layout.count()):
            widget = layout.itemAt(idx).widget()
            if isinstance(widget, QSpinBox):
                return widget
        return None

    def _table_spin(self, spin: QSpinBox, width: int = 104) -> QWidget:
        """Build a centred, spacious spin box for subgroup table cells."""
        spin.setObjectName("SubgroupSpin")
        spin.setAlignment(Qt.AlignCenter)
        spin.setMinimumWidth(width)
        spin.setMaximumWidth(width)
        spin.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        spin.setStyleSheet(
            "QSpinBox#SubgroupSpin {"
            "  padding-left: 10px;"
            "  padding-right: 26px;"
            "  min-height: 28px;"
            "}"
        )
        return self._centered_cell(spin)

    @staticmethod
    def _compact_force_spin(spin: QDoubleSpinBox) -> QDoubleSpinBox:
        """Size a force-range lower-bound spin box compactly."""
        spin.setMinimumWidth(150)
        spin.setMaximumWidth(150)
        spin.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        return spin

    def _on_name_changed(self) -> None:
        """Persist the edited grouping title into state."""
        if self.title_edit is None:
            return
        name = self.title_edit.text().strip()
        if not name:
            name = self.grouping.name or "Grouping"
            self.title_edit.setText(name)
        self.grouping.name = name
        self._on_changed()

    def _on_height_range_changed(self) -> None:
        """Keep min ≤ max and write the height range into state."""
        if self._height_min.value() > self._height_max.value():
            sender = self.sender()
            if sender is self._height_min:
                self._height_max.setValue(self._height_min.value())
            else:
                self._height_min.setValue(self._height_max.value())
        self.grouping.height_min_m = round(self._height_min.value(), 1)
        self.grouping.height_max_m = round(self._height_max.value(), 1)
        self._on_changed()

    def _on_role_changed(self) -> None:
        """Store the selected Inner/Outer wall types on the grouping."""
        if not self._split_roles:
            self.grouping.inner = True
            self.grouping.outer = False
        else:
            self.grouping.inner = self._inner_check.isChecked()
            self.grouping.outer = self._outer_check.isChecked()
        self._on_changed()

    def set_split_roles(self, enabled: bool) -> None:
        """Show or hide the Inner/Outer selector.

        :param enabled: Whether exposition split is active.
        """
        self._split_roles = enabled
        self._role_box.setVisible(enabled)
        if enabled:
            self.grouping.inner = self._inner_check.isChecked()
            self.grouping.outer = self._outer_check.isChecked()
        else:
            self.grouping.inner = True
            self.grouping.outer = False

    def _rebuild_table(self) -> None:
        """Redraw subgroup rows from the backing grouping."""
        self._syncing = True
        self.table.setRowCount(0)
        n = len(self.grouping.subgroups)
        for i, sg in enumerate(self.grouping.subgroups):
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setRowHeight(row, _SUBGROUP_ROW_HEIGHT)
            self.table.setItem(row, 0, self._readonly_item(str(i + 1)))

            is_last = i == n - 1
            cell = QWidget()
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(2, 0, 2, 0)
            cell_layout.setSpacing(4)
            cell_layout.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

            if is_last:
                lo_label = QLabel("-inf")
                lo_label.setProperty("is_lo_label", True)
                lo_label.setFixedWidth(82)
                lo_label.setAlignment(Qt.AlignCenter)
                cell_layout.addWidget(lo_label)
            else:
                lo_spin = QDoubleSpinBox()
                lo_spin.setDecimals(0)
                lo_spin.setSingleStep(FORCE_BIN_STEP)
                lo_spin.setRange(self._lowest, 0.0)
                lo_spin.setValue(snap_to_step(sg.lo, FORCE_BIN_STEP))
                lo_spin.valueChanged.connect(self._on_edit)
                lo_spin.setProperty("is_lo_spin", True)
                self._compact_force_spin(lo_spin)
                cell_layout.addWidget(lo_spin)

            mid_label = QLabel("< n_y \u2264")
            mid_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            cell_layout.addWidget(mid_label)
            hi_label = QLabel()
            hi_label.setProperty("is_hi_label", True)
            hi_label.setFixedWidth(48)
            hi_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            hi_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            cell_layout.addWidget(hi_label)
            self.table.setCellWidget(row, 1, cell)

            diameter, spacing = parse_reinforcement(sg.reinforcement)
            diam_spin = QSpinBox()
            diam_spin.setRange(1, 99)
            diam_spin.setValue(diameter)
            diam_spin.valueChanged.connect(self._on_edit)
            self.table.setCellWidget(row, 2, self._table_spin(diam_spin, 96))

            spac_spin = QSpinBox()
            spac_spin.setRange(1, 99)
            spac_spin.setValue(spacing)
            spac_spin.valueChanged.connect(self._on_edit)
            self.table.setCellWidget(row, 3, self._table_spin(spac_spin))

            th_spin = QSpinBox()
            th_spin.setRange(0, 500)
            th_spin.setSingleStep(THICKNESS_STEP_CM)
            th_spin.setValue(int(round(sg.thickness_cm)))
            th_spin.setProperty("manual_override", False)
            th_spin.valueChanged.connect(self._on_thickness_changed)
            self.table.setCellWidget(row, 4, self._table_spin(th_spin, 108))

        self._syncing = False
        self._recompute_bounds()
        self._update_validation()
        self._configure_table_columns()
        fit_table_height(self.table)

    @staticmethod
    def _readonly_item(text: str) -> QTableWidgetItem:
        """Return a centred, read-only table cell.

        :param text: Cell text.
        :returns: Read-only :class:`QTableWidgetItem`.
        """
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
        item.setTextAlignment(Qt.AlignCenter)
        return item

    def _row_widgets(self, row: int):
        """Return range, diameter, spacing and thickness widgets for a row.

        :param row: Table row index.
        :returns: ``(range_cell, diameter_spin, spacing_spin, thickness_spin)``.
        """
        cell = self.table.cellWidget(row, 1)
        diam = self._spin_from_cell(self.table.cellWidget(row, 2))
        spac = self._spin_from_cell(self.table.cellWidget(row, 3))
        th_spin = self._spin_from_cell(self.table.cellWidget(row, 4))
        return cell, diam, spac, th_spin

    def _lo_widget(self, cell: QWidget):
        """Return the lower-bound spin box or label inside a range cell.

        :param cell: Range cell widget.
        :returns: ``QDoubleSpinBox`` or ``QLabel``.
        """
        for idx in range(cell.layout().count()):
            widget = cell.layout().itemAt(idx).widget()
            if widget and (
                widget.property("is_lo_spin") or widget.property("is_lo_label")
            ):
                return widget
        return None

    def _hi_label(self, cell: QWidget) -> QLabel:
        """Return the upper-bound label inside a range cell.

        :param cell: Range cell widget.
        :returns: The hi :class:`QLabel`.
        """
        for idx in range(cell.layout().count()):
            widget = cell.layout().itemAt(idx).widget()
            if widget and widget.property("is_hi_label"):
                return widget
        raise RuntimeError("hi label not found")

    def _recompute_bounds(self) -> None:
        """Cascade upper bounds: hi of band n equals lo of band n-1."""
        n = self.table.rowCount()
        prev_lo = 0.0
        for row in range(n):
            cell, _diam, _spac, _th = self._row_widgets(row)
            hi_label = self._hi_label(cell)
            hi_label.setText(f"{prev_lo:g}")
            lo_widget = self._lo_widget(cell)
            if row == n - 1:
                continue
            lo_spin = lo_widget
            if isinstance(lo_spin, QDoubleSpinBox):
                max_allowed = prev_lo - FORCE_BIN_STEP if row > 0 else -FORCE_BIN_STEP
                lo_spin.blockSignals(True)
                lo_spin.setMaximum(max_allowed if row > 0 else -FORCE_BIN_STEP)
                lo_spin.setMinimum(self._lowest)
                snapped = snap_to_step(lo_spin.value(), FORCE_BIN_STEP)
                if row > 0 and snapped >= prev_lo:
                    snapped = snap_to_step(prev_lo - FORCE_BIN_STEP, FORCE_BIN_STEP)
                if snapped >= 0:
                    snapped = -FORCE_BIN_STEP
                lo_spin.setValue(snapped)
                lo_spin.blockSignals(False)
                prev_lo = lo_spin.value()

    def _on_thickness_changed(self, value: int) -> None:
        """Record manual thickness overrides when the value is not a step of 5."""
        sender = self.sender()
        if isinstance(sender, QSpinBox):
            if value % THICKNESS_STEP_CM != 0:
                sender.setProperty("manual_override", True)
            elif not sender.property("manual_override"):
                snapped = int(round(value / THICKNESS_STEP_CM) * THICKNESS_STEP_CM)
                if snapped != value:
                    sender.blockSignals(True)
                    sender.setValue(snapped)
                    sender.blockSignals(False)
        self._on_edit()

    def _on_edit(self) -> None:
        """Recompute bounds, read back state and notify listeners."""
        if self._syncing:
            return
        self._recompute_bounds()
        self._readback()
        self._update_validation()
        self._on_changed()

    def _readback(self) -> None:
        """Read widget values into the backing grouping."""
        subs: List[Subgroup] = []
        n = self.table.rowCount()
        prev_hi = 0.0
        for row in range(n):
            cell, diam_spin, spac_spin, th_spin = self._row_widgets(row)
            is_last = row == n - 1
            if is_last:
                lo = float("-inf")
            else:
                lo_widget = self._lo_widget(cell)
                lo = float(lo_widget.value()) if isinstance(lo_widget, QDoubleSpinBox) else float("-inf")
            subs.append(
                Subgroup(
                    index=row + 1,
                    lo=lo,
                    hi=prev_hi,
                    reinforcement=format_reinforcement(
                        diam_spin.value(), spac_spin.value()
                    ),
                    thickness_cm=float(th_spin.value()),
                )
            )
            if not is_last:
                prev_hi = lo
        self.grouping.subgroups = subs

    def _update_validation(self) -> None:
        """Show subgroup-chain validation feedback below the height range."""
        error = validate_subgroup_chain(self.grouping.subgroups, self._lowest)
        if error:
            self._validation_label.setText(error)
            self._validation_label.setStyleSheet("color:#d64545;font-weight:600;")
        else:
            self._validation_label.setText("Subgroup ranges are valid.")
            self._validation_label.setStyleSheet("color:#2f855a;font-weight:600;")

    def _add_subgroup(self) -> None:
        """Insert a subgroup before the final ``-inf`` band."""
        self._readback()
        insert_at = max(len(self.grouping.subgroups) - 1, 1)
        prev_lo = (
            self.grouping.subgroups[insert_at - 1].lo
            if insert_at > 0
            else -FORCE_BIN_STEP
        )
        new_lo = snap_to_step(prev_lo - FORCE_BIN_STEP, FORCE_BIN_STEP)
        if new_lo >= prev_lo:
            new_lo = snap_to_step(prev_lo - FORCE_BIN_STEP, FORCE_BIN_STEP)
        self.grouping.subgroups.insert(
            insert_at,
            Subgroup(
                insert_at + 1,
                new_lo,
                prev_lo,
                format_reinforcement(18, 15),
                float((insert_at + 1) * THICKNESS_STEP_CM + 25),
            ),
        )
        self._rebuild_table()
        self._on_changed()

    def _delete_subgroup(self) -> None:
        """Remove the selected subgroup, keeping at least two."""
        if len(self.grouping.subgroups) <= 2:
            return
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        if not rows:
            rows = [len(self.grouping.subgroups) - 2]
        self._readback()
        for row in rows:
            if 0 <= row < len(self.grouping.subgroups):
                del self.grouping.subgroups[row]
        self._rebuild_table()
        self._on_changed()


class GroupingTab(QWidget):
    """The Grouping tab widget.

    Emits :attr:`proceedRequested` when grouping coverage is complete.
    """

    proceedRequested = Signal()

    def __init__(self, state: AppState, on_changed: Callable[[], None]) -> None:
        """Create the tab.

        :param state: Shared application state.
        :param on_changed: Callback invoked when groupings change.
        """
        super().__init__()
        self.state = state
        self._state_changed = on_changed
        self._grouping_cards: List[GroupingCard] = []
        self._build_ui()
        self._refresh_proceed()

    def _build_ui(self) -> None:
        """Assemble the scrollable layout for the tab."""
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

        self._heights_panel = CollapsiblePanel(
            "Available Wall Heights",
            "Distinct surface heights from the uploaded geometry (read-only). "
            "Covered heights are grayed out.",
        )
        self._heights_body = QVBoxLayout()
        heights_wrap = QWidget()
        heights_wrap.setLayout(self._heights_body)
        self._heights_panel.add_widget(heights_wrap)
        self._col.addWidget(self._heights_panel)

        create_row = QHBoxLayout()
        self._create_btn = QPushButton("Create Groupings")
        self._create_btn.clicked.connect(self._create_grouping)
        create_row.addWidget(self._create_btn)
        create_row.addStretch(1)
        self._col.addLayout(create_row)

        self._coverage_label = QLabel()
        self._coverage_label.setWordWrap(True)
        self._col.addWidget(self._coverage_label)

        self._groupings_area = QVBoxLayout()
        self._groupings_area.setSpacing(18)
        self._col.addLayout(self._groupings_area)
        self._col.addStretch(1)

        proceed_row = QHBoxLayout()
        proceed_row.addStretch(1)
        self._proceed_note = QLabel()
        self._proceed_note.setObjectName("Hint")
        proceed_row.addWidget(self._proceed_note)
        self._proceed_btn = QPushButton("Proceed")
        self._proceed_btn.clicked.connect(self.proceedRequested.emit)
        proceed_row.addWidget(self._proceed_btn)
        root.addLayout(proceed_row)

    @staticmethod
    def _add_wrapped_badges(
        parent_layout: QVBoxLayout,
        heights: List[float],
        role: Optional[str],
        covered: set[tuple[Optional[str], float]],
        columns: int = 8,
    ) -> None:
        """Add height badges in a grid so they wrap instead of scrolling sideways.

        :param parent_layout: Layout that receives the badge grid.
        :param heights: Distinct heights to display.
        :param role: ``Inner``/``Outer`` for colouring, or ``None``.
        :param covered: Set of ``(role, height)`` pairs already covered.
        :param columns: Maximum badges per row.
        """
        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for index, height in enumerate(heights):
            is_covered = (role, height) in covered
            grid.addWidget(
                HeightBadge(height, role, covered=is_covered),
                index // columns,
                index % columns,
            )
        parent_layout.addWidget(grid_host)

    def refresh(self) -> None:
        """Rebuild the height overview and ensure cards use current bounds."""
        while self._heights_body.count():
            item = self._heights_body.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        try:
            grouped = backend.heights_grouped(self.state)
            h_min, h_max = backend.height_span(self.state)
            covered = covered_height_pairs(self.state)
        except Exception:  # noqa: BLE001 - geometry may be incomplete
            grouped = {}
            h_min, h_max = 0.0, 0.0
            covered = set()

        if not grouped:
            self._heights_body.addWidget(QLabel("Upload geometry to see wall heights."))
        else:
            for role, heights in grouped.items():
                if role is not None:
                    header = QLabel(f"{role} walls")
                    header.setStyleSheet(
                        "font-weight:700;color:%s;"
                        % ("#2f6fed" if role == "Inner" else "#1e7d46")
                    )
                    self._heights_body.addWidget(header)
                self._add_wrapped_badges(self._heights_body, heights, role, covered)

        split_roles = self.state.exposition_csv is not None
        for card in self._grouping_cards:
            card._height_bounds = (h_min, h_max)
            card._height_min.setRange(h_min, h_max)
            card._height_max.setRange(h_min, h_max)
            card.set_split_roles(split_roles)

        self._update_coverage()
        self._refresh_proceed()

    def _create_grouping(self) -> None:
        """Create a new grouping with default subgroups and full height span."""
        lowest = (
            self.state.lowest_ny_min
            if self.state.lowest_ny_min is not None
            else -10000.0
        )
        try:
            h_min, h_max = backend.height_span(self.state)
        except (KeyError, ValueError, OSError):
            h_min, h_max = 0.0, 10.0
        grouping = Grouping(
            name=f"Grouping {len(self.state.groupings) + 1}",
            height_min_m=h_min,
            height_max_m=h_max,
            inner=True,
            outer=self.state.exposition_csv is not None,
        )
        grouping.subgroups = default_subgroups(lowest, 2)
        self.state.groupings.append(grouping)
        card = GroupingCard(
            grouping,
            lowest,
            (h_min, h_max),
            self.state.exposition_csv is not None,
            self._on_changed,
            self._delete_grouping,
        )
        self._grouping_cards.append(card)
        self._groupings_area.addWidget(card)
        self.refresh()
        self._on_changed()

    def _on_changed(self) -> None:
        """Notify listeners and refresh coverage / proceed gating."""
        self._update_coverage()
        self._refresh_proceed()
        self._state_changed()

    def _update_coverage(self) -> None:
        """Show whether all wall heights are covered by groupings."""
        error = validate_grouping_coverage(self.state)
        if error:
            self._coverage_label.setText(error)
            self._coverage_label.setStyleSheet("color:#d64545;font-weight:600;")
        elif self.state.groupings:
            self._coverage_label.setText("All wall heights are covered by groupings.")
            self._coverage_label.setStyleSheet("color:#2f855a;font-weight:600;")
        else:
            self._coverage_label.setText(
                "Create groupings that cover every available wall height."
            )
            self._coverage_label.setStyleSheet("color:#7b8794;font-weight:600;")

    def _refresh_proceed(self) -> None:
        """Enable Proceed only when every wall height has a matching grouping."""
        ready = validate_grouping_coverage(self.state) is None
        self._proceed_btn.setEnabled(ready)
        if ready:
            self._proceed_note.setText("")
        else:
            self._proceed_note.setText("Cover all wall heights to proceed.")

    def _delete_grouping(self, card: GroupingCard) -> None:
        """Remove a grouping card and its backing state entry.

        :param card: Card to delete.
        """
        if card.grouping in self.state.groupings:
            self.state.groupings.remove(card.grouping)
        self._grouping_cards.remove(card)
        card.setParent(None)
        card.deleteLater()
        self._on_changed()

    def load_from_state(self) -> None:
        """Rebuild grouping cards from the current :attr:`state`."""
        while self._grouping_cards:
            card = self._grouping_cards.pop()
            card.setParent(None)
            card.deleteLater()

        lowest = (
            self.state.lowest_ny_min
            if self.state.lowest_ny_min is not None
            else -10000.0
        )
        try:
            h_min, h_max = backend.height_span(self.state)
        except (KeyError, ValueError, OSError):
            h_min, h_max = 0.0, 10.0

        split_roles = self.state.exposition_csv is not None
        for grouping in self.state.groupings:
            card = GroupingCard(
                grouping,
                lowest,
                (h_min, h_max),
                split_roles,
                self._on_changed,
                self._delete_grouping,
            )
            self._grouping_cards.append(card)
            self._groupings_area.addWidget(card)

        self.refresh()
        self._refresh_proceed()
