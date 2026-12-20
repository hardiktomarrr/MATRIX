"""Exercise the actual entry point with an automatic refresh and quit."""

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from matrix.app import main
from matrix.core.session import State
from matrix.ui.diagnostics import HealthOverlay


class Lifecycle:
    def __init__(self):
        self.checks = 0

    def on_idle(self, window):
        self.checks += 1
        button = window.refresh_button if self.checks == 1 else window.quit_button
        QTimer.singleShot(100, button.click)


if __name__ == "__main__":
    lifecycle = Lifecycle()
    original_show = HealthOverlay.show
    original_state = HealthOverlay.show_state

    def show(window):
        original_show(window)
        QTimer.singleShot(8000, lambda: QApplication.instance().exit(2))

    def update(window, event):
        original_state(window, event)
        if event.state == State.IDLE:
            lifecycle.on_idle(window)

    HealthOverlay.show = show
    HealthOverlay.show_state = update
    raise SystemExit(main())
