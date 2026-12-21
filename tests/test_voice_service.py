import json
import sys
from threading import Event, get_ident
from types import SimpleNamespace

import pytest

from matrix.audio.controller import MAX_PENDING, VoiceController
from matrix.audio.engines import Speech
from matrix.audio.events import AudioLevel, VoiceChanged, VoiceEvent
from matrix.audio.player import play
from matrix.audio.profile import Phrases, Style, VoiceProfile
from matrix.core.events import EventBus


class Engine:
    def __init__(self):
        self.calls = []
        self.block = Event()
        self.block.set()
        self.closed = 0

    def synthesize(self, profile, text, cancel):
        self.calls.append((text, get_ident()))
        while not self.block.wait(0.01):
            if cancel.is_set():
                raise TimeoutError
        return Speech(b"test", 24000)

    def close(self):
        self.closed += 1


@pytest.fixture
def voice(tmp_path, qtbot):
    events, engine = [], Engine()

    def player(chunk, cancel, paused, emit):
        emit(0.5)
        while not cancel.wait(0.04) and paused.is_set():
            pass

    v = VoiceController(
        SimpleNamespace(publish=events.append), tmp_path / "profile", engine=engine, player=player
    )
    v.start()
    qtbot.waitUntil(lambda: v.ready)
    yield v, events, engine
    v.close()
    assert v.join()


def test_profile_and_stream_boundaries():
    parts = Phrases()
    assert list(parts.push("Hello M.A.T.R.I.X.")) == []
    assert list(parts.push(" Use `code`. \n``")) == ["Hello Matrix.", "Use."]
    assert list(parts.push("`py\nsecret\n```\nCPU", final=True)) == ["C P U"]
    assert list(Phrases().push("x" * 1000 + " Done.", final=True)) == ["Done."]
    assert list(Phrases().push("Bearer " + "x" * 32, final=True)) == []
    assert VoiceProfile(style=Style.THINKING).speed < VoiceProfile().speed
    assert VoiceProfile(style=Style.ALERT).pause < VoiceProfile().pause
    with pytest.raises(ValueError):
        VoiceProfile(rate=float("nan"))
    with pytest.raises(ValueError):
        VoiceProfile(enabled=1)


def test_off_by_default_and_replay_only_new_phrases(voice, qtbot):
    v, events, engine = voice
    assert v.begin() is None
    v.configure(VoiceProfile(enabled=True))
    turn = v.begin()
    v.feed(turn, "One. Two")
    qtbot.waitUntil(lambda: len(engine.calls) == 1)
    v.feed(turn, " more.", final=True)
    qtbot.waitUntil(lambda: events[-1].kind == VoiceEvent.ENDED)
    assert [t for t, _ in engine.calls] == ["One.", "Two more."]
    assert all(thread != get_ident() for _, thread in engine.calls)
    assert AudioLevel(0.5) in events
    assert json.loads(v.path.read_text())["enabled"] is True
    assert "One" not in v.path.read_text()


def test_preview_pause_resume_and_interrupt(voice, qtbot):
    v, events, engine = voice
    v.preview()
    qtbot.waitUntil(lambda: AudioLevel(0.5) in events)
    v.pause(True)
    assert events[-1].kind == VoiceEvent.PAUSED
    qtbot.wait(100)
    assert events[-1].kind == VoiceEvent.PAUSED
    v.pause(False)
    qtbot.waitUntil(lambda: events[-1].kind == VoiceEvent.ENDED)
    assert not v.profile.enabled
    engine.block.clear()
    v.preview()
    qtbot.waitUntil(lambda: bool(v.turn and len(v.requests) < 4))
    assert v.stop()
    engine.block.set()
    qtbot.wait(100)
    assert events[-1].kind == VoiceEvent.INTERRUPTED and not v.audio


def test_late_chunks_ignored_and_queues_bounded(voice, qtbot):
    v, events, engine = voice
    engine.block.clear()
    v.configure(VoiceProfile(enabled=True))
    turn = v.begin()
    v.feed(turn, "Sentence. " * 3000, final=True)
    assert len(v.requests) <= MAX_PENDING + 1 and turn.shortened
    qtbot.waitUntil(lambda: bool(engine.calls))
    v.configure(VoiceProfile(enabled=False))
    engine.block.set()
    v.feed(turn, "Never.")
    qtbot.waitUntil(lambda: engine.closed >= 1)
    assert not v.audio and len(engine.calls) == 1
    assert not any(e.kind == VoiceEvent.STARTED for e in events)


def test_playback_error_is_recoverable(voice, qtbot):
    v, events, engine = voice
    player = v.player

    def fail(*args):
        raise OSError("device unavailable")

    v.player = fail
    v.preview()
    qtbot.waitUntil(lambda: events[-1].kind == VoiceEvent.ERROR)
    v.player = player
    v.preview()
    qtbot.waitUntil(lambda: events[-1].kind == VoiceEvent.ENDED)


def test_pcm_levels_match_written_blocks(monkeypatch):
    np = pytest.importorskip("numpy")
    writes, levels = [], []
    stream = SimpleNamespace(
        active=False, start=lambda: None, stop=lambda: None, close=lambda: None, write=writes.append
    )
    monkeypatch.setitem(
        sys.modules,
        "sounddevice",
        SimpleNamespace(
            check_output_settings=lambda **kw: None, RawOutputStream=lambda **kw: stream
        ),
    )
    pcm = np.repeat(np.array([0.0, 0.1, -0.2], dtype=np.float32), 400).tobytes()
    play(Speech(pcm, 16000), Event(), Event(), levels.append)
    assert len(writes) == 3 and levels == pytest.approx([0, 0.6, 1])


def test_events_preserve_lifecycle_and_discard_stale_levels():
    bus = EventBus(lambda: None)
    start = VoiceChanged(VoiceEvent.STARTED)
    bus.publish(start)
    for i in range(100):
        bus.publish(AudioLevel(i / 100))
    assert bus.drain() == (start, AudioLevel(0.99))
    end = VoiceChanged(VoiceEvent.ENDED)
    bus.publish(AudioLevel(0.8))
    bus.publish(end)
    assert bus.drain() == (end,)
