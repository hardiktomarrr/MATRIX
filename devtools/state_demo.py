"""Source checkout only. Never imported by MATRIX or included in its distribution."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from matrix.core.session import State
from matrix.ui.core import MOTION, Core
from matrix.ui.theme import ABYSS, install_theme, panel_style


def preview():
    app = QApplication([])
    install_theme(app)
    window = QWidget()
    window.setWindowTitle("MATRIX · Animation preview")
    window.setStyleSheet(panel_style() + f" QWidget#preview {{background:{ABYSS};}}")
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
    layout.addWidget(QLabel("Manual level · Listening and speaking only"))
    level = QSlider(Qt.Orientation.Horizontal)
    level.setRange(0, 100)
    layout.addWidget(level)

    def update():
        state = State(states.currentText())
        level.setEnabled(state in (State.SPEAKING, State.LISTENING) and not reduced.isChecked())
        core.display(state, reduced.isChecked(), level.value() / 100)

    states.currentIndexChanged.connect(update)
    reduced.toggled.connect(update)
    level.valueChanged.connect(update)
    update()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(preview())
