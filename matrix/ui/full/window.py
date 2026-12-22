from collections import deque
from datetime import datetime
from functools import partial
from getpass import getuser
from time import monotonic

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QShortcut
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QLabel,
    QPushButton,
    QWidget,
)

from matrix.core.session import State
from matrix.platform.metrics import ROLES, Metrics
from matrix.ui.art import font, icon
from matrix.ui.chat import Composer, ConfirmationCard, Transcript, tail
from matrix.ui.core import Core, arc
from matrix.ui.full.background import HEIGHT, PANELS, WIDTH, backdrop
from matrix.ui.motion import MOTION
from matrix.ui.theme import (
    ABYSS,
    BODY,
    BRIGHT,
    CONTAINER,
    DISPLAY,
    EDGE,
    GLOW,
    HIGH,
    LINE,
    MONO,
    MUTED,
    SOFT,
    TEXT,
    color,
)

CENTER = Qt.AlignmentFlag.AlignCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class Graph(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.history = deque(maxlen=60)
        self.setAccessibleName("Recent CPU usage")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(color(BRIGHT, 0.16), 1))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        if len(self.history) < 2:
            return
        path = QPainterPath()
        for i, v in enumerate(self.history):
            point = QPointF(
                i * (self.width() - 1) / (len(self.history) - 1),
                (100 - v) * (self.height() - 3) / 100 + 1,
            )
            path.lineTo(point) if i else path.moveTo(point)
        p.strokePath(path, QPen(QColor(BRIGHT), 1.7))
        path.lineTo(self.width(), self.height())
        path.lineTo(0, self.height())
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0, color(BRIGHT, 0.48))
        gradient.setColorAt(1, color(BRIGHT, 0.045))
        p.fillPath(path, gradient)


