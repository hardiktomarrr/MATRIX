"""Local health inspector accessible from Settings."""

from PyQt6.QtCore import QPoint, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPen, QPolygon, QRadialGradient
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from matrix.core.events import HealthChanged, SessionStateChanged
from matrix.core.session import Session, State
from matrix.ui.theme import BRIGHT, CONTAINER, GLOW, LOW, SOFT, STYLES


class Mark(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(64, 64)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        halo = QRadialGradient(32, 32, 32)
        halo.setColorAt(0, QColor(CONTAINER))
        halo.setColorAt(1, QColor(LOW))
        painter.fillRect(self.rect(), halo)
        painter.setPen(QPen(QColor(BRIGHT), 1))
        painter.drawEllipse(8, 8, 48, 48)
        painter.setPen(QPen(QColor(GLOW), 2))
        for angle in range(0, 360, 90):
            painter.drawArc(3, 3, 58, 58, 16 * (angle + 9), 16 * 72)
        painter.setPen(QPen(QColor(SOFT), 4, cap=Qt.PenCapStyle.RoundCap))
        painter.drawPolyline(
            QPolygon([QPoint(x, y) for x, y in [(20, 42), (20, 22), (32, 36), (44, 22), (44, 42)]])
        )


def label(text: str, name: str) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(name)
    return widget


class HealthOverlay(QWidget):
    refresh_requested = pyqtSignal()

    def __init__(self, session: Session):
        self.session = session
        self.snapshot = None
        caps = session.capabilities
        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        if caps.request_overlay:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags)
        self.setWindowTitle("MATRIX · System health")
        if caps.request_overlay:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        else:
            self.setObjectName("fallback")
        self.setStyleSheet(STYLES)
        wrapper = QVBoxLayout(self)
        wrapper.setContentsMargins(0, 0, 0, 0)
        panel = QFrame()
        panel.setObjectName("panel")
        wrapper.addWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(13)

        header = QHBoxLayout()
        header.addWidget(Mark())
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("MATRIX", "brand"))
        titles.addWidget(label("System health", "subtitle"))
        header.addLayout(titles)
        header.addStretch()
        self.status = label(State.CHECKING.value, "state")
        header.addWidget(self.status, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)
        self.notice = label(caps.notice, "notice")
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)

        area = QScrollArea()
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        content = QWidget()
        self.grid = QGridLayout(content)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setColumnStretch(1, 1)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(10)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.grid.addWidget(label("Checking local services…", "key"), 0, 0, 1, 2)
        area.setWidget(content)
        layout.addWidget(area, 1)

        buttons = QHBoxLayout()
        self.quit_button = QPushButton("&Close")
        self.quit_button.clicked.connect(self.close)
        buttons.addWidget(self.quit_button)
        buttons.addStretch()
        self.refresh_button = QPushButton("&Run checks")
        self.refresh_button.setObjectName("refresh")
        self.refresh_button.setEnabled(False)
        self.refresh_button.clicked.connect(self.refresh_requested)
        buttons.addWidget(self.refresh_button)
        layout.addLayout(buttons)
        bounds = self.screen().availableGeometry()
        self.resize(
            min(bounds.width(), max(450, self.fontMetrics().height() * 27)),
            min(bounds.height(), max(595, self.fontMetrics().height() * 34)),
        )
        if caps.request_overlay:
            self.move(bounds.center() - self.rect().center())

    @pyqtSlot(SessionStateChanged)
    def show_state(self, event: SessionStateChanged) -> None:
        self.status.setText(event.state.value)
        self.refresh_button.setEnabled(event.state in (State.IDLE, State.ERROR))

    @pyqtSlot(HealthChanged)
    def show_health(self, event: HealthChanged) -> None:
        self.snapshot = event
        while self.grid.count():
            old = self.grid.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        sections = {
            "Preferences": "LOCAL SERVICES",
            "Microphone": "DEVICES & PRIVACY",
            "Screen capture": "DESKTOP ACCESS",
        }
        row = 0
        for name, detail in event.rows:
            if name in sections:
                if row:
                    rule = QFrame()
                    rule.setObjectName("rule")
                    rule.setFixedHeight(1)
                    self.grid.addWidget(rule, row, 0, 1, 2)
                    row += 1
                self.grid.addWidget(label(sections[name], "heading"), row, 0, 1, 2)
                row += 1
            self.grid.addWidget(label(name, "key"), row, 0)
            if name == "Microphone":
                detail = "Microphone " + self.session.interaction.mic_status
            if name == "AI provider":
                state = self.session.interaction
                detail = state.provider_status + (
                    " · Cloud active" if state.cloud else " · Cloud idle"
                )
            value = label(detail, "value")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setWordWrap(True)
            self.grid.addWidget(value, row, 1)
            row += 1

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()
        else:
            super().mousePressEvent(event)
