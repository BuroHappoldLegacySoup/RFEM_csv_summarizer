"""Outputs tab: choose deliverables and run generation in a worker thread."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import QObject, QRect, QSize, Qt, QSortFilterProxyModel, QThread, Signal
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPixmap,
    QStandardItem,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QStyle,
    QStyleOptionComboBox,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gui import backend
from gui.backend import (
    AppState,
    MESH_CMAP_CHOICES,
    MESH_CMAP_TOOLTIPS,
    OutputSelection,
    ensure_mesh_colormaps_registered,
)
from gui.style import Card

#: Height of colormap preview bars in the Plot scale dropdown.
_CMAP_PREVIEW_H = 22
#: Cached RGB samples per colormap name (length = sample count).
_CMAP_RGB_CACHE: Dict[str, np.ndarray] = {}


def _cmap_rgb_samples(cmap_name: str, samples: int = 256) -> np.ndarray:
    """Return cached ``(samples, 3)`` uint8 RGB samples for ``cmap_name``."""
    key = f"{cmap_name}:{samples}"
    cached = _CMAP_RGB_CACHE.get(key)
    if cached is not None:
        return cached
    import matplotlib.pyplot as plt

    ensure_mesh_colormaps_registered()
    cmap = plt.get_cmap(cmap_name)
    gradient = np.linspace(0.0, 1.0, samples, dtype=float)
    rgb = (cmap(gradient)[:, :3] * 255.0).astype(np.uint8)
    _CMAP_RGB_CACHE[key] = rgb
    return rgb


def _paint_cmap_gradient(painter: QPainter, rect: QRect, cmap_name: str) -> None:
    """Fill ``rect`` with a horizontal colormap gradient spanning its full width."""
    if rect.width() <= 0 or rect.height() <= 0:
        return
    rgb = _cmap_rgb_samples(cmap_name)
    width = rect.width()
    for x in range(width):
        # Map pixel column to colormap sample.
        sample = rgb[int(x * (len(rgb) - 1) / max(width - 1, 1))]
        painter.setPen(QColor(int(sample[0]), int(sample[1]), int(sample[2])))
        painter.drawLine(
            rect.left() + x,
            rect.top(),
            rect.left() + x,
            rect.bottom(),
        )


class _CmapItemDelegate(QStyledItemDelegate):
    """Paint each dropdown row as a full-width colormap bar."""

    def paint(self, painter, option, index) -> None:  # noqa: ANN001
        painter.save()
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(option.rect, option.palette.alternateBase())
        else:
            painter.fillRect(option.rect, option.palette.base())

        # Inset slightly so the bar doesn't touch cell borders.
        bar = option.rect.adjusted(4, 3, -4, -3)
        name = index.data(Qt.UserRole)
        if name:
            _paint_cmap_gradient(painter, bar, str(name))
        painter.restore()

    def sizeHint(self, option, index) -> QSize:  # noqa: ANN001
        hint = super().sizeHint(option, index)
        return QSize(max(hint.width(), 200), _CMAP_PREVIEW_H + 8)


class _CmapComboBox(QComboBox):
    """Combo box that draws the selected colormap across the full edit field."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setItemDelegate(_CmapItemDelegate(self))
        self.setMinimumHeight(_CMAP_PREVIEW_H + 14)
        self.view().setUniformItemSizes(True)

    def showPopup(self) -> None:  # noqa: N802
        """Widen the popup list to at least the combo width."""
        self.view().setMinimumWidth(max(self.width(), 240))
        super().showPopup()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        painter = QPainter(self)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        # Avoid drawing empty text over our gradient.
        opt.currentText = ""
        style = self.style()
        style.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt, painter, self)
        field = style.subControlRect(
            QStyle.ComplexControl.CC_ComboBox,
            opt,
            QStyle.SubControl.SC_ComboBoxEditField,
            self,
        )
        name = self.currentData()
        if name:
            _paint_cmap_gradient(painter, field.adjusted(1, 1, -1, -1), str(name))
        painter.end()


class _Worker(QObject):
    """Runs :func:`gui.backend.generate_outputs` off the UI thread."""

    progress = Signal(str)
    finished = Signal(list, list)
    failed = Signal(str)

    def __init__(self, state: AppState, selection: OutputSelection, out_dir: Path) -> None:
        """Store the run parameters.

        :param state: Application state snapshot.
        :param selection: Output selection.
        :param out_dir: Destination directory.
        """
        super().__init__()
        self._state = state
        self._selection = selection
        self._out_dir = out_dir

    def run(self) -> None:
        """Execute generation and emit progress/finished/failed signals."""
        try:
            written, messages = backend.generate_outputs(
                self._state,
                self._selection,
                self._out_dir,
                progress=self.progress.emit,
            )
            self.finished.emit([str(p) for p in written], messages)
        except Exception as exc:  # noqa: BLE001 - reported to the UI
            self.failed.emit(str(exc))


