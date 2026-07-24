"""Startup dialog: create a new session or open an existing one."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from gui.session import SessionInfo, list_sessions, sessions_dir
from gui.style import Card


class SessionDialog(QDialog):
    """Choose a new session or open an existing JSON session file.

    :returns: Via :meth:`result_path` — ``None`` for a new session, else a path.
    """

    def __init__(self, parent=None) -> None:
        """Build the dialog listing sessions under ``~/LTD_Tool``."""
        super().__init__(parent)
        self.setWindowTitle("Wall Data Hub — Session")
        self.setMinimumSize(720, 460)
        self._result_path: Optional[Path] = None
        self._folder = sessions_dir()
        self._build_ui()
        self._reload_table()

    def result_path(self) -> Optional[Path]:
        """Return the chosen session path, or ``None`` for a new session.

        :returns: Existing session path, or ``None`` when creating new.
        """
        return self._result_path

    def _build_ui(self) -> None:
        """Assemble the dialog layout."""
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(14)

        title = QLabel("Start a session")
        title.setObjectName("CardTitle")
        root.addWidget(title)
        hint = QLabel(
            "Create a new session or open an existing one from your LTD_Tool folder."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        card = Card("Sessions", f"Folder: {self._folder}")
        folder_row = QHBoxLayout()
        self._folder_label = QLabel(str(self._folder))
        self._folder_label.setObjectName("Hint")
        self._folder_label.setWordWrap(True)
        browse_btn = QPushButton("Browse folder…")
        browse_btn.setObjectName("Secondary")
        browse_btn.clicked.connect(self._browse_folder)
        folder_row.addWidget(self._folder_label, 1)
        folder_row.addWidget(browse_btn)
        card.add_layout(folder_row)

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(
            ["File name", "Created", "Last modified"]
        )
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeToContents
        )
        self._table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeToContents
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._table.doubleClicked.connect(self._open_selected)
        card.add_widget(self._table)

        open_row = QHBoxLayout()
        open_btn = QPushButton("Open selected")
        open_btn.clicked.connect(self._open_selected)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("Secondary")
        refresh_btn.clicked.connect(self._reload_table)
        open_row.addWidget(open_btn)
        open_row.addWidget(refresh_btn)
        open_row.addStretch(1)
        card.add_layout(open_row)
        root.addWidget(card, 1)

        buttons = QDialogButtonBox()
        new_btn = buttons.addButton("Create new session", QDialogButtonBox.AcceptRole)
        cancel_btn = buttons.addButton(QDialogButtonBox.Cancel)
        new_btn.clicked.connect(self._create_new)
        cancel_btn.clicked.connect(self.reject)
        root.addWidget(buttons)

    def _browse_folder(self) -> None:
        """Let the user pick a different sessions folder."""
        chosen = QFileDialog.getExistingDirectory(
            self, "Select sessions folder", str(self._folder)
        )
        if chosen:
            self._folder = Path(chosen)
            self._folder_label.setText(str(self._folder))
            self._reload_table()

    def _reload_table(self) -> None:
        """Refresh the session list from the current folder."""
        rows = list_sessions(self._folder)
        self._table.setRowCount(0)
        for info in rows:
            self._add_row(info)
        if self._table.rowCount() == 0:
            self._table.insertRow(0)
            empty = QTableWidgetItem("No session files found in this folder.")
            empty.setFlags(empty.flags() & ~Qt.ItemIsSelectable)
            self._table.setItem(0, 0, empty)
            self._table.setSpan(0, 0, 1, 3)

    def _add_row(self, info: SessionInfo) -> None:
        """Append one session row.

        :param info: Session metadata.
        """
        row = self._table.rowCount()
        self._table.insertRow(row)
        name_item = QTableWidgetItem(info.name)
        name_item.setData(Qt.UserRole, str(info.path))
        self._table.setItem(row, 0, name_item)
        self._table.setItem(row, 1, QTableWidgetItem(info.created))
        self._table.setItem(row, 2, QTableWidgetItem(info.modified))

    def _selected_path(self) -> Optional[Path]:
        """Return the path stored on the selected row, if any."""
        selected = self._table.selectionModel().selectedRows()
        if not selected:
            return None
        item = self._table.item(selected[0].row(), 0)
        if item is None:
            return None
        raw = item.data(Qt.UserRole)
        return Path(raw) if raw else None

    def _open_selected(self) -> None:
        """Accept the dialog with the selected session path."""
        path = self._selected_path()
        if path is None:
            QMessageBox.information(
                self, "Open session", "Select a session file first."
            )
            return
        self._result_path = path
        self.accept()

    def _create_new(self) -> None:
        """Accept the dialog for a blank new session."""
        self._result_path = None
        self.accept()
