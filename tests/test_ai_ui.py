import asyncio
import io
import json
import secrets
from dataclasses import asdict
from threading import Event

import httpx
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLineEdit

from matrix.core.appearance import Appearance
from matrix.core.orchestrator import Orchestrator
from matrix.core.session import Session, State
from matrix.platform.capabilities import Capabilities, DesktopSession
from matrix.providers.base import Status
from matrix.providers.registry import Registry
from matrix.security.redaction import diagnostic_logger
from matrix.ui.bridge import Bridge
from matrix.ui.desktop import DesktopWorker
from matrix.ui.modes import ModeManager


@pytest.fixture
def live_ui(qtbot, tmp_path):
    session = Session(Capabilities(DesktopSession.UNKNOWN))
    bridge = Bridge()
    worker = DesktopWorker(tmp_path / "ui.json")
    output = io.StringIO()
    runner = Orchestrator(
        session, bridge.events, tmp_path / "primary.json", diagnostic_logger(session.id, output)
    )
    keys = {}

    async def vault(opt, action, value=""):
        if action == "save":
            keys[opt.provider] = value
        elif action == "remove":
            keys.pop(opt.provider)
        else:
            return keys.get(opt.provider)

    runner.assistant.vault = vault
    manager = ModeManager(session, worker, bridge, runner.assistant)
    manager.start(Appearance(), True)
    for widget in (manager.orb, manager.full, manager.settings, manager.health):
        qtbot.addWidget(widget)
    snapshots = []
    bridge.assistant_changed.connect(snapshots.append)
    runner.start()
    try:
        qtbot.waitUntil(lambda: manager.ai.operation == "ready")
        manager.open_settings("AI Provider")
        yield manager, keys, output, snapshots
    finally:
        manager.shutdown()
        runner.stop()
        assert runner.join()
        manager.deleteLater()


def test_mask_consent_and_local_fields(live_ui, qtbot):
    m, keys, _, _ = live_ui
    form = m.settings.ai
    events = []
    form.key.textChanged.connect(events.append)
    form.key.setText(secrets.token_urlsafe())
    assert not events
    assert form.key.echoMode() == QLineEdit.EchoMode.Password
    qtbot.mousePress(form.show_key, Qt.MouseButton.LeftButton)
    assert form.key.echoMode() == QLineEdit.EchoMode.Normal
    qtbot.mouseRelease(form.show_key, Qt.MouseButton.LeftButton)
    assert form.key.echoMode() == QLineEdit.EchoMode.Password
    form.test.click()
    assert "Acknowledge" in form.result.text()
    form.ack.setChecked(True)
    form.test.click()
    assert "Enable cloud" in form.result.text()
    assert not keys
    form.provider.setCurrentIndex(1)
    assert form.endpoint.isVisible() and not form.key.text()
    form.provider.setCurrentIndex(2)
    assert not form.endpoint.isVisible() and not form.key.isVisible()
    assert not form.ack.isVisible()


