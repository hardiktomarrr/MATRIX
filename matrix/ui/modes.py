"""Qt main-thread coordinator. Switching views never restarts any session service."""

from dataclasses import replace

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication

from matrix.audio.events import VoiceChanged, VoiceEvent
from matrix.audio.input_events import InputMode, MicChanged, MicState
from matrix.core.appearance import Mode
from matrix.core.events import AssistantChanged
from matrix.core.session import State
from matrix.platform.hotkey import GlobalShortcut
from matrix.providers.base import Status
from matrix.tools.contracts import Outcome
from matrix.ui.actions import Actions
from matrix.ui.diagnostics import HealthOverlay
from matrix.ui.full.window import FullWindow
from matrix.ui.orb.window import Orb
from matrix.ui.settings.panel import Settings
from matrix.ui.weather import Weather


class ModeManager(QObject):
    hotkey_result = pyqtSignal(str, str)
    hotkey_pressed = pyqtSignal(str)

    def __init__(self, session, desktop, bridge, assistant, *, microphone=None):
        super().__init__()
        self.session, self.desktop = session, desktop
        self.actions = Actions()
        self.weather = Weather()
        self.assistant = assistant
        self.microphone = microphone
        self.mic = MicChanged()
        self.ai = AssistantChanged()
        self.speech = VoiceChanged()
        bridge.voice_changed.connect(self.voice_update)
        bridge.audio_level.connect(self.audio_level)
        bridge.mic_changed.connect(self.mic_update)
        bridge.mic_level.connect(self.mic_level)
        bridge.voice_mode_requested.connect(self.voice_switch, Qt.ConnectionType.QueuedConnection)
        self.weather_active = False
        self.settings = Settings(self.actions, self.weather, assistant, microphone)
        bridge.assistant_changed.connect(self.assistant_update)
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
        self.actions.command.connect(self.command)
        self.actions.confirmation.connect(assistant.resolve_confirmation)
        self.actions.talk_pressed.connect(self.talk)
        self.actions.talk_released.connect(self.release_talk)
        self.actions.mute.connect(self.mute)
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
        self.full = FullWindow(self.session, self.actions, apps, motion=self.orb.core.motion)
        for composer in (self.orb.composer, self.full.canvas.composer):
            composer.requested.connect(lambda c=composer: self.ask(c))
        self.orb.apply(prefs)
        self.full.apply(prefs)
        self.show_mode()
        self.register()
        if self.ai.operation or self.assistant.voice or self.microphone:
            self.render_ai()
        if not writable:
            self.unsaved()

    def ask(self, composer):
        text = composer.input.text().strip()
        if not text or self.ai.busy:
            return
        if self.command(text):
            composer.input.clear()

    def command(self, text):
        if self.microphone:
            self.microphone.stop()
        if self.assistant.submit("chat", prompt=text):
            self.full.canvas.show_console()
            return True
        else:
            self.full.canvas.message.setText("AI busy or unavailable. Check Settings.")
            self.orb.details.setText("AI busy or unavailable. Check Settings.")
            return False

    def voice_switch(self, mode):
        if self.full and self.prefs.mode != mode:
            self.switch()

    def talk(self):
        if not self.microphone or self.mic.profile.mode == InputMode.OFF:
            self.open_settings("Microphone")
            return
        self.microphone.press()

    def release_talk(self):
        if self.microphone:
            self.microphone.release()

    def mute(self):
        if self.microphone:
            self.microphone.configure(replace(self.mic.profile, mode=InputMode.OFF))

    def mic_update(self, event):
        self.mic = event
        self.settings.mic.reflect(event)
        if not self.speech.playing:
            self.session.interaction.audio_level = 0.0
        if self.full:
            self.render_ai()

    def mic_level(self, event):
        if self.full and self.mic.active and self.mic.state == MicState.LISTENING:
            turn = self.session.interaction
            if turn.state == State.LISTENING:
                turn.audio_level = event.level
                self.orb.core.motion.target(turn.state, self.prefs.reduced_motion, event.level)
                if not self.prefs.reduced_motion:
                    self.orb.refresh_level()

    def voice_update(self, event):
        self.speech = event
        self.settings.voice.reflect(event)
        self.session.interaction.audio_level = 0.0
        if self.full:
            self.render_ai()

    def audio_level(self, event):
        if self.full and self.speech.playing:
            turn = self.session.interaction
            turn.audio_level = event.level
            self.orb.core.motion.target(turn.state, self.prefs.reduced_motion, event.level)
            if not self.prefs.reduced_motion:
                self.orb.refresh_level()

    def assistant_update(self, view):
        previous = self.ai
        self.ai = view
        self.settings.reflect(view)
        if self.full:
            self.render_ai()
            if view.operation == "action" and (
                previous.operation != "action" or view.action_id != previous.action_id
            ):
                self.full.canvas.show_console()
            if view.action_outcome and (
                not previous.action_outcome or view.action_id != previous.action_id
            ):
                self.full.canvas.log(
                    view.action_outcome.value.capitalize() + " · " + view.action[:70]
                )
            if view.confirmation and not previous.confirmation:
                self.settings.reject()

    def render_ai(self):
        view = self.ai
        interaction = self.session.interaction
        interaction.provider_status = view.status.value
        interaction.transcript = view.transcript
        interaction.busy = view.busy
        interaction.cloud = view.cloud_active or self.weather_active
        interaction.notice = view.notice
        interaction.preview = view.answer
        interaction.confirmation = view.confirmation
        interaction.state = State.IDLE
        interaction.task = ""
        if view.busy and view.operation == "chat":
            # A text delta indicates processing, never playback or microphone activity.
            interaction.state = State.EXECUTING if view.answer else State.THINKING
            interaction.task = "Receiving response" if view.answer else "Thinking…"
            if view.local:
                interaction.task += " · Local Ollama"
        elif view.busy and view.operation == "test":
            interaction.state = State.EXECUTING
            interaction.task = "Testing connection…"
        elif view.operation == "action":
            if view.confirmation:
                interaction.state = State.CONFIRMING
                interaction.task = "Confirmation required"
            elif view.busy:
                interaction.state = State.EXECUTING
                interaction.task = view.action
            elif view.action_outcome in (Outcome.FAILED, Outcome.BLOCKED):
                interaction.state = State.ERROR
        elif not view.busy and not view.local:
            if view.status == Status.REJECTED or (
                view.operation in ("chat", "test")
                and view.status
                in (
                    Status.OFFLINE,
                    Status.UNAVAILABLE,
                    Status.INVALID,
                    Status.LIMITED,
                    Status.MODEL,
                )
            ):
                interaction.state = State.ERROR
            elif view.operation == "chat" and view.status == Status.BLOCKED:
                interaction.state = State.BLOCKED
        if self.assistant.voice:
            if self.speech.profile.enabled:
                interaction.speech_status = "Speech on"
            elif self.mic.profile.mode != InputMode.OFF:
                interaction.speech_status = "Voice replies on"
            else:
                interaction.speech_status = "Speech off"
            if self.speech.playing:
                interaction.state = State.SPEAKING
                interaction.speech_status = "Speaking"
                interaction.task = "Speaking locally"
            elif self.speech.kind == VoiceEvent.PAUSED:
                interaction.task = "Speech paused"
            elif self.speech.kind == VoiceEvent.PREPARING:
                interaction.task = "Preparing local speech…"
            elif self.speech.notice and not view.busy:
                interaction.task = self.speech.notice
        if self.microphone:
            interaction.mic_enabled = self.mic.profile.mode != InputMode.OFF
            interaction.mic_ptt = self.mic.profile.mode == InputMode.PTT
            interaction.mic_active = self.mic.active
            interaction.mic_status = (
                "on"
                if self.mic.active
                else "ready"
                if interaction.mic_enabled and self.mic.state != MicState.ERROR
                else "off"
            )
            if not view.busy and not self.speech.playing:
                if self.mic.state == MicState.LISTENING and self.mic.active:
                    interaction.state = State.LISTENING
                    interaction.task = "Listening locally…"
                elif self.mic.state == MicState.DECODING:
                    interaction.state = State.THINKING
                    interaction.task = "Recognising speech locally…"
                elif self.mic.state == MicState.WAKE:
                    interaction.task = "Say Hey MATRIX"
                elif self.mic.state in (MicState.LOADING, MicState.ERROR):
                    interaction.task = self.mic.notice or "Preparing local microphone…"
                elif self.mic.notice:
                    interaction.task = self.mic.notice
        if view.operation != "chat" or not interaction.preview:
            interaction.preview = view.notice or ("Working…" if view.busy else "")
        if view.operation == "chat" and view.local and view.answer:
            interaction.preview = "Ollama · " + view.answer
        if not interaction.preview:
            interaction.preview = (
                "No AI provider connected · Open AI settings"
                if view.status == Status.MISSING
                else view.profile.active.value + " · " + view.status.value
            )
        if self.mic.state == MicState.WAKE and not view.busy and not self.speech.playing:
            interaction.preview = "Say Hey MATRIX"
        elif self.mic.state == MicState.LISTENING and self.mic.active and not view.busy:
            interaction.preview = "Listening locally…"
        if view.confirmation:
            interaction.state = State.CONFIRMING
            interaction.task = "Confirmation required"
        if self.health.snapshot is not None and self.health.isVisible():
            self.health.show_health(self.health.snapshot)
        self.full.canvas.refresh()
        self.orb.refresh()

    def inspect(self):
        if self.health.snapshot is not None:
            self.health.show_health(self.health.snapshot)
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
        self.weather_active = active
        self.session.interaction.cloud = active or self.ai.cloud_active
        if self.health.snapshot is not None:
            self.health.show_health(self.health.snapshot)
        self.full.canvas.weather(text)
        self.full.canvas.refresh()
        self.orb.refresh()

    def stop(self):
        if self.weather.reply is not None:
            self.settings.clear_weather()
        listening = self.microphone.stop() if self.microphone else False
        if self.ai.busy or self.assistant.occupied():
            self.assistant.interrupt()
        elif self.assistant.voice and self.assistant.voice.stop():
            return
        elif self.orb.expanded and not listening:
            self.orb.toggle()

    def shutdown(self):
        if self.shortcut:
            self.shortcut.stop()
        self.timer.stop()
        if self.weather.reply is not None:
            self.weather.clear()
        self.desktop.stop()
