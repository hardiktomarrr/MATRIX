"""One active turn. Speech never blocks the provider stream or owns a Qt object."""

from collections import deque
from dataclasses import asdict, dataclass, field
from threading import Condition, Event, Thread

from matrix.audio.events import AudioLevel, VoiceChanged, VoiceEvent
from matrix.audio.player import play
from matrix.audio.profile import Phrases, VoiceProfile
from matrix.audio.worker import EngineManager
from matrix.config import read_config, write_config

PREVIEW = "Good evening. This is Matrix, speaking locally. No clouds on the horizon."
MAX_PENDING = 96
IDLE_SECONDS = 900


@dataclass(eq=False, slots=True)
class Turn:
    profile: VoiceProfile
    phrases: Phrases = field(default_factory=Phrases)
    cancelled: Event = field(default_factory=Event)
    paused: Event = field(default_factory=Event)
    started: bool = False
    closed: bool = False
    shortened: bool = False


class VoiceController:
    def __init__(self, bus, path, *, engine=None, player=play):
        self.bus, self.path = bus, path
        self.engine, self.player = engine or EngineManager(), player
        self.profile = VoiceProfile()
        self.ready, self.closing, self.dirty = False, False, False
        self.warning = ""
        self.cv = Condition()
        self.turn = None
        self.playing_chunk = False
        self.requests = deque()
        self.audio = deque()
        self.threads = (
            Thread(target=self._produce, name="matrix-voice", daemon=True),
            Thread(target=self._consume, name="matrix-output", daemon=True),
        )

    def start(self):
        for thread in self.threads:
            thread.start()

    def _publish(self, kind, notice=""):
        self.bus.publish(VoiceChanged(kind, self.profile, notice or self.warning))

    def configure(self, profile):
        with self.cv:
            if self.ready and not self.closing and profile != self.profile:
                self._cancel()
                self.profile = profile
                self.dirty = True
                self._publish(VoiceEvent.IDLE)
                self.cv.notify_all()

    def begin(self, *, preview=False, force=False):
        with self.cv:
            if self.turn:
                self._cancel()
                self._publish(VoiceEvent.INTERRUPTED)
            if self.ready and not self.closing and (preview or force or self.profile.enabled):
                self.turn = Turn(self.profile)
                self._publish(VoiceEvent.PREPARING if preview else VoiceEvent.THINKING)
            return self.turn

    def occupied(self):
        with self.cv:
            return self.turn is not None or self.playing_chunk

    def speak_notice(self, text):
        turn = self.begin(force=True)
        self.feed(turn, text, final=True)

    def preview(self):
        turn = self.begin(preview=True)
        self.feed(turn, PREVIEW, final=True)

    def feed(self, turn, text, *, final=False):
        if not turn or turn.closed or turn.cancelled.is_set():
            return
        for phrase in turn.phrases.push(text, final=final):
            with self.cv:
                if turn is not self.turn:
                    return
                if len(self.requests) >= MAX_PENDING:
                    turn.shortened = True
                    break
                if not turn.shortened:
                    self.requests.append(phrase)
                    self.cv.notify_all()
        if final:
            with self.cv:
                if turn is self.turn:
                    turn.closed = True
                    self.requests.append(None)
                    self.cv.notify_all()

    def pause(self, paused):
        with self.cv:
            turn = self.turn
            if turn and turn.started:
                if paused:
                    turn.paused.set()
                    self._publish(VoiceEvent.PAUSED)
                else:
                    turn.paused.clear()
                    turn.started = False
                    self._publish(VoiceEvent.PREPARING)
                self.cv.notify_all()

    def _cancel(self):
        if self.turn:
            self.turn.cancelled.set()
            self.turn = None
            self.requests.clear()
            self.audio.clear()
            self.cv.notify_all()

    def stop(self, turn=None):
        with self.cv:
            if not self.turn or (turn is not None and turn is not self.turn):
                return False
            self._cancel()
            self._publish(VoiceEvent.INTERRUPTED)
            return True

    def close(self):
        with self.cv:
            self.closing = True
            self._cancel()
            self.cv.notify_all()

    def join(self):
        for thread in self.threads:
            thread.join(2)
        return all(not t.is_alive() for t in self.threads)

    def _produce(self):
        try:
            self.profile = VoiceProfile(**read_config(self.path))
        except (ValueError, TypeError, OSError):
            self.warning = "Invalid voice preferences. Speech is off."
        with self.cv:
            self.ready = True
            self._publish(VoiceEvent.IDLE)
        try:
            while True:
                with self.cv:
                    self.cv.wait_for(
                        lambda: self.closing or self.dirty or self.requests and len(self.audio) < 2,
                        timeout=IDLE_SECONDS,
                    )
                    save = self.dirty
                    self.dirty = False
                    profile = self.profile
                    if not save and self.closing:
                        return
                    turn = self.turn if not save and self.requests and len(self.audio) < 2 else None
                    if turn:
                        phrase = self.requests.popleft()
                        if phrase and not turn.started:
                            self._publish(VoiceEvent.PREPARING)
                if save:
                    try:
                        write_config(self.path, asdict(profile))
                    except OSError:
                        with self.cv:
                            self.warning = "Could not save voice preferences."
                            if not self.turn:
                                self._publish(VoiceEvent.ERROR)
                    else:
                        self.warning = ""
                    if not profile.enabled:
                        self.engine.close()
                elif turn:
                    self._generate(turn, phrase)
                else:
                    self.engine.close()
        finally:
            self.engine.close()

    def _generate(self, turn, phrase):
        try:
            chunk = self.engine.synthesize(turn.profile, phrase, turn.cancelled) if phrase else None
        except Exception:
            self.engine.close()
            with self.cv:
                if self.turn is turn:
                    self._cancel()
                    self._publish(
                        VoiceEvent.ERROR,
                        notice="Voice unavailable. Check the installed model and reference.",
                    )
            return
        with self.cv:
            if self.turn is turn:
                self.audio.append(chunk)
                self.cv.notify_all()

    def _level(self, turn, level):
        with self.cv:
            if self.turn is turn and not turn.paused.is_set():
                if not turn.started:
                    turn.started = True
                    self._publish(VoiceEvent.STARTED)
                self.bus.publish(AudioLevel(level))

    def _consume(self):
        while True:
            with self.cv:
                self.cv.wait_for(
                    lambda: self.closing or self.audio and not self.turn.paused.is_set()
                )
                if self.closing:
                    return
                turn = self.turn
                chunk = self.audio.popleft()
                self.cv.notify_all()
                if chunk is None:
                    self.turn = None
                    notice = "Long reply shortened for speech." if turn.shortened else ""
                    self._publish(VoiceEvent.ENDED, notice=notice)
                    continue
                self.playing_chunk = True
            try:
                self.player(chunk, turn.cancelled, turn.paused, lambda x, t=turn: self._level(t, x))
                self._level(turn, 0.0)
                turn.cancelled.wait(turn.profile.pause)
            except Exception:
                with self.cv:
                    if self.turn is turn:
                        self._cancel()
                        self._publish(VoiceEvent.ERROR, notice="Check the audio output and retry.")
            finally:
                with self.cv:
                    self.playing_chunk = False