class _PlotScalePanel(QFrame):
    """Histogram of force values with percentile sliders and absolute range edits."""

    def __init__(self, state: AppState, on_changed: Callable[[], None]) -> None:
        """Create the panel bound to shared application state.

        :param state: Shared application state.
        :param on_changed: Callback when the scale range changes.
        """
        super().__init__()
        self.state = state
        self._on_changed = on_changed
        self._updating = False
        self._cached_values: Optional[np.ndarray] = None
        self._cache_key: Optional[tuple] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self._title = QLabel()
        self._title.setObjectName("CardTitle")
        layout.addWidget(self._title)

        self._figure = Figure(figsize=(6.0, 2.4), dpi=100)
        self._canvas = FigureCanvas(self._figure)
        self._canvas.setMinimumHeight(180)
        layout.addWidget(self._canvas)

        self._hint = QLabel(
            "Use the percentile sliders or type absolute limits (kN/m). "
            "Blue bars are included in the mesh scale; grey are clipped."
        )
        self._hint.setObjectName("Hint")
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)

        lo_row = QHBoxLayout()
        lo_row.addWidget(QLabel("Lower percentile:"))
        self._lo_slider = QSlider(Qt.Orientation.Horizontal)
        self._lo_slider.setRange(0, 99)
        self._lo_slider.setValue(int(round(self.state.plot_scale_lo_pct)))
        self._lo_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._lo_slider.setTickInterval(10)
        self._lo_slider.valueChanged.connect(self._on_lo_slider_changed)
        lo_row.addWidget(self._lo_slider, 1)
        self._lo_pct_label = QLabel()
        self._lo_pct_label.setMinimumWidth(36)
        lo_row.addWidget(self._lo_pct_label)
        layout.addLayout(lo_row)

        hi_row = QHBoxLayout()
        hi_row.addWidget(QLabel("Upper percentile:"))
        self._hi_slider = QSlider(Qt.Orientation.Horizontal)
        self._hi_slider.setRange(1, 100)
        self._hi_slider.setValue(int(round(self.state.plot_scale_hi_pct)))
        self._hi_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._hi_slider.setTickInterval(10)
        self._hi_slider.valueChanged.connect(self._on_hi_slider_changed)
        hi_row.addWidget(self._hi_slider, 1)
        self._hi_pct_label = QLabel()
        self._hi_pct_label.setMinimumWidth(36)
        hi_row.addWidget(self._hi_pct_label)
        layout.addLayout(hi_row)

        range_row = QHBoxLayout()
        range_row.addWidget(QLabel("Scale range (kN/m):"))
        self._vmin_edit = QLineEdit()
        self._vmin_edit.setPlaceholderText("min")
        self._vmin_edit.setMaximumWidth(110)
        self._vmin_edit.editingFinished.connect(self._on_range_edits_finished)
        range_row.addWidget(self._vmin_edit)
        range_row.addWidget(QLabel("to"))
        self._vmax_edit = QLineEdit()
        self._vmax_edit.setPlaceholderText("max")
        self._vmax_edit.setMaximumWidth(110)
        self._vmax_edit.editingFinished.connect(self._on_range_edits_finished)
        range_row.addWidget(self._vmax_edit)
        range_row.addStretch(1)
        layout.addLayout(range_row)

        cmap_row = QHBoxLayout()
        cmap_row.addWidget(QLabel("Colormap:"))
        self._cmap_combo = _CmapComboBox()
        self._populate_cmap_combo()
        self._cmap_combo.currentIndexChanged.connect(self._on_cmap_index_changed)
        cmap_row.addWidget(self._cmap_combo, 1)
        layout.addLayout(cmap_row)

        self._scale_label = QLabel()
        self._scale_label.setObjectName("Hint")
        layout.addWidget(self._scale_label)

    def _values_cache_key(self) -> tuple:
        """Return a key that invalidates when force data or selection changes."""
        return (
            str(self.state.results_csv) if self.state.results_csv else None,
            self.state.force_component,
            self.state.force_case,
        )

    def _ensure_values(self) -> Optional[np.ndarray]:
        """Load and cache force values for the current results / force selection."""
        key = self._values_cache_key()
        if self._cache_key != key:
            previous_key = self._cache_key
            values = backend.force_values_for_plots(self.state)
            self._cached_values = (
                np.asarray(values, dtype=float) if values else np.asarray([], dtype=float)
            )
            self._cache_key = key
            if self._cached_values.size > 0:
                self._clamp_percentiles()
                dataset_changed = previous_key is not None and previous_key != key
                if dataset_changed or (
                    self.state.plot_scale_vmin is None or self.state.plot_scale_vmax is None
                ):
                    # New force/results → rebuild absolute limits from percentiles.
                    self._apply_percentiles_to_values(self._cached_values)
                else:
                    # Session restore / first paint with absolute limits → sync percentiles.
                    self._apply_values_to_percentiles(self._cached_values)
        return self._cached_values

    @staticmethod
    def _percentile_of(arr: np.ndarray, value: float) -> float:
        """Return the percentile rank of ``value`` within ``arr`` (0–100)."""
        if arr.size == 0:
            return 0.0
        return float(100.0 * np.mean(arr <= value))

    @staticmethod
    def _format_force(value: float) -> str:
        """Format a force value for the range edit boxes."""
        text = f"{value:.6g}"
        return text

    def _clamp_percentiles(self) -> None:
        """Keep lower < upper (at least 1 percentile apart)."""
        lo = int(round(self.state.plot_scale_lo_pct))
        hi = int(round(self.state.plot_scale_hi_pct))
        lo = max(0, min(99, lo))
        hi = max(1, min(100, hi))
        if lo >= hi:
            if lo >= 99:
                lo, hi = 98, 99
            else:
                hi = lo + 1
        self.state.plot_scale_lo_pct = float(lo)
        self.state.plot_scale_hi_pct = float(hi)

    def _apply_percentiles_to_values(self, arr: np.ndarray) -> None:
        """Set absolute limits from the current percentiles and update edit boxes."""
        lo_pct = float(self.state.plot_scale_lo_pct)
        hi_pct = float(self.state.plot_scale_hi_pct)
        cut_lo = float(np.percentile(arr, lo_pct))
        cut_hi = float(np.percentile(arr, hi_pct))
        if cut_hi < cut_lo:
            cut_lo, cut_hi = cut_hi, cut_lo
        self.state.plot_scale_vmin = cut_lo
        self.state.plot_scale_vmax = cut_hi
        self._sync_edits_from_state()

    def _apply_values_to_percentiles(self, arr: np.ndarray) -> None:
        """Set percentiles from absolute limits and update the sliders."""
        vmin = float(self.state.plot_scale_vmin)  # type: ignore[arg-type]
        vmax = float(self.state.plot_scale_vmax)  # type: ignore[arg-type]
        if vmax < vmin:
            vmin, vmax = vmax, vmin
            self.state.plot_scale_vmin = vmin
            self.state.plot_scale_vmax = vmax
        lo = self._percentile_of(arr, vmin)
        hi = self._percentile_of(arr, vmax)
        lo = max(0.0, min(99.0, lo))
        hi = max(1.0, min(100.0, hi))
        if lo >= hi:
            if lo >= 99.0:
                lo, hi = 98.0, 99.0
            else:
                hi = min(100.0, lo + 1.0)
        self.state.plot_scale_lo_pct = lo
        self.state.plot_scale_hi_pct = hi
        self._sync_sliders_from_state()

    def refresh(self, *, redraw_histogram: bool = True) -> None:
        """Redraw the histogram and update the rounded scale readout.

        :param redraw_histogram: When ``False``, only refresh the scale label
            (used when a control moves and the hist is redrawn separately).
        """
        force_label = f"{self.state.force_component} {self.state.force_case.lower()}"
        self._title.setText(f"Force distribution — {force_label}")

        arr = self._ensure_values()
        if arr is None or arr.size == 0:
            self._figure.clear()
            ax = self._figure.add_subplot(111)
            ax.text(
                0.5,
                0.5,
                "Upload a results CSV on the Inputs tab to preview force values.",
                ha="center",
                va="center",
                transform=ax.transAxes,
                color="#7b8794",
            )
            ax.set_axis_off()
            self._scale_label.setText("")
            self._canvas.draw_idle()
            return

        # Keep absolute limits in sync with percentiles when missing or data changed.
        if self.state.plot_scale_vmin is None or self.state.plot_scale_vmax is None:
            self._clamp_percentiles()
            self._apply_percentiles_to_values(arr)

        if redraw_histogram:
            self._draw_histogram(arr)

        self._update_scale_label()
        self._canvas.draw_idle()

    def _cutoffs(self, arr: np.ndarray) -> Tuple[float, float]:
        """Return the active lower/upper cutoffs for the histogram."""
        if self.state.plot_scale_vmin is not None and self.state.plot_scale_vmax is not None:
            cut_lo = float(self.state.plot_scale_vmin)
            cut_hi = float(self.state.plot_scale_vmax)
            if cut_hi < cut_lo:
                cut_lo, cut_hi = cut_hi, cut_lo
            return cut_lo, cut_hi
        lo_pct = float(self.state.plot_scale_lo_pct)
        hi_pct = float(self.state.plot_scale_hi_pct)
        return float(np.percentile(arr, lo_pct)), float(np.percentile(arr, hi_pct))

    def _draw_histogram(self, arr: np.ndarray) -> None:
        """Draw the force histogram with bars zoomed to the selected window.

        :param arr: Force values array.
        """
        self._figure.clear()
        ax = self._figure.add_subplot(111)
        data_lo, data_hi = float(np.min(arr)), float(np.max(arr))
        lo_pct = float(self.state.plot_scale_lo_pct)
        hi_pct = float(self.state.plot_scale_hi_pct)
        cut_lo, cut_hi = self._cutoffs(arr)

        span = max(data_hi - data_lo, abs(cut_hi - cut_lo), 1e-9)
        if lo_pct <= 0.0 and hi_pct >= 100.0 and cut_lo <= data_lo and cut_hi >= data_hi:
            x_left, x_right = data_lo, data_hi
        else:
            margin = 0.04 * max(cut_hi - cut_lo, span * 0.25)
            x_left = data_lo if cut_lo <= data_lo else max(data_lo, cut_lo - margin)
            x_right = data_hi if cut_hi >= data_hi else min(data_hi, cut_hi + margin)

        if x_right <= x_left:
            x_right = x_left + max(abs(x_left) * 1e-3, 1e-6)

        pad = 0.02 * (x_right - x_left)
        ax.set_xlim(x_left - pad, x_right + pad)

        visible = arr[(arr >= x_left) & (arr <= x_right)]
        if visible.size == 0:
            visible = arr
        bins = min(50, max(10, int(visible.size ** 0.5)))
        counts, edges = np.histogram(visible, bins=bins, range=(x_left, x_right))
        centers = 0.5 * (edges[:-1] + edges[1:])
        widths = np.diff(edges)

        included = (centers >= cut_lo) & (centers <= cut_hi)
        include_label = f"P{lo_pct:.0f}–P{hi_pct:.0f}"
        ax.bar(
            centers[included],
            counts[included],
            width=widths[included],
            align="center",
            color="#2f6fed",
            alpha=0.85,
            edgecolor="white",
            linewidth=0.4,
            label=include_label,
        )
        excluded = ~included
        if np.any(excluded):
            ax.bar(
                centers[excluded],
                counts[excluded],
                width=widths[excluded],
                align="center",
                color="#cbd2d9",
                alpha=0.9,
                edgecolor="white",
                linewidth=0.4,
                label="Clipped",
            )

        if cut_lo > data_lo:
            ax.axvline(
                cut_lo,
                color="#d64545",
                linestyle="--",
                linewidth=1.4,
                label=f"Lower {cut_lo:g}",
            )
        if cut_hi < data_hi:
            ax.axvline(
                cut_hi,
                color="#d64545",
                linestyle="--",
                linewidth=1.4,
                label=f"Upper {cut_hi:g}",
            )
        ax.set_xlabel("kN/m")
        ax.set_ylabel("Count")
        ax.set_title(
            f"View: from {x_left:g} to {x_right:g} kN/m  ·  "
            f"full data: from {data_lo:g} to {data_hi:g} ({len(arr):,} points)"
        )
        ax.grid(True, axis="y", alpha=0.25)
        ax.legend(loc="upper right", fontsize=8, framealpha=0.9)
        self._figure.tight_layout()

    def _update_scale_label(self) -> None:
        """Refresh percentile labels, edit boxes, and the rounded scale readout."""
        lo_pct = self.state.plot_scale_lo_pct
        hi_pct = self.state.plot_scale_hi_pct
        self._lo_pct_label.setText(f"{lo_pct:.0f}%")
        self._hi_pct_label.setText(f"{hi_pct:.0f}%")
        self._sync_edits_from_state()
        try:
            vmin, vmax = backend.resolve_mesh_scale_limits(self.state)
            self._scale_label.setText(
                f"Rounded plot scale: [{vmin:g}, {vmax:g}] kN/m "
                f"(chosen range ≈ P{lo_pct:.1f}–P{hi_pct:.1f})"
            )
        except ValueError as exc:
            self._scale_label.setText(str(exc))

    def _refresh_after_change(self) -> None:
        """Redraw histogram/labels after a scale control change."""
        arr = self._ensure_values()
        if arr is not None and arr.size > 0:
            self._draw_histogram(arr)
            self._update_scale_label()
            self._canvas.draw_idle()
        else:
            self._update_scale_label()
        self._on_changed()

    def _on_lo_slider_changed(self, value: int) -> None:
        """Store the lower percentile, sync absolute limits, and refresh.

        :param value: Slider value (0–99).
        """
        if self._updating:
            return
        self.state.plot_scale_lo_pct = float(value)
        if self.state.plot_scale_lo_pct >= self.state.plot_scale_hi_pct:
            self.state.plot_scale_hi_pct = min(100.0, self.state.plot_scale_lo_pct + 1.0)
        self._clamp_percentiles()
        self._sync_sliders_from_state()
        arr = self._ensure_values()
        if arr is not None and arr.size > 0:
            self._apply_percentiles_to_values(arr)
        self._refresh_after_change()

    def _on_hi_slider_changed(self, value: int) -> None:
        """Store the upper percentile, sync absolute limits, and refresh.

        :param value: Slider value (1–100).
        """
        if self._updating:
            return
        self.state.plot_scale_hi_pct = float(value)
        if self.state.plot_scale_hi_pct <= self.state.plot_scale_lo_pct:
            self.state.plot_scale_lo_pct = max(0.0, self.state.plot_scale_hi_pct - 1.0)
        self._clamp_percentiles()
        self._sync_sliders_from_state()
        arr = self._ensure_values()
        if arr is not None and arr.size > 0:
            self._apply_percentiles_to_values(arr)
        self._refresh_after_change()

    def _on_range_edits_finished(self) -> None:
        """Parse absolute limits from the edit boxes and sync percentiles."""
        if self._updating:
            return
        try:
            vmin = float(self._vmin_edit.text().strip().replace(",", "."))
            vmax = float(self._vmax_edit.text().strip().replace(",", "."))
        except ValueError:
            self._sync_edits_from_state()
            return
        if not (np.isfinite(vmin) and np.isfinite(vmax)):
            self._sync_edits_from_state()
            return
        if vmax < vmin:
            vmin, vmax = vmax, vmin
        self.state.plot_scale_vmin = vmin
        self.state.plot_scale_vmax = vmax
        arr = self._ensure_values()
        if arr is not None and arr.size > 0:
            self._apply_values_to_percentiles(arr)
        self._refresh_after_change()

    def _populate_cmap_combo(self) -> None:
        """Fill the colormap dropdown (full-width colour bars, names as tooltips)."""
        ensure_mesh_colormaps_registered()
        self._updating = True
        self._cmap_combo.clear()
        current = self.state.plot_cmap if self.state.plot_cmap in MESH_CMAP_CHOICES else "turbo"
        selected = 0
        for index, name in enumerate(MESH_CMAP_CHOICES):
            self._cmap_combo.addItem("", name)
            self._cmap_combo.setItemData(index, name, Qt.UserRole)
            tip = MESH_CMAP_TOOLTIPS.get(name, name)
            self._cmap_combo.setItemData(index, tip, Qt.ToolTipRole)
            if name == current:
                selected = index
        self._cmap_combo.setCurrentIndex(selected)
        self._cmap_combo.setToolTip(MESH_CMAP_TOOLTIPS.get(current, current))
        self._updating = False

    def _on_cmap_index_changed(self, index: int) -> None:
        """Store the selected matplotlib colormap name from item data."""
        if self._updating or index < 0:
            return
        name = self._cmap_combo.itemData(index)
        if not name:
            return
        self.state.plot_cmap = str(name)
        self._cmap_combo.setToolTip(MESH_CMAP_TOOLTIPS.get(str(name), str(name)))
        self._on_changed()

    def _sync_sliders_from_state(self) -> None:
        """Align both percentile sliders with :attr:`AppState` without emitting."""
        lo = int(round(self.state.plot_scale_lo_pct))
        hi = int(round(self.state.plot_scale_hi_pct))
        self._updating = True
        if self._lo_slider.value() != lo:
            self._lo_slider.setValue(lo)
        if self._hi_slider.value() != hi:
            self._hi_slider.setValue(hi)
        self._updating = False

    def _sync_edits_from_state(self) -> None:
        """Align the absolute range edit boxes with :attr:`AppState`."""
        self._updating = True
        if self.state.plot_scale_vmin is not None:
            self._vmin_edit.setText(self._format_force(float(self.state.plot_scale_vmin)))
        if self.state.plot_scale_vmax is not None:
            self._vmax_edit.setText(self._format_force(float(self.state.plot_scale_vmax)))
        self._updating = False

    def sync_from_state(self) -> None:
        """Align the sliders, edits, and colormap with :attr:`AppState`."""
        self._clamp_percentiles()
        self._sync_sliders_from_state()
        self._sync_edits_from_state()
        cmap = self.state.plot_cmap if self.state.plot_cmap in MESH_CMAP_CHOICES else "turbo"
        index = self._cmap_combo.findData(cmap)
        if index >= 0 and self._cmap_combo.currentIndex() != index:
            self._updating = True
            self._cmap_combo.setCurrentIndex(index)
            self._updating = False
        self._cmap_combo.setToolTip(MESH_CMAP_TOOLTIPS.get(cmap, cmap))


