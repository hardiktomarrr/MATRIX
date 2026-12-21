from collections import deque
from datetime import datetime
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
    QToolButton,
    QWidget,
)

from matrix.platform.metrics import ROLES, Metrics
from matrix.ui.art import BLUE, CYAN, GOLD, GREEN, ICE, MUTED, font, icon
from matrix.ui.chat import Composer, Transcript, tail
from matrix.ui.core import Core, arc
from matrix.ui.full.background import HEIGHT, PANELS, WIDTH, backdrop

CENTER = Qt.AlignmentFlag.AlignCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
COLORS = [GOLD, CYAN, "#d5e9ff", BLUE, GREEN, "#ff7589"]


class Graph(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.history = deque(maxlen=60)
        self.setAccessibleName("Recent CPU usage")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor("#163956"))
        for i in range(0, self.width(), 18):
            p.drawLine(i, 0, i, self.height())
        for i in range(0, self.height(), 12):
            p.drawLine(0, i, self.width(), i)
        if len(self.history) < 2:
            return
        path = QPainterPath()
        for i, v in enumerate(self.history):
            point = QPointF(
                i * (self.width() - 1) / (len(self.history) - 1),
                (100 - v) * (self.height() - 3) / 100 + 1,
            )
            path.lineTo(point) if i else path.moveTo(point)
        p.strokePath(path, QPen(QColor(CYAN), 2))
        path.lineTo(self.width(), self.height())
        path.lineTo(0, self.height())
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0, QColor("#d400ceef"))
        gradient.setColorAt(1, QColor("#1500ceef"))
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

    def label(self, x, y, w, h, text="", size=16, color=ICE, bold=False, align=None):
        item = QLabel(self)
        item.setGeometry(x, y, w, h)
        item.setTextFormat(Qt.TextFormat.PlainText)
        item.setFont(font(size, bold))
        item.setStyleSheet(f"color:{color};background:transparent;")
        item.setText(text)
        if align:
            item.setAlignment(align)
        return item

    def symbol(self, x, y, size, name, color=CYAN):
        item = self.label(x, y, size, size)
        item.setPixmap(icon(name, color).pixmap(size * 2, size * 2))
        item.setScaledContents(True)
        return item

    def button(self, x, y, w, h, name, text, callback, tip="", color=CYAN, vertical=False):
        b = QToolButton(self) if vertical else QPushButton(self)
        b.setGeometry(x, y, w, h)
        b.setText(text)
        b.setFont(font(14 if vertical else 15, True))
        b.setAccessibleName(text or tip)
        b.setToolTip(tip or text)
        if name:
            b.setIcon(icon(name, color))
            side = 27 if vertical or not text else 20
            b.setIconSize(QSize(side, side))
        if vertical:
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        if callback:
            b.clicked.connect(callback)
        else:
            b.setEnabled(False)
            # Qt normally grays disabled icons. Keep their original category colors.
            artwork = icon(name, color)

            fixed = QIcon(artwork)
            fixed.addPixmap(artwork.pixmap(64, 64), QIcon.Mode.Disabled)
            b.setIcon(fixed)
        return b

    def _header(self):
        self.symbol(26, 19, 49, "orb")
        self.label(86, 10, 210, 39, "M.A.T.R.I.X.", 29, CYAN, True)
        self.label(88, 48, 210, 23, "Linux Mint Desktop Assistant", 14)
        x = 320
        for name, w in zip(
            ("Home", "Apps", "Files", "Media", "Automation", "Settings"),
            (93, 91, 90, 102, 145, 111),
            strict=True,
        ):
            b = self.button(x, 21, w, 42, name.lower(), name, lambda _, n=name: self.navigate(n))
            b.setCheckable(True)
            self.nav.append(b)
            x += w + 6
        self.nav[0].setChecked(True)
        self.clock = self.label(1008, 11, 139, 37, "", 26, CYAN, True, CENTER)
        self.date = self.label(1007, 47, 141, 23, "", 14, ICE, False, CENTER)
        self.symbol(1158, 18, 21, "network")
        self.link = self.label(1185, 14, 99, 28, size=14)
        self.symbol(1158, 48, 21, "volume")
        self.sound = self.label(1185, 44, 110, 27, size=14)
        self.symbol(1281, 18, 23, "battery")
        self.charge = self.label(1310, 14, 90, 29, size=14)
        self.mode_button = self.button(
            1280, 44, 121, 31, "orb", "Orb Mode", self.actions.switch.emit
        )
        self.button(
            1420,
            21,
            52,
            44,
            "user",
            "",
            lambda: self.actions.settings.emit("Interface"),
            "Primary profile settings",
        )

    def navigate(self, name):
        for b in self.nav:
            b.setChecked(b.text() == name and name != "Settings")
        if name == "Settings":
            self.nav[0].setChecked(True)
            self.actions.settings.emit("Interface")
        else:
            self.message.setText(
                {
                    "Home": "Select a control to get started.",
                    "Apps": "App launching is unavailable.",
                    "Files": "File actions are unavailable.",
                    "Media": "Media controls are unavailable.",
                    "Automation": "Routines are unavailable.",
                }[name]
            )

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
            self.symbol(x + 18, y + 12, 22, glyph)
            self.label(x + 48, y + 7, w - 70, 33, title, 17, CYAN, True)
        self.button(294, 120, 102, 30, "pulse", "Health", self.actions.health.emit)
        self.readings = []
        for i, (name, key) in enumerate(
            [("CPU", "cpu"), ("RAM", "ram"), ("Battery", "battery"), ("Network", "network")]
        ):
            x, y = 45 + 183 * (i % 2), 175 + 76 * (i // 2)
            self.symbol(x + 12, y + 12, 30, key)
            self.label(x + 66, y, 112, 24, name, 15, MUTED)
            self.readings.append(self.label(x + 66, y + 23, 117, 33, size=21, bold=True))
        self.graph = Graph(self)
        self.graph.setGeometry(44, 346, 350, 48)
        self.chart_text = self.label(
            44, 318, 350, 25, "CPU history · Waiting for samples", 13, MUTED
        )
        self.label(240, 435, 157, 29, "Launch unavailable", 14, MUTED, False, RIGHT)
        for i, role in enumerate(ROLES):
            title = apps.get(role, "Unavailable")
            b = self.button(
                42 + i % 3 * 121, 484 + i // 3 * 72, 111, 64, role, "", None, title, COLORS[i], True
            )
            short = {"Firefox Web Browser": "Firefox", "Visual Studio Code": "VS Code"}.get(
                title, title
            )
            b.setText(b.fontMetrics().elidedText(short, Qt.TextElideMode.ElideRight, 100))
        self.activity = [self.label(45, 706 + 22 * i, 350, 22, size=14) for i in range(3)]
        self.activity[0].setText("No activity this session")
        self.weather_label = self.label(1107, 170, 348, 143, "", 17, ICE, False, CENTER)
        self.weather_label.setWordWrap(True)
        self.weather_button = self.button(
            1162,
            328,
            238,
            40,
            "location",
            "Weather settings",
            lambda: self.actions.settings.emit("Privacy"),
        )
        self.weather(None)
        self.provider = self.label(1300, 422, 157, 29, "Not configured", 14, CYAN, True, RIGHT)
        self.assistant_status = self.label(1106, 464, 350, 32, size=15)
        self.composer = Composer(self)
        self.composer.setGeometry(1106, 500, 350, 43)
        self.console_button = self.button(
            1106, 553, 113, 40, "history", "Transcript", self.toggle_console
        )
        self.button(
            1227,
            553,
            126,
            40,
            "settings",
            "AI settings",
            lambda: self.actions.settings.emit("AI Provider"),
        )
        self.button(1361, 553, 96, 40, "stop", "Stop", self.actions.stop.emit)
        self.symbol(1114, 704, 37, "task", MUTED)
        self.label(1170, 691, 279, 30, "Reminders unavailable", 18, ICE, True)
        self.label(1170, 721, 275, 26, "Scheduler is off", 15, MUTED)

    def _center(self, motion):
        self.core = Core(self, motion=motion)
        self.core.set_active(False)
        self.core.setGeometry(496, 79, 508, 508)
        self.console = Transcript(self)
        self.console.setGeometry(442, 340, 616, 221)
        self.console.hide()
        self.symbol(539, 598, 48, "pulse")
        self.greeting = self.label(606, 587, 368, 37, size=23, color=CYAN, bold=True)
        self.message = self.label(606, 625, 365, 29, "Select a control to get started.", 17)
        self.indicators = self.label(427, 692, 646, 36, size=16, color=ICE, align=CENTER)
        self.hint = self.label(426, 732, 648, 33, size=14, color=MUTED, align=CENTER)

    def toggle_console(self):
        self.show_console(self.console.isHidden())

    def show_console(self, show=True):
        self.console.setVisible(show)
        self.console_button.setText("Hide" if show else "Transcript")
        if show:
            self.core.setGeometry(619, 79, 262, 262)
        else:
            self.core.setGeometry(496, 79, 508, 508)

    def _dock(self, apps):
        self.label(32, 811, 360, 39, "MATRIX   /   v0.1.0", 15, CYAN, True)
        for i, role in enumerate(["apps", *ROLES, "settings", "power"]):
            action = {
                "apps": lambda: self.navigate("Apps"),
                "settings": lambda: self.actions.settings.emit("Interface"),
            }.get(role)
            tip = apps.get(role, role.title())
            if action is None:
                tip += " · Unavailable"
            self.button(
                469 + 64 * i,
                801,
                51,
                48,
                role,
                "",
                action,
                tip,
                COLORS[i - 1] if 1 <= i <= 6 else CYAN,
            )
        self.label(
            1110,
            812,
            348,
            36,
            self.session.capabilities.session.value + "   ·   " + "Primary profile",
            15,
            MUTED,
            False,
            RIGHT,
        )

    def apply(self, prefs):
        self.prefs = prefs
        self.background = backdrop(prefs.high_contrast)
        self.setStyleSheet(
            """
          QPushButton,QToolButton {background:#081e33; color:#dcf6ff; border:1px solid #1c5974;
                                   border-radius:9px; padding:1px;}
          QPushButton:checked,QPushButton:hover {border:1px solid #35f4ff; color:#75fcff;
                                                  background:#004864;}
          QPushButton:focus {border:2px solid white;}
          QToolButton:disabled,QPushButton:disabled {background:#071b2c; color:#b0d2e3;}
        """.replace("#1c5974", "#b0f8ff" if prefs.high_contrast else "#1c5974")
        )
        self.refresh()
        self.update()

    def refresh(self):
        turn = self.session.interaction
        self.core.display(turn.state, self.prefs.reduced_motion, turn.audio_level)
        self.provider.setText(turn.provider_status)
        self.console.display(turn.transcript)
        self.composer.send.setEnabled(not turn.busy)
        summary = turn.preview or turn.notice or "No AI provider connected · Open AI settings"
        self.assistant_status.setText(tail(summary, self.assistant_status.fontMetrics(), 346))
        self.assistant_status.setToolTip("")
        self.message.setText(
            turn.state.value + "  ·  Mic off"
            if turn.busy
            else "Enter a message in MATRIX Assistant."
        )
        cloud = "on" if turn.cloud else "off"
        self.indicators.setText(
            f"Mic off    ·    Camera off    ·    Screen off    ·    Cloud {cloud}"
            "    ·    Memory off"
        )
        if turn.task or turn.notice:
            self.message.setText(
                self.message.fontMetrics().elidedText(
                    turn.task or turn.notice, Qt.TextElideMode.ElideRight, 354
                )
            )

    def weather(self, text):
        self.weather_label.setText(text or "Weather unavailable\n\nLocation sharing is off")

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
            widget.setFont(font(15 if len(value) > 6 else 22, True))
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
        self.update()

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
            self.greeting.fontMetrics().elidedText(greeting, Qt.TextElideMode.ElideRight, 360)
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
            p.translate(72 + 183 * (i % 2), 202 + 76 * (i // 2))
            arc(p, 28, 0, 360, 4, "#184769")
            if value:
                arc(p, 28, 90, -3.6 * value, 4, CYAN)
            p.restore()


class FullWindow(QGraphicsView):
    def __init__(self, session, actions, apps, *, motion=None):
        super().__init__()
        self.setWindowTitle("MATRIX · Full Interface")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundBrush(QColor("#020d1b"))
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self.canvas = Dashboard(session, actions, apps, motion=motion)
        self.actions = actions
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

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event):
        super().showEvent(event)
        self.canvas.tick()
        self.canvas.clock_timer.start(1000)
        self.canvas.core.set_active(True)
        self.canvas.refresh()

    def hideEvent(self, event):
        self.canvas.clock_timer.stop()
        self.canvas.core.set_active(False)
        super().hideEvent(event)

    def closeEvent(self, event):
        self.actions.quit.emit()
        super().closeEvent(event)
