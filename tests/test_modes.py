from dataclasses import replace

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel

from matrix.core.appearance import Appearance, Mode
from matrix.core.assistant import Assistant
from matrix.core.events import AssistantChanged, SessionStateChanged
from matrix.core.session import Session, State
from matrix.platform.capabilities import Capabilities, DesktopSession
from matrix.platform.metrics import Metrics
from matrix.providers.profile import Profile
from matrix.ui.bridge import Bridge
from matrix.ui.desktop import DesktopWorker
from matrix.ui.modes import ModeManager


@pytest.fixture
def manager(qtbot, tmp_path):
    session = Session(Capabilities(DesktopSession.UNKNOWN))
    worker = DesktopWorker(tmp_path / "ui.json")
    bridge = Bridge()
    m = ModeManager(session, worker, bridge, Assistant(bridge.events, tmp_path / "ai.json"))
    m.start(Appearance(), {}, True)
    for widget in (m.orb, m.full, m.settings, m.health):
        qtbot.addWidget(widget)
    yield m
    m.shutdown()
    m.deleteLater()


@pytest.mark.parametrize("state", [State.LISTENING, State.THINKING, State.EXECUTING])
def test_switch_mid_turn(manager, state, qtbot):
    turn = manager.session.interaction
    turn.task = "Running"
    turn.transcript = "Session text"
    turn.state = state
    manager.orb.menu.actions()[0].trigger()
    assert manager.full.isVisible() and not manager.orb.isVisible()
    assert manager.full.canvas.core.state == state
    assert not manager.orb.core.timer.isActive()
    manager.diagnostic_state(SessionStateChanged(State.IDLE))
    qtbot.mouseClick(manager.full.canvas.mode_button, Qt.MouseButton.LeftButton)
    assert manager.orb.isVisible() and not manager.full.isVisible()
    assert manager.orb.core.state == state
    assert not manager.full.canvas.core.timer.isActive()
    assert manager.full.canvas.session is manager.orb.session
    assert manager.session.interaction is turn
    assert (turn.task, turn.transcript) == ("Running", "Session text")
    assert manager.desktop.pending.mode == Mode.ORB


def test_settings_and_shortcut(manager, qtbot):
    manager.actions.settings.emit("Interface")
    s = manager.settings
    s.mode.setCurrentIndex(1)
    s.reduced.setChecked(True)
    s.contrast.setChecked(True)
    s.scale.setCurrentText("115%")
    qtbot.mouseClick(s.save_button, Qt.MouseButton.LeftButton)
    assert manager.full.isVisible() and not s.isVisible()
    assert manager.desktop.pending == replace(
        Appearance(), mode=Mode.FULL, reduced_motion=True, high_contrast=True, scale=115
    )
    assert not manager.full.canvas.core.timer.isActive()
    assert "Unavailable" in s.shortcut_status.text()
    manager.hotkey_pressed.emit("wrong")
    assert manager.full.isVisible()
    manager.hotkey_pressed.emit(manager.prefs.hotkey)
    assert manager.orb.isVisible()
    assert not manager.orb.core.timer.isActive()


def test_restore_full_and_missing_data(manager):
    manager.configure(Appearance(mode=Mode.FULL))
    canvas = manager.full.canvas
    titles = {label.text() for label in canvas.findChildren(QLabel)}
    assert {
        "SYSTEM STATUS",
        "QUICK SHORTCUTS",
        "RECENT ACTIVITY",
        "WEATHER & LOCATION",
        "MATRIX ASSISTANT",
        "TASKS & REMINDERS",
    } <= titles
    assert [b.text() for b in canvas.nav] == [
        "Home",
        "Apps",
        "Files",
        "Media",
        "Automation",
        "Settings",
    ]
    assert manager.weather.network is None
    manager.metrics(Metrics(12.3, 45.6, None, False))
    assert [label.text() for label in canvas.readings] == ["12%", "46%", "Unavailable", "Link down"]
    assert list(canvas.graph.history) == [12.3]
    manager.metrics(Metrics())
    assert not canvas.graph.history
    assert all(label.text() == "Unavailable" for label in canvas.readings)
    assert "unavailable" in canvas.weather_label.text()
    assert not manager.full.grab().isNull()