class _MultiColumnFilterProxy(QSortFilterProxyModel):
    """Case-insensitive filter that matches text against every column."""

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._needle = ""

    def set_filter_text(self, text: str) -> None:
        """Update the free-text filter and re-evaluate rows."""
        self._needle = text.strip().lower()
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent) -> bool:  # noqa: N802
        if not self._needle:
            return True
        model = self.sourceModel()
        if model is None:
            return True
        columns = model.columnCount()
        for col in range(columns):
            index = model.index(source_row, col, source_parent)
            value = str(model.data(index) or "").lower()
            if self._needle in value:
                return True
        return False

    def lessThan(self, left, right) -> bool:  # noqa: N802
        """Prefer numeric compare when UserRole holds a float."""
        left_num = left.data(Qt.UserRole)
        right_num = right.data(Qt.UserRole)
        if isinstance(left_num, (int, float)) and isinstance(right_num, (int, float)):
            return float(left_num) < float(right_num)
        left_text = str(left.data(Qt.DisplayRole) or "")
        right_text = str(right.data(Qt.DisplayRole) or "")
        return left_text.lower() < right_text.lower()


class _SurfacePlotDialog(QDialog):
    """Popup window showing geometry / force-mesh PNGs for one surface."""

    def __init__(self, flaeche: int, png_paths: List[Path], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Surface {flaeche}")
        self.resize(900, 700)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs, 1)
        for path in png_paths:
            label = QLabel()
            label.setAlignment(Qt.AlignCenter)
            pix = QPixmap(str(path))
            if not pix.isNull():
                label.setPixmap(
                    pix.scaled(
                        860,
                        640,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                )
            else:
                label.setText(f"Could not load {path.name}")
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(label)
            title = "Geometry" if "geometry" in path.stem.lower() else "Force mesh"
            tabs.addTab(scroll, title)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        buttons.clicked.connect(self.accept)
        layout.addWidget(buttons)


class _QuickSummaryPanel(QFrame):
    """Excel-equivalent summary table with filter, sort, and plot preview."""

    VISIBLE_ROWS = 10

    def __init__(self, state: AppState, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.state = state
        self._rows: List[dict] = []
        self._headers: List[str] = []
        self._model = QStandardItemModel(self)
        self._proxy = _MultiColumnFilterProxy(self)
        self._proxy.setSourceModel(self._model)
        self._proxy.setSortCaseSensitivity(Qt.CaseInsensitive)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Filter:"))
        self._filter_edit = QLineEdit()
        self._filter_edit.setPlaceholderText("Type to filter any column…")
        self._filter_edit.textChanged.connect(self._proxy.set_filter_text)
        filter_row.addWidget(self._filter_edit, 1)
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("Secondary")
        self._refresh_btn.clicked.connect(self.refresh)
        filter_row.addWidget(self._refresh_btn)
        layout.addLayout(filter_row)

        self._hint = QLabel(
            "Same columns as the Excel summary (except the blank Notes / Bemerkung "
            "column, which is Excel-only). Click headers to sort. "
            "Double-click a row to open the surface plot."
        )
        self._hint.setObjectName("Hint")
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)

        self._table = QTableView()
        self._table.setModel(self._proxy)
        self._table.setSortingEnabled(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.doubleClicked.connect(self._on_double_click)
        layout.addWidget(self._table)

        self._status = QLabel()
        self._status.setObjectName("Hint")
        layout.addWidget(self._status)

    def refresh(self) -> None:
        """Rebuild the table from the current application state."""
        if not self.state.geometry_complete() or self.state.results_csv is None:
            self._model.clear()
            self._rows = []
            self._headers = []
            self._status.setText("Upload geometry and results to preview the summary.")
            self._set_table_height()
            return
        try:
            headers, rows = backend.build_excel_summary_rows(self.state)
        except Exception as exc:  # noqa: BLE001
            self._model.clear()
            self._rows = []
            self._headers = []
            self._status.setText(f"Could not build summary: {exc}")
            self._set_table_height()
            return

        self._headers = headers
        self._rows = rows
        self._model.clear()
        self._model.setHorizontalHeaderLabels(headers)
        for row in rows:
            values = backend.excel_row_display_values(self.state, row)
            items = []
            for value in values:
                item = QStandardItem("" if value is None else str(value))
                item.setEditable(False)
                # Keep numeric sort where possible.
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    item.setData(float(value), Qt.UserRole)
                items.append(item)
            # Store surface id on the first column for popup lookup.
            items[0].setData(int(row["surface"]), Qt.UserRole + 1)
            self._model.appendRow(items)

        self._table.resizeColumnsToContents()
        self._set_table_height()
        self._status.setText(
            f"{len(rows)} wall(s). Showing {self.VISIBLE_ROWS} rows at a time — scroll for more."
        )

    def _set_table_height(self) -> None:
        """Size the viewport to about :attr:`VISIBLE_ROWS` data rows."""
        header_h = self._table.horizontalHeader().height()
        row_h = self._table.verticalHeader().defaultSectionSize()
        frame = 2 * self._table.frameWidth()
        self._table.setMinimumHeight(header_h + self.VISIBLE_ROWS * row_h + frame + 8)
        self._table.setMaximumHeight(header_h + self.VISIBLE_ROWS * row_h + frame + 24)

    def _on_double_click(self, proxy_index) -> None:
        """Open a surface plot popup for the double-clicked row."""
        if not proxy_index.isValid():
            return
        source_index = self._proxy.mapToSource(proxy_index.siblingAtColumn(0))
        item = self._model.itemFromIndex(source_index)
        if item is None:
            return
        flaeche = item.data(Qt.UserRole + 1)
        if flaeche is None:
            try:
                flaeche = int(item.text())
            except ValueError:
                return
        self._open_surface_plot(int(flaeche))

    def _open_surface_plot(self, flaeche: int) -> None:
        """Generate and show plots for ``flaeche`` in a dialog."""
        import shutil
        import tempfile

        from PySide6.QtWidgets import QApplication

        tmp = Path(tempfile.mkdtemp(prefix="rfem_surface_"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            paths = backend.preview_surface_plots(self.state, flaeche, tmp)
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            shutil.rmtree(tmp, ignore_errors=True)
            QMessageBox.warning(self, "Surface plot", str(exc))
            return
        QApplication.restoreOverrideCursor()
        try:
            if not paths:
                QMessageBox.information(
                    self,
                    "Surface plot",
                    f"No plot could be generated for surface {flaeche}.",
                )
                return
            dialog = _SurfacePlotDialog(flaeche, paths, parent=self)
            dialog.exec()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class OutputsTab(QWidget):
    """The Outputs tab widget."""

    def __init__(self, state: AppState, on_changed: Callable[[], None]) -> None:
        """Create the tab.

        :param state: Shared application state.
        :param on_changed: Callback invoked when selections change.
        """
        super().__init__()
        self.state = state
        self._on_changed = on_changed
        self._thread: QThread | None = None
        self._worker: _Worker | None = None
        self._level_checks: Dict[str, QCheckBox] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        """Assemble the scrollable output-selection layout."""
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

        card = Card("Outputs", "Select what to generate from the uploaded data.")

        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel("Output language:"))
        self._lang_group = QButtonGroup(self)
        self._en_radio = QRadioButton("English")
        self._de_radio = QRadioButton("German")
        self._en_radio.setChecked(True)
        self._lang_group.addButton(self._en_radio)
        self._lang_group.addButton(self._de_radio)
        self._en_radio.toggled.connect(self._sync_language)
        lang_row.addWidget(self._en_radio)
        lang_row.addWidget(self._de_radio)
        lang_row.addStretch(1)
        card.add_layout(lang_row)

        self._excel_check = QCheckBox("Excel summary")
        self._top_check = QCheckBox("Top Views")
        self._surfaces_check = QCheckBox("Surfaces")
        for box in (self._excel_check, self._top_check, self._surfaces_check):
            box.toggled.connect(lambda _checked=False: self._sync())
        card.add_widget(self._excel_check)
        card.add_widget(self._top_check)

        # Top-view level checkboxes (from Inputs → Levels).
        self._top_levels_box = QWidget()
        top_levels_layout = QVBoxLayout(self._top_levels_box)
        top_levels_layout.setContentsMargins(24, 0, 0, 0)
        top_levels_layout.setSpacing(6)
        self._top_levels_hint = QLabel("Levels to include (from Inputs):")
        self._top_levels_hint.setObjectName("Hint")
        top_levels_layout.addWidget(self._top_levels_hint)
        self._top_levels_grid_host = QWidget()
        self._top_levels_grid = QGridLayout(self._top_levels_grid_host)
        self._top_levels_grid.setContentsMargins(0, 0, 0, 0)
        self._top_levels_grid.setHorizontalSpacing(12)
        self._top_levels_grid.setVerticalSpacing(4)
        top_levels_layout.addWidget(self._top_levels_grid_host)
        self._top_levels_box.setVisible(False)
        card.add_widget(self._top_levels_box)

        card.add_widget(self._surfaces_check)

        # Surfaces sub-options.
        self._surfaces_box = QWidget()
        sub = QVBoxLayout(self._surfaces_box)
        sub.setContentsMargins(24, 0, 0, 0)
        sub.setSpacing(8)
        radio_row = QHBoxLayout()
        self._surface_scope = QButtonGroup(self)
        self._all_radio = QRadioButton("All")
        self._specific_radio = QRadioButton("Specific")
        self._all_radio.setChecked(True)
        self._surface_scope.addButton(self._all_radio)
        self._surface_scope.addButton(self._specific_radio)
        self._all_radio.toggled.connect(lambda _checked=False: self._sync())
        radio_row.addWidget(self._all_radio)
        radio_row.addWidget(self._specific_radio)
        radio_row.addStretch(1)
        sub.addLayout(radio_row)

        self._specific_edit = QLineEdit()
        self._specific_edit.setPlaceholderText("Surface numbers, e.g. 5819, 5578, 5609")
        self._specific_edit.textChanged.connect(lambda _text="": self._sync())
        self._specific_edit.setVisible(False)
        sub.addWidget(self._specific_edit)
        self._surfaces_box.setVisible(False)
        card.add_widget(self._surfaces_box)

        # Surface sets option (only when uploaded).
        self._sets_check = QCheckBox("Surface Sets")
        self._sets_check.toggled.connect(lambda _checked=False: self._sync())
        card.add_widget(self._sets_check)

        self._col.addWidget(card)

        self._plot_scale_box = Card(
            "Plot scale",
            "Preview force values, set lower/upper percentiles or type absolute "
            "limits (kN/m), and choose a colormap (Surfaces / Surface Sets).",
        )
        self._plot_scale_panel = _PlotScalePanel(self.state, self._on_changed)
        self._plot_scale_box.add_widget(self._plot_scale_panel)
        self._plot_scale_box.setVisible(False)
        self._col.addWidget(self._plot_scale_box)

        self._quick_summary_box = Card(
            "Quick summary",
            "Preview of the Excel summary table. Filter, sort, and double-click a row "
            "to open that surface plot.",
        )
        self._quick_summary = _QuickSummaryPanel(self.state)
        self._quick_summary_box.add_widget(self._quick_summary)
        self._col.addWidget(self._quick_summary_box)

        run_card = Card("Generate", "Choose an output folder and run.")
        folder_row = QHBoxLayout()
        self._folder_edit = QLineEdit()
        self._folder_edit.setPlaceholderText("Output folder…")
        browse = QPushButton("Browse")
        browse.setObjectName("Secondary")
        browse.clicked.connect(self._pick_folder)
        folder_row.addWidget(self._folder_edit, 1)
        folder_row.addWidget(browse)
        run_card.add_layout(folder_row)

        self._generate_btn = QPushButton("Generate")
        self._generate_btn.clicked.connect(self._generate)
        run_card.add_widget(self._generate_btn)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMinimumHeight(160)
        run_card.add_widget(self._log)
        self._col.addWidget(run_card)
        self._col.addStretch(1)

    def refresh(self) -> None:
        """Show/hide dynamic options and refresh the plot-scale preview."""
        self._sets_check.setVisible(self.state.surface_sets_csv is not None)
        if self.state.surface_sets_csv is None:
            self._sets_check.setChecked(False)
        self._rebuild_level_checks()
        # Keep plot-scale / sub-option visibility in sync (e.g. after tab switch).
        self._sync(redraw_histogram=False)
        self._plot_scale_panel.sync_from_state()
        if self._mesh_plotting_selected():
            self._plot_scale_panel.refresh()
        self._quick_summary.refresh()

    def _rebuild_level_checks(self) -> None:
        """Sync top-view level checkboxes with :attr:`AppState.levels`."""
        names = [lvl.name.strip() for lvl in self.state.levels if lvl.name.strip()]
        previous = {
            name: box.isChecked() for name, box in self._level_checks.items()
        }

        while self._top_levels_grid.count():
            item = self._top_levels_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._level_checks.clear()

        if not names:
            self._top_levels_hint.setText(
                "No levels defined yet — add them on the Inputs tab."
            )
            return

        self._top_levels_hint.setText("Levels to include (from Inputs):")
        columns = 4
        for index, name in enumerate(names):
            box = QCheckBox(name)
            # New levels default to checked; keep prior choice when still present.
            box.setChecked(previous.get(name, True))
            box.toggled.connect(lambda _checked=False: self._sync())
            self._level_checks[name] = box
            self._top_levels_grid.addWidget(box, index // columns, index % columns)

    def _mesh_plotting_selected(self) -> bool:
        """Return whether Surfaces or Surface Sets (mesh colour-scale plots) are selected.

        Top Views and Excel do not use the force histogram / mesh scale controls.
        """
        if self._surfaces_check.isChecked():
            return True
        if self.state.surface_sets_csv is None:
            return False
        return self._sets_check.isChecked()

    def _sync_language(self) -> None:
        """Store the selected Excel output language."""
        self.state.output_language = (
            "English" if self._en_radio.isChecked() else "German"
        )
        self._quick_summary.refresh()
        self._on_changed()

    def _sync(self, redraw_histogram: bool = True) -> None:
        """Reflect surface / top-view sub-option visibility and notify listeners.

        :param redraw_histogram: When ``True`` and mesh plots are selected, refresh
            the plot-scale histogram (skipped when the parent ``refresh`` will do it).
        """
        self._surfaces_box.setVisible(self._surfaces_check.isChecked())
        self._specific_edit.setVisible(
            self._surfaces_check.isChecked() and self._specific_radio.isChecked()
        )
        self._top_levels_box.setVisible(self._top_check.isChecked())
        if self._top_check.isChecked() and not self._level_checks:
            self._rebuild_level_checks()

        mesh_plotting = self._mesh_plotting_selected()
        self._plot_scale_box.setVisible(mesh_plotting)
        if redraw_histogram and mesh_plotting:
            self._plot_scale_panel.refresh()
        self._on_changed()

    def _pick_folder(self) -> None:
        """Open a directory chooser for the output folder."""
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if folder:
            self._folder_edit.setText(folder)

    def _parse_specific(self) -> List[int]:
        """Parse the specific-surface text field into integers.

        :returns: List of parsed Fläche numbers (invalid tokens are ignored).
        """
        out: List[int] = []
        for token in self._specific_edit.text().replace(";", ",").split(","):
            token = token.strip()
            if token.lstrip("-").isdigit():
                out.append(int(token))
        return out

    def _selected_top_view_levels(self) -> List[str]:
        """Return level names checked for top-view generation."""
        return [
            name for name, box in self._level_checks.items() if box.isChecked()
        ]

    def _selection(self) -> OutputSelection:
        """Build an :class:`OutputSelection` from the current controls.

        :returns: The populated selection.
        """
        return OutputSelection(
            excel=self._excel_check.isChecked(),
            top_views=self._top_check.isChecked(),
            top_view_levels=self._selected_top_view_levels(),
            surfaces=self._surfaces_check.isChecked(),
            surfaces_all=self._all_radio.isChecked(),
            specific_surfaces=self._parse_specific(),
            surface_sets=self._sets_check.isChecked() and self._sets_check.isVisible(),
        )

    def _generate(self) -> None:
        """Validate the selection and launch generation in a worker thread."""
        selection = self._selection()
        if not any(
            (selection.excel, selection.top_views, selection.surfaces, selection.surface_sets)
        ):
            self._append_log("Select at least one output.")
            return
        if selection.top_views and not selection.top_view_levels:
            self._append_log("Select at least one level for Top Views.")
            return
        folder = self._folder_edit.text().strip()
        if not folder:
            self._append_log("Choose an output folder first.")
            return
        if not self.state.mandatory_ready():
            self._append_log("Mandatory inputs are incomplete (see the Inputs tab).")
            return

        self._log.clear()
        self._generate_btn.setEnabled(False)
        self._generate_btn.setText("Generating…")

        self._thread = QThread()
        self._worker = _Worker(self.state, selection, Path(folder))
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._append_log)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.start()

    def _on_finished(self, written: List[str], messages: List[str]) -> None:
        """Handle successful completion.

        :param written: Produced file paths.
        :param messages: Status messages from the backend.
        """
        for msg in messages:
            self._append_log(msg)
        self._append_log(f"\nCompleted: {len(written)} file(s) written.")
        self._reset_button()

    def _on_failed(self, error: str) -> None:
        """Handle a generation failure.

        :param error: Error text to display.
        """
        self._append_log(f"Error: {error}")
        self._reset_button()

    def _reset_button(self) -> None:
        """Re-enable the Generate button after a run completes."""
        self._generate_btn.setEnabled(True)
        self._generate_btn.setText("Generate")

    def _append_log(self, text: str) -> None:
        """Append a line to the run log.

        :param text: Text to append.
        """
        self._log.appendPlainText(text)

    def session_extra(self) -> dict:
        """Return Outputs-tab fields to include in the session JSON.

        :returns: Dict of edit-box / checkbox values for persistence.
        """
        selection = self._selection()
        return {
            "output_folder": self._folder_edit.text().strip(),
            "outputs": {
                "excel": selection.excel,
                "top_views": selection.top_views,
                "top_view_levels": selection.top_view_levels,
                "surfaces": selection.surfaces,
                "surfaces_all": selection.surfaces_all,
                "specific_surfaces": selection.specific_surfaces,
                "surface_sets": selection.surface_sets,
                "specific_surfaces_text": self._specific_edit.text(),
            },
        }

    def load_from_state(self, session_data: Optional[dict] = None) -> None:
        """Refresh Outputs controls from :attr:`state` and optional session extras.

        :param session_data: Full session dict (for output folder / checkboxes).
        """
        if self.state.output_language == "German":
            self._de_radio.setChecked(True)
        else:
            self._en_radio.setChecked(True)

        extras = session_data or {}
        outputs = extras.get("outputs") if isinstance(extras.get("outputs"), dict) else {}
        folder = extras.get("output_folder")
        if folder:
            self._folder_edit.setText(str(folder))

        self._excel_check.setChecked(bool(outputs.get("excel", False)))
        self._top_check.setChecked(bool(outputs.get("top_views", False)))
        self._surfaces_check.setChecked(bool(outputs.get("surfaces", False)))
        if outputs.get("surfaces_all", True):
            self._all_radio.setChecked(True)
        else:
            self._specific_radio.setChecked(True)
        specific_text = outputs.get("specific_surfaces_text")
        if specific_text is None and outputs.get("specific_surfaces"):
            specific_text = ", ".join(str(n) for n in outputs["specific_surfaces"])
        self._specific_edit.setText(str(specific_text or ""))
        self._sets_check.setChecked(bool(outputs.get("surface_sets", False)))

        self.refresh()
        saved_levels = outputs.get("top_view_levels")
        if isinstance(saved_levels, list):
            for name, box in self._level_checks.items():
                box.setChecked(name in saved_levels)
        self._sync()
        self._plot_scale_panel.sync_from_state()
