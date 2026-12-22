from collections import deque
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
from matrix.ui.art import font, icon
from matrix.ui.chat import Composer, ConfirmationCard, Transcript, tail
from matrix.ui.core import Core
from matrix.ui.motion import AUDIO_STATES, MOTION
from matrix.ui.theme import (
    ABYSS,
    DISPLAY,
    GLOW,
    LINE,
    LOW,
    MONO,
    MUTED,
    TEXT,
    color,
    panel_style,
)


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
        self.confirmation_expanded = False
        self.press = None
        self.dragging = False
        self.scale_factor = 1
        self.core = Core(self, small=True)
        self.waveform = deque(maxlen=10)
        self.toolbar = QWidget(self)
        row = QHBoxLayout(self.toolbar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(7)
        for name, tip, func in [
            ("expand", "Switch to Full Interface", actions.switch.emit),
            ("lock", "Privacy", lambda: actions.settings.emit("Privacy")),
            ("settings", "Settings", lambda: actions.settings.emit("Interface")),
            ("stop", "Stop", actions.stop.emit),
        ]:
            button = QPushButton(icon(name), "")
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setFixedSize(36, 33)
            button.setIconSize(QSize(18, 18))
            button.setStyleSheet("padding:0;")
            button.clicked.connect(func)
            row.addWidget(button)
        self.toolbar.hide()
        self.card = QFrame(self)
        self.card.setObjectName("card")
        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(17, 16, 17, 16)
        layout.setSpacing(10)
        self.details = QLabel()
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)
        self.details.setStyleSheet(f"color:{MUTED};")
        layout.addWidget(self.details)
        self.console = Transcript()
        layout.addWidget(self.console, 1)
        self.composer = Composer(actions=actions)
        layout.addWidget(self.composer)
        self.confirmation = ConfirmationCard(actions)
        layout.addWidget(self.confirmation, 1)
        self.connection = QPushButton("AI settings")
        self.connection.clicked.connect(lambda: actions.settings.emit("AI Provider"))
        buttons = QHBoxLayout()
        buttons.setSpacing(4)
        self.card.setStyleSheet("QPushButton {padding:6px 5px;font-size:13px;}")
        for title, func in [
            ("Full Interface", actions.switch.emit),
            ("Stop", actions.stop.emit),
            ("Collapse", self.toggle),
        ]:
            button = QPushButton(title)
            button.clicked.connect(func)
            buttons.addWidget(button)
            if title == "Collapse":
                self.collapse = button
        buttons.addWidget(self.connection)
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
        self.mute = self.menu.addAction("Mute microphone · Already off", actions.mute.emit)
        self.mute.setEnabled(False)
        self.menu.addAction("Privacy", lambda: actions.settings.emit("Privacy"))
        self.menu.addAction("Settings", lambda: actions.settings.emit("Interface"))
        self.menu.addSeparator()
        self.menu.addAction("Quit", actions.quit.emit)
        self.hold = QTimer(self)
        self.hold.setSingleShot(True)
        self.hold.timeout.connect(self.open_menu)
        QShortcut("Space", self, activated=self.toggle, context=Qt.ShortcutContext.WidgetShortcut)
        for key, func in [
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
        width = max(390, round(434 * factor))
        height = round(218 * factor)
        notice = 88 if not self.overlay else 0
        self.card_height = max(
            235, min(320, self.screen().availableGeometry().height() - height - notice)
        )
        self.setFixedSize(width, height + notice + (self.card_height if self.expanded else 0))
        self.core.setGeometry(0, 0, height, height)
        self.toolbar.setGeometry(round(326 * factor) - 83, round(174 * factor), 166, 33)
        self.notice.setGeometry(14, height, width - 28, notice)
        self.card.setGeometry(4, height + notice, width - 8, self.card_height - 4)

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
        was_pending = self.confirmation.request is not None
        pending = state.confirmation is not None
        if pending and not self.expanded:
            self.confirmation_expanded = True
            self.toggle()
        self.confirmation.display(state.confirmation)
        self.collapse.setEnabled(not pending)
        self.console.setVisible(not pending)
        self.composer.setVisible(not pending)
        if was_pending and not pending and self.confirmation_expanded:
            self.confirmation_expanded = False
            if self.expanded:
                self.toggle()
        self.core.display(state.state, self.prefs.reduced_motion, state.audio_level)
        self.refresh_level()
        self.details.setText(
            "Microphone "
            + state.mic_status
            + " · "
            + state.speech_status
            + (" · " + state.task if state.task else "")
        )
        self.console.display(state.transcript)
        self.composer.send.setEnabled(not state.busy)
        self.composer.microphone_state(state)
        self.mute.setEnabled(state.mic_enabled)
        self.mute.setText(
            "Mute microphone" if state.mic_enabled else "Mute microphone · Already off"
        )
        self.update()

    def refresh_level(self):
        state = self.session.interaction
        if state.state in AUDIO_STATES and not self.prefs.reduced_motion:
            self.waveform.append(self.core.motion.input_level)
        else:
            self.waveform.clear()
        self.update()

    def toggle(self):
        if self.expanded and self.session.interaction.confirmation:
            return
        self.expanded = not self.expanded
        self.card.setVisible(self.expanded)
        self.toolbar.setVisible(self.expanded or self.underMouse())
        self._layout()
        self.restore()
        if self.expanded:
            self.composer.input.setFocus()
        else:
            self.setFocus()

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
            p.fillRect(self.rect(), QColor(ABYSS))
        p.scale(self.scale_factor, self.scale_factor)
        interaction = self.session.interaction
        accent = MOTION.get(interaction.state, MOTION[State.IDLE]).accent
        border = GLOW if self.prefs.high_contrast else LINE
        p.setPen(QPen(QColor(border), 1.15))
        p.setBrush(color(LOW, 0.98))
        p.drawRoundedRect(QRectF(220, 29, 212, 137), 16, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent))
        p.drawEllipse(QRectF(234, 47, 7, 7))
        p.setFont(font(18, True, family=DISPLAY))
        p.setPen(QColor(TEXT))
        p.drawText(250, 57, interaction.state.value)
        if any(self.waveform):
            p.setPen(QPen(QColor(accent), 1.7, cap=Qt.PenCapStyle.RoundCap))
            for i, level in enumerate(reversed(self.waveform)):
                height = round(10 * level)
                p.drawLine(412 - 4 * i, 51 - height, 412 - 4 * i, 51 + height)
        p.setFont(font(13, family=MONO))
        p.setPen(QColor(accent))
        p.drawText(234, 79, interaction.provider_status)
        p.setFont(font(14))
        p.setPen(QColor(TEXT))
        preview = interaction.preview or interaction.notice or "Click to type"
        if preview.startswith("No AI provider connected"):
            preview = "Open AI settings"
        p.drawText(234, 101, tail(preview, p.fontMetrics(), 181))
        p.setPen(QColor(border))
        p.drawLine(234, 113, 415, 113)
        p.setFont(font(12))
        p.setPen(QColor(TEXT if self.prefs.high_contrast else MUTED))
        if interaction.mic_active:
            p.setPen(QColor(GLOW))
        p.drawText(234, 133, f"Mic {interaction.mic_status}   ·   Cam off   ·   Screen off")
        p.setPen(QColor(TEXT if self.prefs.high_contrast else MUTED))
        if interaction.cloud:
            p.setPen(QColor(GLOW))
        p.drawText(
            234, 151, "Cloud " + ("on" if interaction.cloud else "off") + "   ·   Memory off"
        )

    def closeEvent(self, event):
        self.actions.quit.emit()
        super().closeEvent(event)