def test_weather_explicit_consent(manager, monkeypatch):
    calls = []
    monkeypatch.setattr(manager.weather, "request", lambda *args: calls.append(args))
    s = manager.settings
    manager.actions.settings.emit("Privacy")
    assert not s.send.isEnabled()
    s.latitude.setValue(12.3)
    s.longitude.setValue(32.1)
    assert not s.send.isEnabled()
    s.consent.setChecked(True)
    assert not s.send.isEnabled()
    s.reflect(AssistantChanged(profile=Profile(cloud=True)))
    assert s.send.isEnabled()
    s.send.click()
    assert calls == [(12.3, 32.1)]
    assert not s.consent.isChecked()
    manager.forecast("Requesting forecast…", True)
    assert manager.session.interaction.cloud
    s.clear_weather()
    assert not manager.session.interaction.cloud
    assert "unavailable" in manager.full.canvas.weather_label.text()


def test_header_hit_target_after_resize(manager, qtbot):
    manager.switch()
    window = manager.full
    window.resize(1040, 660)
    button = window.canvas.mode_button
    center = window.mapFromScene(button.geometry().center().toPointF())
    qtbot.mouseClick(window.viewport(), Qt.MouseButton.LeftButton, pos=center)
    assert manager.orb.isVisible()


def test_continuous_motion_through_tokens_and_switch(manager, qtbot):
    m = manager
    orb = m.orb.core
    canvas = m.full.canvas.core
    assert orb.motion is canvas.motion
    m.assistant_update(AssistantChanged(operation="chat", busy=True))
    assert orb.state == State.THINKING
    qtbot.waitUntil(lambda: orb.motion.phase > 0)
    m.assistant_update(AssistantChanged(operation="chat", answer="First", busy=True))
    assert orb.state == State.EXECUTING and orb.motion.level == 0
    timer_id = orb.timer.timerId()
    phase = orb.motion.phase
    for _ in range(10):
        m.assistant_update(AssistantChanged(operation="chat", answer="Next", busy=True))
        assert orb.timer.timerId() == timer_id
    m.switch()
    assert canvas.motion.phase == phase
    assert not orb.timer.isActive() and canvas.timer.isActive()
    m.assistant_update(AssistantChanged(operation="chat", answer="Done"))
    assert canvas.state == State.IDLE
    assert canvas.motion.phase == phase
    assert not orb.timer.isActive()


def test_core_stays_centered_on_zoom_scroll_and_transcript(manager, qtbot):
    manager.configure(Appearance(mode=Mode.FULL, scale=130))
    window = manager.full
    canvas = window.canvas
    window.resize(980, 650)
    window.horizontalScrollBar().setValue(135)
    window.verticalScrollBar().setValue(25)
    qtbot.waitUntil(
        lambda: canvas.core.geometry() == window.mapFromScene(window.core_rect).boundingRect()
    )
    before = canvas.core.geometry()
    canvas.console_button.click()
    assert canvas.console.isVisible() and not canvas.greeting.isVisible()
    assert canvas.core.geometry() == before
    assert not before.intersects(
        window.mapFromScene(canvas.console.geometry().toRectF()).boundingRect()
    )
    canvas.console_button.click()
    assert not canvas.console.isVisible() and canvas.greeting.isVisible()


def test_connection_test_and_privacy_blocked_are_distinct(manager):
    from matrix.providers.base import Status

    profile = Profile()
    account = replace(profile.get(), stored=True, last=Status.UNVERIFIED)
    manager.assistant_update(AssistantChanged(operation="test", busy=True))
    assert manager.orb.core.state == State.EXECUTING
    manager.assistant_update(AssistantChanged(operation="chat", profile=profile.update(account)))
    assert manager.orb.core.state == State.BLOCKED
    assert not manager.session.interaction.cloud
    manager.assistant_update(AssistantChanged(operation="chat", busy=True, local=True))
    assert manager.orb.core.state == State.THINKING


