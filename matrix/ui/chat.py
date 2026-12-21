"""Plain text only. These widgets never interpret links, markup or tool output."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QPlainTextEdit, QPushButton, QWidget

from matrix.ui.art import font
from matrix.ui.theme import (
    ABYSS,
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


class Composer(QWidget):
    requested = pyqtSignal()

    def __init__(self, parent=None):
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
        self.input.returnPressed.connect(self.requested.emit)
        self.send.clicked.connect(self.requested.emit)


class Transcript(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setUndoRedoEnabled(False)
        self.setAccessibleName("Session transcript")
        self.setFont(font(16))
        self.setPlaceholderText("Session transcript · Only the new message is sent.")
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
