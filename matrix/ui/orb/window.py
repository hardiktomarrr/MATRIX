from hashlib import sha256

from PyQt6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPainter, QPen, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from matrix.core.session import State
from matrix.ui.art import ICE, font, frame, glow, icon
from matrix.ui.core import MOTION, Core
from matrix.ui.theme import panel_style


def monitor_id(screen):
    # Keep raw display identifiers out of the profile.
    name = "|".join((screen.name(), screen.manufacturer(), screen.model(), screen.serialNumber()))
    return sha256(name.encode()).hexdigest()[:16]


def constrain(bounds: QRect, size: QSize, point: QPoint, snap=0):
    x, y = point.x(), point.y()
    left, top = bounds.left(), bounds.top()
    right = max(left, bounds.right() + 1 - size.width())
    bottom = max(top, bounds.bottom() + 1 - size.height())
    x = left if x <= left + snap else right if x >= right - snap else x
    y = top if y <= top + snap else bottom if y >= bottom - snap else y
    return QPoint(x, y)


class Orb(QWidget):
    positioned = pyqtSignal(str, int, int)

    def __init__(self, session, actions):
        self.overlay = session.capabilities.request_overlay
        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        if self.overlay:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags)
        self.setWindowTitle("MATRIX · Orb")
        self.setAccessibleName("MATRIX. Press Space for controls or Menu for options.")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, self.overlay)
        self.actions, self.session = actions, session
        self.expanded = False
        self.press = None
        self.dragging = False
        self.scale_factor = 1
        self.core = Core(self, small=True)
        self.toolbar = QWidget(self)
        row = QHBoxLayout(self.toolbar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(5)
        for name, tip, func in [
            ("expand", "Switch to Full Interface", actions.switch.emit),
            ("lock", "Privacy", lambda: actions.settings.emit("Privacy")),
            ("settings", "Settings", lambda: actions.settings.emit("Interface")),
            ("stop", "Stop", actions.stop.emit),
        ]:
            button = QPushButton(icon(name), "")
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setFixedSize(33, 30)
            button.clicked.connect(func)
            row.addWidget(button)
        self.toolbar.hide()
        self.card = QFrame(self)
        self.card.setObjectName("card")
        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(15, 12, 15, 12)
        self.details = QLabel()
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        buttons = QHBoxLayout()
        for title, func in [
            ("Full Interface", actions.switch.emit),
            ("Stop", actions.stop.emit),
            ("Collapse", self.toggle),
        ]:
            button = QPushButton(title)
            button.clicked.connect(func)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.card.hide()
        self.notice = QLabel(
            session.capabilities.notice
            + " Screen capture, global input and window control unavailable.",
            self,
        )
        self.notice.setWordWrap(True)
        self.notice.setVisible(not self.overlay)
        self.notice.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.menu = QMenu(self)
        self.menu.addAction("Switch to Full Interface", actions.switch.emit)
        mute = self.menu.addAction("Mute microphone · Already off")
        mute.setEnabled(False)
        self.menu.addAction("Privacy", lambda: actions.settings.emit("Privacy"))
        self.menu.addAction("Settings", lambda: actions.settings.emit("Interface"))
        self.menu.addSeparator()
        self.menu.addAction("Quit", actions.quit.emit)
        self.hold = QTimer(self)
        self.hold.setSingleShot(True)
        self.hold.timeout.connect(self.open_menu)
        for key, func in [
            ("Space", self.toggle),
            ("Menu", self.open_menu),
            ("Shift+F10", self.open_menu),
            ("Escape", actions.stop.emit),
            ("Ctrl+,", lambda: actions.settings.emit("Interface")),
        ]:
            QShortcut(key, self, activated=func)

    def apply(self, prefs):
        self.prefs = prefs
        self.setStyleSheet(panel_style(prefs.high_contrast))
        self.scale_factor = prefs.scale / 100
        self._layout()
        self.refresh()

    def _layout(self):
        factor = self.scale_factor
        width = max(340, round(390 * factor))
        height = round(205 * factor)
        notice = 88 if not self.overlay else 0
        self.setFixedSize(width, height + notice + (158 if self.expanded else 0))
        self.core.setGeometry(0, 0, height, height)
        self.toolbar.move(width - 157, round(146 * factor))
        self.notice.setGeometry(14, height, width - 28, notice)
        self.card.setGeometry(4, height + notice, width - 8, 154)

    def restore(self):
        if not self.overlay:
            return
        screen = next(
            (s for s in QGuiApplication.screens() if monitor_id(s) == self.prefs.monitor),
            QGuiApplication.primaryScreen(),
        )
        bounds = screen.availableGeometry()
        relative = self.prefs.positions.get(monitor_id(screen))
        point = (
            bounds.topLeft() + QPoint(*relative)
            if relative is not None
            else QPoint(bounds.right() - self.width() - 26, bounds.top() + 42)
        )
        self.move(constrain(bounds, self.size(), point))

    def refresh(self):
        state = self.session.interaction
        self.core.display(state.state, self.prefs.reduced_motion, state.audio_level)
        self.details.setText(
            f"Microphone off · Voice unavailable\nTask   {state.task or 'None'}\n"
            f"Transcript   {state.transcript or 'Unavailable'}\nAI provider not configured"
        )
        self.update()

    def toggle(self):
        self.expanded = not self.expanded
        self.card.setVisible(self.expanded)
        self.toolbar.setVisible(self.expanded or self.underMouse())
        self._layout()
        self.restore()

    def enterEvent(self, event):
        self.toolbar.show()

    def leaveEvent(self, event):
        if not self.expanded:
            self.toolbar.hide()

    def open_menu(self):
        self.hold.stop()
        self.press = None
        self.menu.popup(self.mapToGlobal(self.rect().center()))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.open_menu()
        elif event.button() == Qt.MouseButton.LeftButton:
            self.press = event.globalPosition().toPoint()
            self.offset = self.press - self.pos()
            self.dragging = False
            self.hold.start(600)

    def mouseMoveEvent(self, event):
        if self.press is None:
            return
        point = event.globalPosition().toPoint()
        if (point - self.press).manhattanLength() >= QApplication.startDragDistance():
            self.hold.stop()
            if not self.dragging and not self.overlay:
                self.press = None
                self.windowHandle().startSystemMove()
                return
            self.dragging = True
        if self.dragging:
            self.move(point - self.offset)

    def mouseReleaseEvent(self, event):
        if self.press is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self.hold.stop()
        self.press = None
        if not self.dragging:
            self.toggle()
            return
        screen = QGuiApplication.screenAt(event.globalPosition().toPoint()) or self.screen()
        bounds = screen.availableGeometry()
        self.move(constrain(bounds, self.size(), self.pos(), 24))
        relative = self.pos() - bounds.topLeft()
        self.positioned.emit(monitor_id(screen), relative.x(), relative.y())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.overlay:
            p.fillRect(self.rect(), QColor("#061426"))
        s = self.scale_factor
        p.scale(s, s)
        p.setPen(QPen(QColor("#934aeaff"), 1.4))
        p.save()
        p.translate(102, 103)
        p.rotate(-9)
        p.drawEllipse(QRectF(-101, -22, 202, 44))
        p.restore()
        interaction = self.session.interaction
        accent = MOTION.get(interaction.state, MOTION[State.IDLE])[0]
        glow(p, 202, 95, 36, accent, 120)
        frame(p, 195, 55, 190, 86, 11, "#fa041626", accent)
        p.setFont(font(16, True))
        p.setPen(QColor(accent))
        p.drawText(236, 80, interaction.state.value)
        for i, level in enumerate([3, 7, 12, 5, 9, 4, 2]):
            height = 1.5 + level * interaction.audio_level
            p.drawLine(208 + 4 * i, round(75 - height), 208 + 4 * i, round(75 + height))
        p.setFont(font(12))
        p.setPen(QColor(ICE))
        p.drawText(207, 102, "Mic off · Cam off · Screen off")
        p.drawText(
            207, 123, "Cloud " + ("on" if interaction.cloud else "off") + "   ·   Memory off"
        )

    def closeEvent(self, event):
        self.actions.quit.emit()
        super().closeEvent(event)
