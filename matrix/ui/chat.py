"""Plain text only. These widgets never interpret links, markup or tool output."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from matrix.ui.art import font, icon
from matrix.ui.theme import (
    ABYSS,
    AMBER,
    BRIGHT,
    CONTAINER,
    EDGE,
    GLOW,
    HIGH,
    LINE,
    LOWEST,
    MUTED,
    SOFT,
    TEXT,
)


class ConfirmationCard(QWidget):
    """Same trusted confirmation controls in both projections of a session."""

    def __init__(self, actions, parent=None):
        super().__init__(parent)
        self.request = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.plan = QPlainTextEdit()
        self.plan.setReadOnly(True)
        self.plan.setAccessibleName("Action and consequences requiring confirmation")
        self.plan.setUndoRedoEnabled(False)
        self.plan.setFont(font(15))
        self.plan.setStyleSheet(f"""
            QPlainTextEdit {{color:{TEXT};background:{LOWEST};border:1px solid {EDGE};
                             border-radius:8px;padding:5px;}}
        """)
        layout.addWidget(self.plan, 1)
        self.confirm = QPushButton("Confirm")
        self.cancel = QPushButton("Cancel")
        self.edit = QPushButton("Edit search")
        self.confirm.setAccessibleName("Confirm selected action")
        self.cancel.setAccessibleName("Cancel selected action")
        for button, color in ((self.confirm, AMBER), (self.cancel, SOFT)):
            button.setMinimumWidth(90)
            button.setMinimumHeight(28)
            button.setFont(font(14, True))
            button.setStyleSheet(f"""
                QPushButton {{background:{HIGH};color:{color};border:1px solid {EDGE};
                             border-radius:6px;padding:3px 10px;}}
                QPushButton:hover, QPushButton:focus {{
                    border-color:{color};background:{CONTAINER};}}
                QPushButton:disabled {{color:{MUTED};border-color:{LINE};}}
            """)
        buttons = QHBoxLayout()
        buttons.addWidget(self.edit)
        buttons.addStretch()
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.confirm)
        layout.addLayout(buttons)
        self.confirm.clicked.connect(lambda: self.decide(actions, True))
        self.cancel.clicked.connect(lambda: self.decide(actions, False))
        self.edit.clicked.connect(lambda: self.decide(actions, None))
        self.hide()

    def display(self, request):
        if self.request == request:
            return
        self.request = request
        self.setVisible(request is not None)
        if request:
            self.plan.setPlainText(
                request.summary + "\n" + request.consequence + "\nExpires after 45 seconds."
            )
            self.confirm.setEnabled(True)
            self.cancel.setEnabled(True)
            self.edit.setVisible(bool(request.search_query))
            self.edit.setEnabled(True)
            self.cancel.setFocus()

    def decide(self, actions, accepted):
        if self.request:
            self.confirm.setEnabled(False)
            self.cancel.setEnabled(False)
            self.edit.setEnabled(False)
            if accepted is None:
                actions.edit_confirmation.emit(self.request.id)
            else:
                actions.confirmation.emit(self.request.id, accepted)


class Composer(QWidget):
    requested = pyqtSignal()

    def __init__(self, parent=None, *, actions=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.input = QLineEdit()
        self.input.setMaxLength(8192)
        self.input.setPlaceholderText("Ask MATRIX…")
        self.input.setAccessibleName("Message")
        self.input.setFont(font(15))
        self.input.setStyleSheet(f"""
          QLineEdit {{background:{ABYSS};color:{TEXT};border:1px solid {EDGE};
                     border-radius:9px;padding:8px 11px;selection-background-color:{CONTAINER};}}
          QLineEdit:focus {{border-color:{SOFT};}}
        """)
        self.send = QPushButton("Send")
        self.send.setFont(font(15, True))
        self.send.setStyleSheet(f"""
          QPushButton {{background:{GLOW};color:{ABYSS};border:1px solid {BRIGHT};
                       border-radius:9px;padding:8px 16px;}}
          QPushButton:hover, QPushButton:focus {{background:{SOFT};border-color:{SOFT};}}
          QPushButton:disabled {{background:{HIGH};color:{MUTED};border-color:{LINE};}}
        """)
        layout.addWidget(self.input)
        layout.addWidget(self.send)
        self.mic = QPushButton(icon("mic"), "")
        self.mic.setAccessibleName("Talk to MATRIX")
        self.mic.setFixedWidth(36)
        self.mic.setToolTip("Microphone settings")
        self.mic.setAutoRepeat(False)
        self._mic_state = None
        self.mic.setVisible(actions is not None)
        if actions:
            self.mic.pressed.connect(actions.talk_pressed.emit)
            self.mic.released.connect(actions.talk_released.emit)
        layout.addWidget(self.mic)
        self.input.returnPressed.connect(self.requested.emit)
        self.send.clicked.connect(self.requested.emit)

    def microphone_state(self, turn):
        hint = (
            (
                "Hold to talk"
                if turn.mic_ptt
                else "Finish speaking"
                if turn.mic_active and turn.state.value == "Listening"
                else "Talk"
            )
            if turn.mic_enabled
            else "Microphone settings"
        )
        state = hint, turn.mic_active
        if state == self._mic_state:
            return
        self._mic_state = state
        self.mic.setAccessibleName(hint)
        self.mic.setToolTip(hint)
        self.mic.setIcon(icon("mic", GLOW if turn.mic_active else MUTED))


class Transcript(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setUndoRedoEnabled(False)
        self.setAccessibleName("Session transcript")
        self.setFont(font(16))
        self.setPlaceholderText("Session transcript")
        self.setStyleSheet(f"""
          QPlainTextEdit {{color:{TEXT};background:{LOWEST};border:1px solid {LINE};
                          border-radius:12px;padding:12px;selection-background-color:{CONTAINER};}}
          QPlainTextEdit:focus {{border-color:{GLOW};}}
        """)
        self._shown = ""

    def display(self, text):
        if text == self._shown:
            return
        bar = self.verticalScrollBar()
        bottom = bar.value() >= bar.maximum() - 2
        if text.startswith(self._shown):
            cursor = QTextCursor(self.document())
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertText(text[len(self._shown) :])
        else:
            self.setPlainText(text)
        if bottom:
            bar.setValue(bar.maximum())
        self._shown = text


def tail(text, metrics, width):
    return metrics.elidedText(" ".join(text[-300:].split()), Qt.TextElideMode.ElideLeft, width)
