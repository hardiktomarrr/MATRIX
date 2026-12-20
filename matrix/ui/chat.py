"""Plain text only. These widgets never interpret links, markup or tool output."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QPlainTextEdit, QPushButton, QWidget

from matrix.ui.art import font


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
        self.input.setStyleSheet("""
          QLineEdit {background:#020f1f;color:#e3f8ff;border:1px solid #19849e;
                     border-radius:8px;padding:7px 9px;selection-background-color:#17546b;}
          QLineEdit:focus {border-color:#54f4ff;}
        """)
        self.send = QPushButton("Send")
        self.send.setFont(font(15, True))
        self.send.setStyleSheet("""
          QPushButton {background:#6ceefa;color:#04162a;border:1px solid #8cffff;
                       border-radius:7px;padding:7px 14px;}
          QPushButton:disabled {background:#133b50;color:#b2d5dd;border-color:#285771;}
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
        self.setStyleSheet("""
          QPlainTextEdit {color:#e6f7ff;background:#051628;border:1px solid #23758e;
                          border-radius:10px;padding:9px;selection-background-color:#17647e;}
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
