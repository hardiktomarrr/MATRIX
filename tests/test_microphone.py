"""Exercise mic permission, capture lifetimes and admission without recording a user."""

from collections import deque
from queue import Empty, Queue
from threading import Event
from types import SimpleNamespace

import pytest

from matrix.audio.input_controller import InputController
from matrix.audio.input_events import InputMode, InputProfile, MicChanged, MicLevel, MicState
from matrix.core.events import EventBus

np = pytest.importorskip("numpy")


class AudioSource:
    def __init__(self):
        self.samples = Queue()
        self.open = 0
        self.closed = 0
        self.capture = False

    def __call__(self):
        return self

    def __enter__(self):
        self.open += 1
        self.capture = True
        return self

    def __exit__(self, *exc):
        self.closed += 1
        self.capture = False

    def read(self):
        try:
            return np.full(512, self.samples.get(timeout=0.01), dtype=np.float32)
        except Empty:
            return None

    def give(self, value):
        self.samples.put(value)


class Models:
    def __init__(self):
        self.results = deque()
        self.calls = 0
        self.block = Event()
        self.block.set()
        self.interrupt = False

    def start_wake(self, *, interrupt=False):
        self.interrupt = interrupt

    def wake(self, samples):
        return samples[0] == (3 if self.interrupt else 1)

    def reset(self):
        pass

    def discard(self):
        pass

    def activity(self, samples):
        return bool(samples[0]), [samples] if samples[0] == 2 else []

    def speech_active(self):
        return True

    def finish(self):
        return []

    def transcribe(self, segments):
        self.calls += 1
        self.block.wait(3)
        return self.results.popleft() if segments else ""


@pytest.fixture
def runtime(tmp_path, qtbot, monkeypatch):
    import matrix.audio.input_controller as module

    monkeypatch.setattr(module, "ECHO_SETTLE_S", 0.01)
    source, models, busy = AudioSource(), Models(), Event()
    submissions, events, interruptions = [], [], []

    def submit(text, follow):
        assert not source.capture
        submissions.append((text, follow))
        busy.set()
        return True

    def stop():
        interruptions.append(True)
        busy.clear()

    controller = InputController(
        SimpleNamespace(publish=events.append),
        tmp_path / "microphone.json",
        submit,
        busy.is_set,
        stop,
        models=lambda: models,
        microphone=source,
    )
    controller.start()
    qtbot.waitUntil(lambda: controller.ready)
    yield SimpleNamespace(
        c=controller,
        source=source,
        model=models,
        busy=busy,
        sent=submissions,
        events=events,
        interrupted=interruptions,
    )
    models.block.set()
    controller.close()
    assert controller.join()


def wait(qtbot, runtime, state):
    qtbot.waitUntil(lambda: runtime.c.view.state == state)


def test_disabled_manual_and_mute(runtime, qtbot):
    r = runtime
    assert not r.c.press()
    assert r.source.open == 0
    r.c.configure(InputProfile(InputMode.MANUAL))
    wait(qtbot, r, MicState.READY)
    assert r.source.open == 0
    r.model.results.append("Hello Matrix")
    assert r.c.press()
    wait(qtbot, r, MicState.LISTENING)
    r.source.give(2)
    qtbot.waitUntil(lambda: r.sent == [("Hello Matrix", False)])
    assert r.source.open == r.source.closed
    r.c.configure(InputProfile())
    wait(qtbot, r, MicState.OFF)
    assert not r.c.view.active
    assert '"mode": "Off"' in r.c.path.read_text()
    assert all("Hello Matrix" not in repr(e) for e in r.events)


