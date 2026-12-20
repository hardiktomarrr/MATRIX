"""Exercise the real entry point in isolation. No shortcut grabs or profile edits."""

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from matrix.app import main
from matrix.core.session import State
from matrix.ui.modes import ModeManager

if __name__ == "__main__":
    original_start = ModeManager.start
    original_state = ModeManager.diagnostic_state
    checks = 0

    def start(manager, *args):
        original_start(manager, *args)
        assert manager.orb.isVisible()
        manager.inspect()
        QTimer.singleShot(8000, lambda: QApplication.instance().exit(2))
        if checks:
            manager.health.refresh_button.click()

    def update(manager, event):
        global checks
        original_state(manager, event)
        if event.state != State.IDLE:
            return
        checks += 1
        if manager.full is not None:
            if checks == 1:
                QTimer.singleShot(100, manager.health.refresh_button.click)
            else:
                manager.health.quit_button.click()
                manager.actions.quit.emit()

    ModeManager.start = start
    ModeManager.diagnostic_state = update
    raise SystemExit(main())
