"""Shared stylesheet and small reusable widgets for the desktop UI."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

#: Brand green used for selected tabs — RGB(196, 214, 0).
TAB_COLOR = "#C4D600"
#: Brand blue used for primary buttons — RGB(0, 109, 168).
BUTTON_COLOR = "#006DA8"
BUTTON_HOVER = "#005A8C"

#: Application-wide Qt stylesheet (modern, light theme).
STYLESHEET = f"""
QWidget {{
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
    color: #1f2933;
}}
QMainWindow, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: #f4f6f8;
}}
QTabWidget::pane {{
    border: none;
    background: #f4f6f8;
}}
QTabBar::tab {{
    background: #e8eeb8;
    color: #3e4c17;
    padding: 10px 26px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    background: {TAB_COLOR};
    color: #1f2933;
}}
QTabBar::tab:disabled {{
    color: #9aa5b1;
    background: #e4e7eb;
}}
#Card {{
    background: white;
    border: 1px solid #e1e5ea;
    border-radius: 12px;
}}
#CardTitle {{
    font-size: 16px;
    font-weight: 700;
    color: #1f2933;
}}
#CardSubtitle {{
    color: #7b8794;
    font-size: 12px;
}}
#Required {{
    color: #d64545;
    font-size: 16px;
    font-weight: 700;
}}
QPushButton {{
    background: {BUTTON_COLOR};
    color: white;
    border: none;
    border-radius: 8px;
    padding: 9px 18px;
    font-weight: 600;
}}
QPushButton:hover {{ background: {BUTTON_HOVER}; }}
QPushButton:disabled {{ background: #b8c2cc; color: #eef1f4; }}
QPushButton#Secondary {{
    background: #e4e7eb;
    color: #323f4b;
}}
QPushButton#Secondary:hover {{ background: #d3d9df; }}
QPushButton#Danger {{ background: #d64545; }}
QPushButton#Danger:hover {{ background: #ba2f2f; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: white;
    border: 1px solid #cbd2d9;
    border-radius: 6px;
    padding: 6px 8px;
    selection-background-color: {BUTTON_COLOR};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid {BUTTON_COLOR};
}}
QTableWidget {{
    background: white;
    border: 1px solid #e1e5ea;
    border-radius: 8px;
    gridline-color: #eef1f4;
}}
QHeaderView::section {{
    background: #eef1f4;
    color: #52606d;
    padding: 6px;
    border: none;
    font-weight: 600;
}}
QCheckBox, QRadioButton {{ spacing: 8px; }}
QLabel#StatusOk {{ color: #2f855a; font-weight: 600; }}
QLabel#StatusBad {{ color: #d64545; font-weight: 600; }}
QLabel#Hint {{ color: #7b8794; font-size: 12px; }}
"""


def fit_table_height(table: QTableWidget) -> None:
    """Resize a table so it grows/shrinks with its rows (no inner vertical scroll).

    :param table: Table whose height should match its contents.
    """
    table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    table.setSizeAdjustPolicy(QAbstractScrollArea.AdjustToContents)
    header_h = table.horizontalHeader().height()
    if header_h <= 0:
        header_h = table.horizontalHeader().sizeHint().height()
    rows_h = sum(table.rowHeight(row) for row in range(table.rowCount()))
    if table.rowCount() == 0:
        rows_h = table.verticalHeader().defaultSectionSize()
    frame = table.frameWidth() * 2
    table.setFixedHeight(header_h + rows_h + frame + 4)


class Card(QFrame):
    """A titled white panel used to group related controls.

    :param title: Card heading text.
    :param subtitle: Optional smaller description under the title.
    :param required: When ``True``, a red asterisk is appended to the title.
    :param editable_title: When ``True``, the title is a line edit instead of a label.
    """

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        required: bool = False,
        parent: Optional[QWidget] = None,
        *,
        editable_title: bool = False,
    ) -> None:
        """Initialise the card and its header/body layout."""
        super().__init__(parent)
        self.setObjectName("Card")
        self._title_edit: Optional[QLineEdit] = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(6)
        if editable_title:
            self._title_edit = QLineEdit(title)
            self._title_edit.setObjectName("CardTitle")
            self._title_edit.setStyleSheet(
                "QLineEdit#CardTitle {"
                "  font-size: 16px;"
                "  font-weight: 700;"
                "  color: #1f2933;"
                "  border: 1px solid transparent;"
                "  border-radius: 6px;"
                "  padding: 2px 6px;"
                "  background: transparent;"
                "}"
                "QLineEdit#CardTitle:hover, QLineEdit#CardTitle:focus {"
                "  border: 1px solid #cbd2d9;"
                "  background: white;"
                "}"
            )
            header.addWidget(self._title_edit, 1)
        else:
            title_label = QLabel(title)
            title_label.setObjectName("CardTitle")
            header.addWidget(title_label)
        if required:
            star = QLabel("*")
            star.setObjectName("Required")
            header.addWidget(star)
        if not editable_title:
            header.addStretch(1)
        outer.addLayout(header)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("CardSubtitle")
            sub.setWordWrap(True)
            outer.addWidget(sub)

        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body)

    @property
    def title_edit(self) -> Optional[QLineEdit]:
        """Return the editable title widget when :attr:`editable_title` was set."""
        return self._title_edit

    def add_widget(self, widget: QWidget) -> None:
        """Add a widget to the card body.

        :param widget: Widget to append to the card's body layout.
        """
        self.body.addWidget(widget)

    def add_layout(self, layout) -> None:
        """Add a nested layout to the card body.

        :param layout: Qt layout to append to the card's body layout.
        """
        self.body.addLayout(layout)


def make_status_label(text: str = "", ok: bool = True) -> QLabel:
    """Create a coloured status label.

    :param text: Initial label text.
    :param ok: ``True`` for the success (green) style, else the error (red) style.
    :returns: A configured :class:`QLabel`.
    """
    label = QLabel(text)
    label.setObjectName("StatusOk" if ok else "StatusBad")
    label.setAlignment(Qt.AlignVCenter)
    return label
