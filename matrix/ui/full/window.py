"""Focused desktop view of the same conversation used by the floating orb."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QShortcut
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from matrix.core.session import State
from matrix.ui.chat import Composer, ConfirmationCard, Transcript
from matrix.ui.core import Core
from matrix.ui.motion import MOTION
from matrix.ui.theme import ABYSS, MUTED, TEXT, panel_style


class FullWindow(QWidget):
    def __init__(self, session, actions, *, motion):
        super().__init__()
        self.session, self.actions = session, actions
        self.setObjectName("assistant")
        self.setWindowTitle("MATRIX")
        self.setMinimumSize(420, 390)
        available = self.screen().availableGeometry()
        self.resize(min(860, available.width()), min(750, available.height()))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 20)
        layout.setSpacing(12)
        header = QHBoxLayout()
        title = QLabel("M.A.T.R.I.X.")
        title.setObjectName("brand")
        header.addWidget(title)
        header.addStretch()
        self.mode_button = QPushButton("Orb mode")
        self.mode_button.clicked.connect(actions.switch.emit)
        header.addWidget(self.mode_button)
        settings = QPushButton("Settings")
        settings.clicked.connect(lambda: actions.settings.emit("Interface"))
        header.addWidget(settings)
        layout.addLayout(header)

        self.core = Core(self, motion=motion)
        self.core.setFixedSize(148, 148)
        layout.addWidget(self.core, alignment=Qt.AlignmentFlag.AlignHCenter)

        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status)

        self.conversation = QStackedWidget()
        self.console = Transcript()
        self.console.setPlaceholderText("Type a message or use the microphone.")
        self.conversation.addWidget(self.console)
        self.confirmation = ConfirmationCard(actions)
        self.conversation.addWidget(self.confirmation)
        layout.addWidget(self.conversation, 1)

        controls = QHBoxLayout()
        self.composer = Composer(actions=actions)
        controls.addWidget(self.composer, 1)
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(actions.stop.emit)
        controls.addWidget(self.stop)
        layout.addLayout(controls)

        footer = QHBoxLayout()
        self.indicators = QLabel()
        self.indicators.setObjectName("indicators")
        footer.addWidget(self.indicators)
        self.provider = QLabel()
        self.provider.setObjectName("indicators")
        self.provider.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.provider.setAlignment(Qt.AlignmentFlag.AlignRight)
        footer.addWidget(self.provider, 1)
        layout.addLayout(footer)
        QShortcut("Escape", self, activated=actions.stop.emit)
        QShortcut("Ctrl+,", self, activated=lambda: actions.settings.emit("Interface"))

    def apply(self, prefs):
        self.prefs = prefs
        scale = prefs.scale / 100
        diameter = round(148 * scale)
        self.core.setFixedSize(diameter, diameter)
        ink = TEXT if prefs.high_contrast else MUTED
        self.setStyleSheet(
            panel_style(prefs.high_contrast)
            + f" QWidget#assistant {{background:{ABYSS};}}"
            + f" QLabel#indicators {{color:{ink};}}"
            + f" QPlainTextEdit {{font-size:{round(16 * scale)}px;}}"
            + f" QLineEdit {{font-size:{round(15 * scale)}px;}}"
        )
        self.refresh()

    def refresh(self):
        turn = self.session.interaction
        pending = turn.confirmation is not None
        # Select the page before displaying the card so its trusted cancel control takes focus.
        if pending and self.conversation.currentWidget() is not self.confirmation:
            self.conversation.setCurrentWidget(self.confirmation)
        self.confirmation.display(turn.confirmation)
        if not pending and self.conversation.currentWidget() is not self.console:
            self.conversation.setCurrentWidget(self.console)
            if self.isVisible():
                self.composer.input.setFocus()
        self.core.display(turn.state, self.prefs.reduced_motion, turn.audio_level)
        self.console.display(turn.transcript)
        self.composer.send.setEnabled(not turn.busy)
        self.composer.microphone_state(turn)
        active = turn.busy or turn.state in (State.LISTENING, State.THINKING, State.SPEAKING)
        self.stop.setEnabled(active)
        self.provider.setText(turn.provider_status)
        self.indicators.setText(
            f"Mic {turn.mic_status}" + (" · Cloud request active" if turn.cloud else "")
        )
        status = (turn.task or turn.notice) if active else (turn.notice or turn.task)
        self.status.setText(status)
        self.status.setVisible(bool(status))
        tint = f"color:{MOTION.get(turn.state, MOTION[State.IDLE]).accent};"
        if self.status.styleSheet() != tint:
            self.status.setStyleSheet(tint)

    def closeEvent(self, event):
        self.actions.quit.emit()
        super().closeEvent(event)
