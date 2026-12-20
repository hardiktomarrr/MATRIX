"""Source checkout only. Never imported by MATRIX or included in its distribution."""

from math import sin
from time import monotonic

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QApplication, QCheckBox, QComboBox, QLabel, QVBoxLayout, QWidget

from matrix.core.session import State
from matrix.ui.core import MOTION, Core
from matrix.ui.theme import panel_style


def preview():
    app = QApplication([])
    window = QWidget()
    window.setWindowTitle("MATRIX · Animation preview")
    window.setStyleSheet(panel_style() + " QWidget#preview {background:#031325;}")
    window.setObjectName("preview")
    layout = QVBoxLayout(window)
    layout.addWidget(
        QLabel("SIMULATED   /   No microphone or provider", alignment=Qt.AlignmentFlag.AlignCenter)
    )
    core = Core()
    core.setFixedSize(390, 390)
    layout.addWidget(core)
    states = QComboBox()
    states.addItems([s.value for s in MOTION])
    layout.addWidget(states)
    reduced = QCheckBox("Reduce motion")
    layout.addWidget(reduced)
    timer = QTimer(window)

    def update():
        state = State(states.currentText())
        level = 0.0
        if state in (State.SPEAKING, State.LISTENING):
            level = (1 + sin(monotonic() * 7)) * 0.45
        core.display(state, reduced.isChecked(), level)

    timer.timeout.connect(update)
    timer.start(50)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(preview())