class Dashboard(QWidget):
    def __init__(self, session, actions, apps, *, motion=None):
        super().__init__()
        self.setFixedSize(WIDTH, HEIGHT)
        self.session, self.actions = session, actions
        self.background = None
        self.activities = deque(maxlen=3)
        self.nav = []
        self._header()
        self._panels(apps)
        self._center(motion)
        self._dock(apps)
        self.metrics(Metrics())
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.tick)
        try:
            self.display_name = getuser().capitalize()
        except (KeyError, OSError):
            self.display_name = ""
        self.tick()

    def label(
        self,
        x,
        y,
        w,
        h,
        text="",
        size=16,
        color=TEXT,
        bold=False,
        align=None,
        family=BODY,
        spacing=0,
    ):
        item = QLabel(self)
        item.setGeometry(x, y, w, h)
        item.setTextFormat(Qt.TextFormat.PlainText)
        item.setFont(font(size, bold, spacing, family))
        item.setStyleSheet(f"color:{color};background:transparent;")
        item.setText(text)
        if align:
            item.setAlignment(align)
        return item

    def symbol(self, x, y, size, name, color=BRIGHT):
        item = self.label(x, y, size, size)
        item.setPixmap(icon(name, color).pixmap(size * 2, size * 2))
        item.setScaledContents(True)
        return item

    def button(self, x, y, w, h, name, text, callback, tip="", color=BRIGHT):
        b = QPushButton(self)
        b.setGeometry(x, y, w, h)
        b.setText(text)
        b.setFont(font(15))
        b.setAccessibleName(text or tip)
        b.setToolTip(tip or text)
        if name:
            b.setIcon(icon(name, color))
            side = 22 if not text else 18
            b.setIconSize(QSize(side, side))
        if callback:
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(callback)
        else:
            b.setEnabled(False)
            # Keep disabled icons legible on the dark surface.
            artwork = icon(name, color)

            fixed = QIcon(artwork)
            fixed.addPixmap(artwork.pixmap(64, 64), QIcon.Mode.Disabled)
            b.setIcon(fixed)
        return b

    def _header(self):
        self.symbol(53, 30, 42, "orb", GLOW)
        self.label(109, 24, 192, 30, "M.A.T.R.I.X.", 23, GLOW, True, family=DISPLAY, spacing=1.2)
        self.label(109, 53, 205, 21, "Linux Mint Desktop Assistant", 13, MUTED)
        x = 315
        for name, w in zip(
            ("Home", "Apps", "Files", "Media", "Automation", "Settings"),
            (93, 86, 82, 94, 134, 109),
            strict=True,
        ):
            b = self.button(x, 31, w, 40, name.lower(), name, lambda _, n=name: self.navigate(n))
            b.setCheckable(True)
            self.nav.append(b)
            x += w + 3
        self.nav[0].setChecked(True)
        self.clock = self.label(951, 22, 132, 32, size=21, color=TEXT, align=CENTER, family=MONO)
        self.date = self.label(951, 54, 132, 22, size=13, color=MUTED, align=CENTER)
        self.symbol(1100, 29, 18, "network")
        self.link = self.label(1125, 24, 93, 26, size=13)
        self.symbol(1100, 56, 18, "volume")
        self.sound = self.label(1125, 52, 93, 26, size=13)
        self.symbol(1228, 29, 19, "battery")
        self.charge = self.label(1200, 52, 75, 26, size=13, align=CENTER)
        self.mode_button = self.button(
            1281, 30, 118, 42, "orb", "Orb Mode", self.actions.switch.emit, color=GLOW
        )
        self.mode_button.setObjectName("mode")
        self.button(
            1407,
            30,
            44,
            42,
            "user",
            "",
            lambda: self.actions.settings.emit("Interface"),
            "Primary profile settings",
        )

    def navigate(self, name):
        if name != "Settings":
            self.show_console(False)
        for b in self.nav:
            b.setChecked(b.text() == name and name != "Settings")
        if name == "Settings":
            self.nav[0].setChecked(True)
            self.actions.settings.emit("Interface")
        else:
            self.message.setText(
                {
                    "Home": "Enter a message in MATRIX Assistant.",
                    "Apps": "Use a shortcut or ask MATRIX to list apps.",
                    "Files": "Try List files in Downloads or Open folder Documents.",
                    "Media": "Try Pause media or Set volume to 40%.",
                    "Automation": "Routines are unavailable.",
                }[name]
            )

    def launch_app(self, entry, _checked=False):
        self.actions.command.emit("Launch " + entry + ".desktop")

    def _panels(self, apps):
        for (x, y, w, _h), (glyph, title) in zip(
            PANELS,
            [
                ("cpu", "SYSTEM STATUS"),
                ("bolt", "QUICK SHORTCUTS"),
                ("history", "RECENT ACTIVITY"),
                ("weather", "WEATHER & LOCATION"),
                ("mic", "MATRIX ASSISTANT"),
                ("task", "TASKS & REMINDERS"),
            ],
            strict=True,
        ):
            self.symbol(x + 24, y + 25, 20, glyph)
            self.label(
                x + 55, y + 18, w - 70, 34, title, 15, GLOW, True, family=DISPLAY, spacing=0.9
            )
        self.button(285, 130, 93, 34, "pulse", "Health", self.actions.health.emit)
        self.readings = []
        for i, name in enumerate(("CPU", "RAM", "Battery", "Network")):
            x, y = 56 + 164 * (i % 2), 179 + 62 * (i // 2)
            self.symbol(x + 11, y + 12, 21, name.lower(), BRIGHT)
            self.label(x + 55, y - 2, 110, 21, name, 14, MUTED)
            self.readings.append(self.label(x + 55, y + 17, 110, 28, size=19))
        self.graph = Graph(self)
        self.graph.setGeometry(56, 319, 318, 35)
        self.chart_text = self.label(56, 294, 318, 24, size=12, color=MUTED, family=MONO)
        for i, role in enumerate(ROLES):
            x, y = 57 + 164 * (i % 2), 446 + 40 * (i // 2)
            app = apps.get(role)
            title = app.name if app else "Unavailable"
            short = {"Firefox Web Browser": "Firefox", "Visual Studio Code": "VS Code"}.get(
                title, title
            )
            callback = partial(self.launch_app, app.id) if app else None
            name = self.button(
                x, y - 7, 155, 35, role, short, callback, title, BRIGHT if callback else MUTED
            )
            name.setText(name.fontMetrics().elidedText(short, Qt.TextElideMode.ElideRight, 120))
        self.button(
            56, 554, 155, 29, "apps", "List apps", lambda: self.actions.command.emit("List apps")
        )
        self.button(
            216,
            554,
            157,
            29,
            "history",
            "Actions",
            lambda: self.actions.command.emit("Action history"),
        )
        self.activity = [
            self.label(56, 659 + 29 * i, 318, 26, size=14, color=MUTED) for i in range(3)
        ]
        self.activity[0].setText("No activity this session")
        self.weather_label = self.label(1126, 169, 318, 108, size=15)
        self.location_status = self.label(1126, 222, 318, 27, "Location sharing is off", 14, MUTED)
        self.weather_label.setWordWrap(True)
        self.weather_button = self.button(
            1118,
            279,
            168,
            36,
            "location",
            "Weather settings",
            lambda: self.actions.settings.emit("Privacy"),
        )
        self.weather(None)
        self.provider = self.label(1126, 400, 318, 24, size=13, color=BRIGHT, family=MONO)
        self.assistant_status = self.label(1126, 428, 318, 34, size=15)
        self.composer = Composer(self, actions=self.actions)
        self.composer.setGeometry(1126, 472, 318, 44)
        self.console_button = self.button(
            1116, 526, 108, 39, "history", "Transcript", self.toggle_console
        )
        self.button(
            1224,
            526,
            125,
            39,
            "settings",
            "AI settings",
            lambda: self.actions.settings.emit("AI Provider"),
        )
        self.button(1363, 526, 87, 39, "stop", "Stop", self.actions.stop.emit)
        self.label(1126, 657, 315, 30, "Reminders unavailable", 16, TEXT)
        self.label(1126, 689, 315, 24, "Scheduler is off", 14, MUTED)

    def _center(self, motion):
        self.core = Core(self, motion=motion)
        self.core.setGeometry(490, 89, 520, 520)
        self.console = Transcript(self)
        self.console.setGeometry(449, 612, 602, 110)
        self.console.hide()
        self.confirmation = ConfirmationCard(self.actions, self)
        self.confirmation.setGeometry(449, 612, 602, 110)
        self.greeting = self.label(
            439, 608, 622, 49, size=32, color=TEXT, bold=True, align=CENTER, family=DISPLAY
        )
        self.message = self.label(441, 661, 618, 40, size=17, color=GLOW, align=CENTER)
        self.indicators = self.label(421, 722, 658, 36, size=14, color=MUTED, align=CENTER)
        self.hint = self.label(1040, 817, 424, 24, size=12, color=MUTED, align=RIGHT, family=MONO)

    def toggle_console(self):
        self.show_console(self.console.isHidden())

    def show_console(self, show=True):
        if self.confirmation.request:
            return
        self.console.setVisible(show)
        self.console_button.setText("Hide" if show else "Transcript")
        self.greeting.setVisible(not show)
        self.message.setVisible(not show)

    def _dock(self, apps):
        self.label(37, 793, 360, 39, "MATRIX   /   v0.1.0", 14, MUTED, family=MONO)
        for i, role in enumerate(["apps", *ROLES, "settings", "power"]):
            action = {
                "apps": lambda: self.navigate("Apps"),
                "settings": lambda: self.actions.settings.emit("Interface"),
                "power": lambda: self.actions.command.emit("Lock screen"),
            }.get(role)
            app = apps.get(role)
            if app:
                action = partial(self.launch_app, app.id)
            tip = app.name if app else role.title()
            if action is None:
                tip += " · Unavailable"
            self.button(501 + 56 * i, 790, 50, 46, role, "", action, tip, GLOW if action else MUTED)
        self.label(
            1088,
            787,
            376,
            30,
            self.session.capabilities.session.value + "   ·   Primary profile",
            14,
            TEXT,
            False,
            RIGHT,
        )

    def apply(self, prefs):
        self.prefs = prefs
        self.background = backdrop(prefs.high_contrast)
        border = GLOW if prefs.high_contrast else "transparent"
        self.setStyleSheet(f"""
          QPushButton {{background:transparent; color:{TEXT}; border:1px solid {border};
                        border-radius:10px; padding:1px;}}
          QPushButton#mode {{background:{HIGH}; color:{SOFT}; border-color:{EDGE};}}
          QPushButton:checked, QPushButton:hover, QPushButton#mode:hover {{
              color:{SOFT}; background:{CONTAINER};}}
          QPushButton:focus, QPushButton#mode:focus {{border-color:{SOFT};}}
          QPushButton:disabled {{border:0;}}
        """)
        self.refresh()
        self.update()

    def refresh(self):
        turn = self.session.interaction
        was_pending = self.confirmation.request is not None
        self.confirmation.display(turn.confirmation)
        self.console_button.setEnabled(turn.confirmation is None)
        if turn.confirmation:
            self.greeting.hide()
            self.message.hide()
            self.console.hide()
            self.confirmation.raise_()
        elif was_pending:
            self.show_console()
        self.core.display(turn.state, self.prefs.reduced_motion, turn.audio_level)
        status = turn.provider_status
        if turn.state in (
            State.LISTENING,
            State.THINKING,
            State.SPEAKING,
            State.EXECUTING,
            State.CONFIRMING,
        ):
            status += "  ·  " + (
                "Processing" if turn.state == State.EXECUTING else turn.state.value
            )
        self.provider.setText(
            self.provider.fontMetrics().elidedText(
                status, Qt.TextElideMode.ElideRight, self.provider.width()
            )
        )
        ink = MOTION.get(turn.state, MOTION[State.IDLE]).accent
        style = f"color:{ink};background:transparent;"
        if self.provider.styleSheet() != style:
            self.provider.setStyleSheet(style)
        self.console.display(turn.transcript)
        self.composer.send.setEnabled(not turn.busy)
        self.composer.microphone_state(turn)
        summary = turn.preview or turn.notice or "No AI provider connected"
        if summary.startswith("No AI provider connected") and not turn.transcript:
            summary = "No provider connected. Open AI settings."
        if turn.busy and not turn.preview and turn.task:
            summary = turn.task
        self.assistant_status.setText(
            tail(summary, self.assistant_status.fontMetrics(), self.assistant_status.width())
        )
        prompt = turn.task or turn.notice or "Enter a message in MATRIX Assistant."
        self.message.setText(
            self.message.fontMetrics().elidedText(
                prompt, Qt.TextElideMode.ElideRight, self.message.width()
            )
        )
        cloud = "on" if turn.cloud else "off"
        self.indicators.setText(
            f"Mic {turn.mic_status}    ·    Camera off    ·    Screen off    ·    Cloud {cloud}"
            "    ·    Memory off"
        )

    def weather(self, text):
        self.weather_label.setGeometry(1126, 169 if text else 190, 318, 108 if text else 30)
        self.weather_label.setText(text or "Weather unavailable")
        self.location_status.setVisible(not text)

    def metrics(self, data):
        self.data = data

        def percent(v):
            return "Unavailable" if v is None else f"{v:.0f}%"

        net = {None: "Unavailable", True: "Link up", False: "Link down"}[data.network]
        self.link.setText(net)
        self.sound.setText(data.volume)
        self.charge.setText(percent(data.battery))
        for widget, value in zip(
            self.readings,
            [percent(data.cpu), percent(data.ram), percent(data.battery), net],
            strict=True,
        ):
            widget.setFont(font(14) if len(value) > 6 else font(19, True, family=DISPLAY))
            widget.setText(value)
        if data.cpu is None:
            self.graph.history.clear()
        else:
            self.graph.history.append(data.cpu)
        count = len(self.graph.history)
        self.chart_text.setText(
            f"CPU history  ·  {count} samples" if count >= 2 else "CPU history  ·  Unavailable"
        )
        self.graph.update()
        self.update(52, 175, 325, 115)

    def log(self, text):
        self.activities.appendleft((monotonic(), text))
        self.tick()

    def tick(self):
        now = datetime.now()
        self.clock.setText(now.strftime("%H:%M:%S"))
        self.date.setText(now.strftime("%a, %d %b %Y"))
        period = "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
        greeting = f"Good {period}" + (f", {self.display_name}" if self.display_name else "")
        self.greeting.setText(
            self.greeting.fontMetrics().elidedText(
                greeting, Qt.TextElideMode.ElideRight, self.greeting.width()
            )
        )
        for label, (time, text) in zip(self.activity, self.activities, strict=False):
            seconds = int(monotonic() - time)
            when = f"{seconds}s ago" if seconds < 60 else f"{seconds // 60}m ago"
            label.setText(f"{text}   ·   {when}")

    def paintEvent(self, event):
        p = QPainter(self)
        if self.background:
            p.drawPixmap(0, 0, self.background)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i, value in enumerate(
            [self.data.cpu, self.data.ram, self.data.battery, 100 if self.data.network else 0]
        ):
            p.save()
            p.translate(77.5 + 164 * (i % 2), 201.5 + 62 * (i // 2))
            arc(p, 21, 0, 360, 2.4, LINE)
            if value:
                arc(p, 21, 90, -3.6 * value, 2.4, BRIGHT)
            p.restore()


class FullWindow(QGraphicsView):
    def __init__(self, session, actions, apps, *, motion=None):
        super().__init__()
        self.setWindowTitle("MATRIX · Full Interface")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundBrush(QColor(ABYSS))
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self.canvas = Dashboard(session, actions, apps, motion=motion)
        self.actions = actions
        # A native viewport child can composite the orb independently of the
        # dashboard. QGraphicsProxyWidget cannot host an OpenGL widget.
        self.core_rect = QRectF(self.canvas.core.geometry())
        self.canvas.core.setParent(self.viewport())
        self.canvas.core.show()
        scene.addWidget(self.canvas)
        self.setSceneRect(QRectF(0, 0, WIDTH, HEIGHT))
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.zoom = 1
        self.resize(self.screen().availableGeometry().size() * 0.94)
        QShortcut("Escape", self, activated=actions.stop.emit)
        QShortcut("Ctrl+,", self, activated=lambda: actions.settings.emit("Interface"))

    def apply(self, prefs):
        self.canvas.apply(prefs)
        self.zoom = prefs.scale / 100
        self._fit()

    def _fit(self):
        factor = min((self.width() - 3) / WIDTH, (self.height() - 3) / HEIGHT)
        self.resetTransform()
        self.scale(max(0.45, factor) * self.zoom, max(0.45, factor) * self.zoom)
        self._align_core()

    def _align_core(self):
        self.canvas.core.setGeometry(self.mapFromScene(self.core_rect).boundingRect())

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self._align_core()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event):
        super().showEvent(event)
        self.canvas.tick()
        self.canvas.clock_timer.start(1000)
        self._align_core()
        self.canvas.refresh()

    def hideEvent(self, event):
        self.canvas.clock_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event):
        self.actions.quit.emit()
        super().closeEvent(event)