def test_voice_settings_and_amplitude_survive_switch(qtbot, tmp_path):
    from matrix.audio.controller import VoiceController
    from matrix.audio.events import AudioLevel, VoiceChanged, VoiceEvent

    session = Session(Capabilities(DesktopSession.UNKNOWN))
    bridge = Bridge()
    voice = VoiceController(bridge.events, tmp_path / "voice.json")
    ai = Assistant(bridge.events, tmp_path / "ai.json", voice=voice)
    manager = ModeManager(session, DesktopWorker(tmp_path / "ui.json"), bridge, ai)
    manager.start(Appearance(), {}, True)
    for w in (manager.orb, manager.full, manager.settings, manager.health):
        qtbot.addWidget(w)
    voice.start()
    try:
        manager.open_settings("Voice")
        panel = manager.settings.voice
        qtbot.waitUntil(panel.isEnabled)
        assert not panel.enabled.isChecked()
        panel.enabled.click()
        qtbot.waitUntil(lambda: voice.profile.enabled)
        panel.engine.setCurrentIndex(1)
        qtbot.waitUntil(panel.speaker.isEnabled)
        assert voice.profile.engine == "kokoro"
        manager.settings.reject()
        bridge.events.publish(VoiceChanged(VoiceEvent.STARTED, voice.profile))
        bridge.events.publish(AudioLevel(0.74))
        qtbot.waitUntil(lambda: session.interaction.audio_level == 0.74)
        assert manager.orb.waveform[-1] == 0.74
        manager.switch()
        assert manager.full.canvas.core.motion.input_level == 0.74
        manager.assistant_update(AssistantChanged(operation="chat", answer="Reply", busy=True))
        assert session.interaction.state == State.SPEAKING
        bridge.events.publish(VoiceChanged(VoiceEvent.PAUSED, voice.profile))
        qtbot.waitUntil(lambda: session.interaction.state == State.EXECUTING)
        assert panel.pause.text() == "Resume" and session.interaction.audio_level == 0
        bridge.events.publish(VoiceChanged(VoiceEvent.ENDED, voice.profile))
        manager.assistant_update(AssistantChanged(operation="chat", answer="Reply"))
        qtbot.waitUntil(lambda: session.interaction.state == State.IDLE)
    finally:
        voice.close()
        assert voice.join()
        manager.shutdown()
        manager.deleteLater()


def test_microphone_status_and_level_across_modes(qtbot, tmp_path):
    from types import SimpleNamespace

    from matrix.audio.input_events import InputMode, InputProfile, MicChanged, MicLevel, MicState

    session = Session(Capabilities(DesktopSession.UNKNOWN))
    bridge = Bridge()
    requests = []
    microphone = SimpleNamespace(
        configure=requests.append,
        press=lambda: requests.append("press"),
        release=lambda: requests.append("release"),
        stop=lambda: True,
    )
    ai = Assistant(bridge.events, tmp_path / "ai.json")
    manager = ModeManager(
        session, DesktopWorker(tmp_path / "ui.json"), bridge, ai, microphone=microphone
    )
    manager.start(Appearance(), {}, True)
    for w in (manager.orb, manager.full, manager.settings, manager.health):
        qtbot.addWidget(w)
    try:
        manager.open_settings("Microphone")
        assert manager.settings.voice_tabs.currentWidget() == manager.settings.mic
        profile = InputProfile(InputMode.WAKE)
        bridge.events.publish(MicChanged(profile, MicState.WAKE, True))
        qtbot.waitUntil(lambda: manager.session.interaction.mic_active)
        assert "Microphone on" in manager.orb.details.text()
        assert manager.orb.mute.isEnabled()
        bridge.events.publish(MicChanged(profile, MicState.LISTENING, True))
        bridge.events.publish(MicLevel(0.6))
        qtbot.waitUntil(lambda: manager.session.interaction.audio_level == 0.6)
        assert session.interaction.state == State.LISTENING
        manager.switch()
        assert manager.full.canvas.core.motion.input_level == 0.6
        assert "Mic on" in manager.full.canvas.indicators.text()
        manager.actions.mute.emit()
        assert requests[-1].mode == InputMode.OFF
        bridge.events.publish(MicChanged())
        qtbot.waitUntil(lambda: not session.interaction.mic_active)
        assert "Mic off" in manager.full.canvas.indicators.text()
    finally:
        manager.shutdown()
        manager.deleteLater()
