"""Entry point for Wall Data Hub.

Run from the project root with either::

    python -m gui.app
    python gui/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow ``python gui/app.py`` (project root must be on ``sys.path``).
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from gui.main_window import open_main_window
from gui.session import sessions_dir
from gui.session_dialog import SessionDialog
from gui.style import STYLESHEET


def main() -> int:
    """Launch the Qt application with a session picker first.

    :returns: The Qt event-loop exit code.
    """
    app = QApplication(sys.argv)
    app.setApplicationName("Wall Data Hub")
    app.setStyleSheet(STYLESHEET)

    sessions_dir()  # ensure ~/LTD_Tool exists
    dialog = SessionDialog()
    if dialog.exec() != QDialog.Accepted:
        return 0

    session_path = dialog.result_path()
    try:
        window = open_main_window(session_path)
    except ValueError as exc:
        QMessageBox.critical(None, "Open session", str(exc))
        return 1

    window.show()
    window.show_missing_file_warnings()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