def test_real_orchestrator_mock_wire(live_ui, qtbot, tmp_path):
    m, keys, output, snapshots = live_ui
    marker = secrets.token_urlsafe()
    release = Event()
    calls = []

    def packet(s, final=False):
        candidate = {"content": {"parts": [{"text": s}]}}
        if final:
            candidate["finishReason"] = "STOP"
        return ("data: " + json.dumps({"candidates": [candidate]}) + "\n\n").encode()

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield packet("first ")
            assert await asyncio.to_thread(release.wait, 3)
            yield packet("<b>last</b>", True)

    def transport(request):
        if request.url.host == "127.0.0.1":
            return httpx.Response(503)
        assert request.headers["x-goog-api-key"] == marker
        calls.append(request.content)
        if len(calls) == 1:
            return httpx.Response(200, content=packet("probe", True))
        if len(calls) == 2:
            return httpx.Response(200, stream=Stream())
        return httpx.Response(401, content=marker.encode())

    m.assistant.registry = Registry(httpx.MockTransport(transport))
    m.settings.cloud.click()
    qtbot.waitUntil(lambda: m.ai.profile.cloud and not m.ai.busy)
    form = m.settings.ai
    form.key.setText(marker)
    form.ack.setChecked(True)
    form.test.click()
    qtbot.waitUntil(lambda: m.ai.status == Status.CONNECTED and not m.ai.busy)
    assert form.key.placeholderText().endswith(marker[-4:]) and not form.key.text()
    assert not m.ai.transcript and keys
    m.settings.reject()
    m.orb.toggle()
    qtbot.keyClicks(m.orb.composer.input, "a question")
    qtbot.keyClick(m.orb.composer.input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: "first " in m.orb.console.toPlainText())
    assert m.ai.busy and m.session.interaction.cloud
    assert m.orb.core.state == State.EXECUTING
    m.switch()
    assert m.full.console.isVisible()
    assert m.full.core.state == State.EXECUTING
    assert "first " in m.full.console.toPlainText()
    release.set()
    qtbot.waitUntil(lambda: not m.ai.busy)
    assert m.ai.answer == "first <b>last</b>"
    assert m.full.core.state == State.IDLE
    m.switch()
    assert m.orb.console.toPlainText() == m.full.console.toPlainText()
    m.switch()
    assert not m.session.interaction.cloud
    for prompt in ("second", "third"):
        m.full.composer.input.setText(prompt)
        m.full.composer.send.click()
        qtbot.waitUntil(lambda prompt=prompt: prompt in m.ai.transcript and not m.ai.busy)
        assert m.ai.status == Status.REJECTED
        assert m.full.core.state == State.ERROR
        assert m.full.provider.text() == "Key rejected"
    assert len(calls) == 3
    assert b"a question" not in calls[2]
    m.open_settings("AI Provider")
    form.remove.click()
    qtbot.waitUntil(lambda: m.ai.status == Status.MISSING and not m.ai.busy)
    assert not keys
    assert marker not in output.getvalue()
    assert all(marker not in str(asdict(item)) for item in snapshots)
    assert all(marker.encode() not in p.read_bytes() for p in tmp_path.iterdir())


def test_confirmations_and_results_follow_both_views(live_ui, qtbot, tmp_path):
    from matrix.tools.contracts import Outcome
    from matrix.tools.files import Files

    m, _, _, _ = live_ui
    home = tmp_path / "home"
    home.mkdir()
    (home / "Downloads").mkdir()
    target = home / "Downloads" / "sample"
    target.write_text("disposable")
    m.assistant.tools.files = Files(home, home / ".data")
    m.settings.reject()
    assert not m.orb.expanded
    assert m.assistant.submit("chat", prompt="Delete my Downloads folder.", spoken=True)
    qtbot.waitUntil(lambda: m.ai.confirmation is not None)
    assert target.exists() and m.orb.expanded
    assert m.orb.confirmation.isVisible()
    assert "all contents" in m.orb.confirmation.plan.toPlainText()
    m.switch()
    assert m.full.confirmation.isVisible()
    m.full.confirmation.cancel.click()
    qtbot.waitUntil(lambda: not m.ai.busy)
    assert target.exists() and m.ai.action_outcome == Outcome.CANCELLED
    assert not m.full.confirmation.isVisible()
    m.full.composer.input.setText("Delete my Downloads folder.")
    m.full.composer.send.click()
    qtbot.waitUntil(lambda: m.ai.confirmation is not None)
    m.switch()
    assert m.orb.confirmation.isVisible() and target.exists()
    m.orb.confirmation.confirm.click()
    qtbot.waitUntil(lambda: not m.ai.busy)
    assert m.ai.action_outcome == Outcome.SUCCEEDED and not target.exists()
    assert m.ai.undo_available and not m.orb.confirmation.isVisible()
    assert "Moved" in m.orb.console.toPlainText()
    assert m.assistant.submit("chat", prompt="Undo last deletion")
    qtbot.waitUntil(lambda: not m.ai.busy and target.exists())
    assert not m.ai.undo_available and m.ai.action_outcome == Outcome.SUCCEEDED


