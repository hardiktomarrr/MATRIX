import io
from threading import Event, current_thread, main_thread

import pytest
from PyQt6.QtCore import QThread

from matrix.core import orchestrator
from matrix.core.events import EventBus, HealthChanged, SessionStateChanged
from matrix.core.session import Session, State
from matrix.platform.capabilities import Capabilities
from matrix.platform.session import DesktopSession
from matrix.security.redaction import diagnostic_logger
from matrix.ui.bridge import Bridge


def test_observations_coalesce_without_losing_latest_snapshot():
    wakes = []
    bus = EventBus(lambda: wakes.append(1))
    bus.publish(SessionStateChanged(State.CHECKING))
    for i in range(10000):
        bus.publish(HealthChanged((("sample", str(i)),)))
    bus.publish(SessionStateChanged(State.IDLE))
    assert wakes == [1]
    assert bus.drain() == (HealthChanged((("sample", "9999"),)), SessionStateChanged(State.IDLE))
    assert bus.drain() == ()
    with pytest.raises(TypeError):
        bus.publish("untyped")


@pytest.fixture
def runtime(qapp, tmp_path):
    bridge = Bridge()
    session = Session(Capabilities(DesktopSession.X11))
    runner = orchestrator.Orchestrator(
        session,
        bridge.events,
        tmp_path / "primary.json",
        diagnostic_logger(session.id, io.StringIO()),
        deadline=0.2,
    )
    yield runner, bridge
    runner.stop()
    assert runner.join()


def test_worker_delivery_and_refresh(runtime, qapp, qtbot, monkeypatch):
    runner, bridge = runtime
    worker_threads, receivers, states = [], [], []

    def observe(*args):
        worker_threads.append(current_thread())
        return (("Camera", "Off"),)

    monkeypatch.setattr(orchestrator, "check_health", observe)
    bridge.health_changed.connect(lambda _: receivers.append(QThread.currentThread()))
    bridge.state_changed.connect(lambda event: states.append(event.state))
    runner.start()
    qtbot.waitUntil(lambda: State.IDLE in states)
    assert runner.refresh()
    qtbot.waitUntil(lambda: states.count(State.IDLE) == 2)
    assert receivers == [qapp.thread()] * 2
    assert len(worker_threads) == 2
    assert all(t != main_thread() and t.name.startswith("matrix-health") for t in worker_threads)


def test_timeout_and_overload(runtime, qtbot, monkeypatch):
    runner, bridge = runtime
    started, release = Event(), Event()
    states = []

    def slow(*args):
        started.set()
        release.wait(2)
        return ()

    monkeypatch.setattr(orchestrator, "check_health", slow)
    bridge.state_changed.connect(lambda event: states.append(event.state))
    runner.start()
    try:
        qtbot.waitUntil(started.is_set)
        assert not any(runner.refresh() for _ in range(1000))
        qtbot.waitUntil(lambda: State.TIMED_OUT in states)
        assert not runner.refresh()
        assert State.IDLE not in states
    finally:
        release.set()
    qtbot.waitUntil(lambda: State.ERROR in states)
    assert State.IDLE not in states
    assert runner.refresh()
    qtbot.waitUntil(lambda: State.IDLE in states)


def test_cancel_during_startup(runtime):
    runner, _ = runtime
    runner.start()
    runner.stop()
    assert not runner.refresh()
