"""Verify restoration through the normal startup path using an isolated profile."""

import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from matrix.app import main
from matrix.ui.modes import ModeManager

if __name__ == "__main__":
    original = ModeManager.start
    expected = sys.argv.pop()

    def start(manager, *args):
        original(manager, *args)
        if manager.orb.isVisible() != (expected == "orb") or manager.full.isVisible() != (
            expected == "full"
        ):
            QApplication.instance().exit(3)
            return
        manager.actions.switch.emit()
        QTimer.singleShot(20, manager.actions.quit.emit)

    ModeManager.start = start
    raise SystemExit(main())
