"""Qt main-thread coordinator. Switching views never restarts any session service."""

from dataclasses import replace

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication

from matrix.core.appearance import Mode
from matrix.core.session import State
from matrix.platform.hotkey import GlobalShortcut
from matrix.ui.actions import Actions
from matrix.ui.diagnostics import HealthOverlay
from matrix.ui.full.window import FullWindow
from matrix.ui.orb.window import Orb
from matrix.ui.settings.panel import Settings
from matrix.ui.weather import Weather


class ModeManager(QObject):
    hotkey_result = pyqtSignal(str, str)
    hotkey_pressed = pyqtSignal(str)

    def __init__(self, session, desktop, bridge):
        super().__init__()
        self.session, self.desktop = session, desktop
        self.actions = Actions()
        self.weather = Weather()
        self.settings = Settings(self.actions, self.weather)
        self.health = HealthOverlay(session)
        self.orb = Orb(session, self.actions)
        self.full = None
        self.shortcut = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(desktop.request_sample)
        self.actions.health.connect(self.inspect)
        self.actions.switch.connect(self.switch)
        self.actions.stop.connect(self.stop)
        self.actions.settings.connect(self.open_settings)
        self.settings.applied.connect(self.configure)
        self.orb.positioned.connect(self.moved)
        self.weather.changed.connect(self.forecast)
        bridge.health_changed.connect(self.health.show_health)
        bridge.state_changed.connect(self.health.show_state)
        bridge.state_changed.connect(self.diagnostic_state)
        desktop.loaded.connect(self.start)
        desktop.sampled.connect(self.metrics)
        desktop.save_failed.connect(self.unsaved)
        self.hotkey_result.connect(self.shortcut_status)
        self.hotkey_pressed.connect(self.shortcut_trigger)
        app = QGuiApplication.instance()
        app.screenRemoved.connect(self.display_changed)
        app.screenAdded.connect(self.display_changed)
        for screen in app.screens():
            screen.availableGeometryChanged.connect(self.display_changed)

    def start(self, prefs, apps, writable):
        self.prefs = prefs
        self.full = FullWindow(self.session, self.actions, apps)
        self.orb.apply(prefs)
        self.full.apply(prefs)
        self.show_mode()
        self.register()
        if not writable:
            self.unsaved()

    def inspect(self):
        self.health.show()
        self.health.raise_()
        self.health.activateWindow()

    def diagnostic_state(self, event):
        if self.full and event.state == State.IDLE:
            self.full.canvas.log("System checks completed")

    def open_settings(self, page):
        self.settings.setWindowFlag(
            Qt.WindowType.WindowStaysOnTopHint, self.session.capabilities.request_overlay
        )
        self.settings.present(page, self.prefs)

    def configure(self, options):
        changed = options.hotkey != self.prefs.hotkey
        self.prefs = replace(options, positions=self.prefs.positions, monitor=self.prefs.monitor)
        self.desktop.save(self.prefs)
        self.orb.apply(self.prefs)
        self.full.apply(self.prefs)
        self.show_mode()
        if changed:
            self.register()

    def moved(self, monitor, x, y):
        self.prefs = self.prefs.moved(monitor, x, y)
        self.orb.prefs = self.prefs
        self.desktop.save(self.prefs)

    def display_changed(self, *args):
        if self.orb.isVisible():
            self.orb.restore()

    def switch(self):
        mode = Mode.FULL if self.prefs.mode == Mode.ORB else Mode.ORB
        self.prefs = replace(self.prefs, mode=mode)
        self.desktop.save(self.prefs)
        self.settings.reject()
        self.full.canvas.log(
            "Switched to " + ("Full Interface" if mode == Mode.FULL else "Orb Mode")
        )
        self.show_mode()

    def show_mode(self):
        if self.prefs.mode == Mode.ORB:
            self.timer.stop()
            self.full.hide()
            self.orb.restore()
            self.orb.refresh()
            self.orb.show()
            target = self.orb
        else:
            self.orb.hide()
            self.full.show()
            self.desktop.request_sample()
            target = self.full
        target.raise_()
        target.activateWindow()

    def metrics(self, data):
        if self.full.isVisible():
            self.full.canvas.metrics(data)
            self.timer.start(2000)

    def register(self):
        if self.shortcut:
            self.shortcut.stop()
            self.shortcut = None
        key = self.prefs.hotkey
        if key == "Off":
            self.shortcut_status(key, "Shortcut disabled")
        elif not self.session.capabilities.request_overlay:
            self.shortcut_status(key, "Unavailable on this desktop session")
        else:
            self.shortcut_status(key, "Checking shortcut…")
            self.shortcut = GlobalShortcut(
                key,
                lambda: self.hotkey_pressed.emit(key),
                lambda msg: self.hotkey_result.emit(key, msg),
            )

    def shortcut_trigger(self, key):
        if self.prefs.hotkey == key:
            self.switch()

    def shortcut_status(self, key, text):
        if key == self.prefs.hotkey:
            self.settings.shortcut_status.setText(text)
            self.full.canvas.hint.setText(f"{key}   ·   {text}" if key != "Off" else text)

    def unsaved(self):
        text = "Changes are temporary. Check primary-ui.json and folder permissions."
        self.settings.save_status.setText(text)
        self.full.canvas.hint.setText(text)
        self.orb.setToolTip(text)

    def forecast(self, text, active):
        self.session.interaction.cloud = active
        if self.health.snapshot is not None:
            self.health.show_health(self.health.snapshot)
        self.full.canvas.weather(text)
        self.full.canvas.refresh()
        self.orb.refresh()

    def stop(self):
        if self.weather.reply is not None:
            self.settings.clear_weather()
        if self.orb.expanded:
            self.orb.toggle()

    def shutdown(self):
        if self.shortcut:
            self.shortcut.stop()
        self.timer.stop()
        if self.weather.reply is not None:
            self.weather.clear()
        self.desktop.stop()