def test_wake_gate_and_follow_up(runtime, qtbot):
    r = runtime
    r.c.configure(InputProfile(InputMode.WAKE))
    wait(qtbot, r, MicState.WAKE)
    r.source.give(2)
    qtbot.wait(30)
    assert r.model.calls == 0
    r.model.results.extend(["A-matrix, what time is it?", "What about tomorrow?"])
    r.source.give(1)
    wait(qtbot, r, MicState.LISTENING)
    r.source.give(2)
    qtbot.waitUntil(lambda: len(r.sent) == 1)
    assert r.sent == [("what time is it?", False)]
    wait(qtbot, r, MicState.WAITING)
    assert not r.source.capture
    r.busy.clear()
    wait(qtbot, r, MicState.LISTENING)
    r.source.give(2)
    qtbot.waitUntil(lambda: len(r.sent) == 2)
    assert r.sent[-1] == ("What about tomorrow?", True)
    r.c.stop()
    r.busy.clear()
    wait(qtbot, r, MicState.WAKE)


def test_wake_only_then_command_and_local_stop(runtime, qtbot):
    r = runtime
    r.c.configure(InputProfile(InputMode.WAKE, False))
    wait(qtbot, r, MicState.WAKE)
    r.model.results.extend(["Hey Matrix.", "Stop."])
    r.source.give(1)
    wait(qtbot, r, MicState.LISTENING)
    r.source.give(2)
    qtbot.waitUntil(lambda: r.source.open == 2 and r.c.view.state == MicState.LISTENING)
    assert not r.sent
    r.source.give(2)
    qtbot.waitUntil(lambda: bool(r.interrupted))
    assert not r.sent


def test_ptt_waits_for_release_and_cancels_stale_decode(runtime, qtbot):
    r = runtime
    r.c.configure(InputProfile(InputMode.PTT))
    wait(qtbot, r, MicState.READY)
    assert r.c.press()
    wait(qtbot, r, MicState.LISTENING)
    r.model.results.append("captured")
    r.source.give(2)
    qtbot.waitUntil(lambda: any(isinstance(e, MicLevel) for e in r.events))
    assert not r.sent
    r.model.block.clear()
    r.c.release()
    wait(qtbot, r, MicState.DECODING)
    assert not r.source.capture
    r.c.configure(InputProfile())
    r.model.block.set()
    wait(qtbot, r, MicState.OFF)
    assert not r.sent


def test_opt_in_interrupt_only_during_busy(runtime, qtbot):
    r = runtime
    r.c.configure(InputProfile(InputMode.WAKE, spoken_interrupt=True))
    wait(qtbot, r, MicState.WAKE)
    r.model.results.append("Hey Matrix, hello.")
    r.source.give(1)
    wait(qtbot, r, MicState.LISTENING)
    r.source.give(2)
    qtbot.waitUntil(lambda: len(r.sent) == 1)
    wait(qtbot, r, MicState.INTERRUPT)
    r.source.give(1)
    qtbot.wait(20)
    assert not r.interrupted
    r.source.give(3)
    qtbot.waitUntil(lambda: bool(r.interrupted))
    wait(qtbot, r, MicState.WAKE)
    assert r.model.calls == 1 and len(r.sent) == 1


def test_event_coalescing():
    bus = EventBus(lambda: None)
    bus.publish(MicLevel(0.8))
    bus.publish(MicChanged())
    assert bus.drain() == (MicChanged(),)


def test_spoken_mode_switch_is_local(runtime, qtbot):
    from matrix.core.appearance import Mode

    r = runtime
    switched = []
    r.c.switch_mode = switched.append
    r.c.configure(InputProfile(InputMode.MANUAL))
    wait(qtbot, r, MicState.READY)
    r.model.results.append("Switch to full interface.")
    r.c.press()
    wait(qtbot, r, MicState.LISTENING)
    r.source.give(2)
    qtbot.waitUntil(lambda: switched == [Mode.FULL])
    assert not r.sent


def test_wake_after_preceding_speech_drops_old_segment(runtime, qtbot):
    r = runtime
    r.c.configure(InputProfile(InputMode.WAKE, False))
    wait(qtbot, r, MicState.WAKE)
    r.source.give(2)
    r.model.results.append("Hey Matrix, a new question.")
    r.source.give(1)
    wait(qtbot, r, MicState.LISTENING)
    qtbot.wait(30)
    assert not r.sent
    r.source.give(2)
    qtbot.waitUntil(lambda: r.sent == [("a new question.", False)])