@pytest.mark.parametrize("edit_in_orb", [False, True])
def test_youtube_voice_command_can_be_corrected_before_browser_handoff(live_ui, qtbot, edit_in_orb):
    from matrix.tools.contracts import Outcome

    m, _, _, _ = live_ui
    launches = []

    async def open_url(*args):
        launches.append(args)

    def unexpected_model_request(_):
        pytest.fail("A direct spoken YouTube command should stay local until browser confirmation")

    m.assistant.registry = Registry(httpx.MockTransport(unexpected_model_request))
    m.assistant.tools.desktop.run = open_url
    m.settings.reject()
    m.switch()

    m.full.composer.input.setText("Open YouTube.")
    m.full.composer.send.click()
    qtbot.waitUntil(lambda: m.full.confirmation.isVisible())
    assert not launches
    m.full.confirmation.confirm.click()
    qtbot.waitUntil(lambda: not m.ai.busy)
    assert launches == [("gio", "open", "https://www.youtube.com/")]

    spoken = "A matrix open YouTube and play optic monkeys."
    assert m.assistant.submit("chat", prompt=spoken, spoken=True, follow=True)
    qtbot.waitUntil(lambda: m.full.confirmation.isVisible())
    assert spoken in m.ai.transcript
    assert "optic monkeys" in m.full.confirmation.plan.toPlainText()
    assert len(launches) == 1

    if edit_in_orb:
        m.switch()
    surface = m.orb if edit_in_orb else m.full
    assert surface.confirmation.isVisible()
    surface.confirmation.edit.click()
    qtbot.waitUntil(lambda: not m.ai.busy and not surface.confirmation.isVisible())
    assert surface.composer.input.selectedText() == "optic monkeys"
    assert len(launches) == 1
    qtbot.keyClicks(surface.composer.input, "Arctic Monkeys")
    qtbot.keyClick(surface.composer.input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: surface.confirmation.isVisible())
    assert "Arctic Monkeys" in surface.confirmation.plan.toPlainText()
    if edit_in_orb:
        m.switch()
    m.full.confirmation.confirm.click()
    qtbot.waitUntil(lambda: not m.ai.busy)
    assert launches[-1] == (
        "gio",
        "open",
        "https://www.youtube.com/results?search_query=Arctic+Monkeys",
    )
    assert m.ai.action_outcome == Outcome.UNVERIFIED
    assert "Choose a result to play" in m.full.console.toPlainText()


def test_bus_search_by_voice_can_be_corrected_before_browser_handoff(live_ui, qtbot):
    m, _, _, _ = live_ui
    launches = []

    async def open_url(*args):
        launches.append(args)

    def unexpected_model_request(_):
        pytest.fail("A bus search should stay local")

    m.assistant.registry = Registry(httpx.MockTransport(unexpected_model_request))
    m.assistant.tools.desktop.run = open_url
    m.settings.reject()
    m.switch()

    spoken = "Hey matrix, find buses from delhi to jaipur tomorrow."
    assert m.assistant.submit("chat", prompt=spoken, spoken=True)
    qtbot.waitUntil(lambda: m.full.confirmation.isVisible())
    assert "Delhi to Jaipur" in m.full.confirmation.plan.toPlainText()
    assert not launches
    m.full.confirmation.edit.click()
    qtbot.waitUntil(lambda: not m.ai.busy and not m.full.confirmation.isVisible())
    assert m.full.composer.input.selectedText().startswith("Delhi to Jaipur on ")
    qtbot.keyClicks(m.full.composer.input, "Delhi to Agra")
    qtbot.keyClick(m.full.composer.input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: m.full.confirmation.isVisible())
    assert not launches
    m.full.confirmation.confirm.click()
    qtbot.waitUntil(lambda: not m.ai.busy)
    assert launches == [("gio", "open", "https://www.redbus.com/bus-ticket/delhi-to-agra")]
