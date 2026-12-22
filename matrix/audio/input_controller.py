"""Worker-owned microphone turn cycle, with local-only wake and speech recognition."""

import re
from dataclasses import asdict
from threading import Condition, Thread
from time import monotonic

from matrix.audio.input_events import InputMode, InputProfile, MicChanged, MicLevel, MicState
from matrix.audio.listening import LocalRecognition, Microphone, Utterance, wake_buffer
from matrix.config import read_config, write_config
from matrix.core.appearance import Mode
from matrix.providers.base import SECRET_PATTERN

WAKE_PREFIX = re.compile(r"\b(?:hey|hi|a)[\s,-]+matrix\b[\s,.!?;:-]*", re.I)
STOP = re.compile(r"(?:matrix[, ]+)?(?:stop|cancel)[.!?]*", re.I)
MODE_COMMANDS = {"switch to full interface": Mode.FULL, "switch to orb mode": Mode.ORB}
WAIT_S = 8
ECHO_SETTLE_S = 0.35


class InputController:
    """One thread owns input and local models. Generations invalidate stale recognition."""

    def __init__(
        self,
        bus,
        path,
        submit,
        busy,
        interrupt,
        *,
        models=LocalRecognition,
        microphone=Microphone,
        switch_mode=None,
    ):
        self.bus, self.path = bus, path
        self.submit, self.busy, self.interrupt = submit, busy, interrupt
        self.models_factory, self.microphone = models, microphone
        self.switch_mode = switch_mode
        self.warning = ""
        self.cv = Condition()
        self.profile = InputProfile()
        self.view = MicChanged()
        self.revision = 0
        self.ready = self.closing = self.dirty = False
        self.requested = self.finish_requested = self.follow = False
        self.failed = False
        self.thread = Thread(target=self._run, name="matrix-microphone", daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        with self.cv:
            self.closing = True
            self.revision += 1
            self.cv.notify_all()

    def join(self):
        self.thread.join(4)
        return not self.thread.is_alive()

    def _publish(self, state, active=False, notice=""):
        self.view = MicChanged(self.profile, state, active, notice or self.warning)
        self.bus.publish(self.view)

    def configure(self, profile):
        with self.cv:
            if not self.ready or self.closing:
                return
            self.profile = profile
            self.dirty = True
            self._invalidate()
            self.failed = False
            self.cv.notify_all()

    def _invalidate(self):
        self.revision += 1
        self.requested = self.finish_requested = self.follow = False

    def stop(self):
        with self.cv:
            active = (
                self.requested
                or self.follow
                or self.view.state
                in (
                    MicState.LISTENING,
                    MicState.DECODING,
                )
            )
            self._invalidate()
            self.cv.notify_all()
            return active

    def press(self):
        with self.cv:
            if not self.ready or self.profile.mode == InputMode.OFF or self.closing:
                return False
            if self.profile.mode != InputMode.PTT and (
                self.requested or self.view.state == MicState.LISTENING
            ):
                self.finish_requested = True
            else:
                self._invalidate()
                self.requested = True
                self.failed = False
                # The explicit talk control may interrupt playback or an AI turn.
                if self.busy():
                    self.interrupt()
            self.cv.notify_all()
            return True

    def release(self):
        with self.cv:
            if self.profile.mode == InputMode.PTT and self.requested:
                self.finish_requested = True
                self.cv.notify_all()

    def _current(self, revision):
        with self.cv:
            return not self.closing and revision == self.revision

    def _run(self):
        try:
            self.profile = InputProfile(**read_config(self.path))
        except (OSError, ValueError, TypeError):
            self.profile = InputProfile()
            self.warning = "Invalid microphone settings. Microphone is off."
        models = None
        with self.cv:
            self.ready = True
            self._publish(MicState.OFF)
        while True:
            with self.cv:
                saved = self.profile if self.dirty else None
                self.dirty = False
            if saved is not None:
                try:
                    write_config(self.path, asdict(saved))
                except OSError:
                    self.warning = "Microphone settings could not be saved."
                else:
                    self.warning = ""
            with self.cv:
                if self.closing:
                    return
                if self.dirty:
                    continue
                mode = self.profile.mode
                if mode == InputMode.OFF or self.failed:
                    if mode == InputMode.OFF:
                        models = None
                        self._publish(MicState.OFF)
                    self.cv.wait()
                    continue
                if not self.requested and not self.follow and mode != InputMode.WAKE:
                    if self.view.state != MicState.READY or self.view.profile != self.profile:
                        self._publish(MicState.READY)
                    self.cv.wait()
                    continue
                revision = self.revision
                follow = self.follow
                requested = self.requested
                held = mode == InputMode.PTT
                allow_interrupt = (
                    mode == InputMode.WAKE and self.profile.spoken_interrupt and not requested
                )
            try:
                if self.busy():
                    if allow_interrupt and models:
                        try:
                            self._interrupt_cycle(models, revision)
                        finally:
                            models.discard()
                    else:
                        self._publish(MicState.WAITING)
                    self._wait_idle(revision)
                    continue
                if models is None:
                    self._publish(MicState.LOADING)
                    models = self.models_factory()
                if not self._current(revision):
                    continue
                if held and self.finish_requested:
                    self._complete(revision, "", follow)
                    continue
                if not requested and not follow:
                    models.start_wake()
                try:
                    text = self._cycle(models, revision, requested, held, follow)
                finally:
                    models.discard()
                self._complete(revision, text, follow)
            except Exception as error:
                notice = (
                    "Local listening models or dependencies missing. See the voice guide."
                    if isinstance(error, (FileNotFoundError, ImportError))
                    else "Check the microphone in Mint Sound settings and retry Talk."
                )
                with self.cv:
                    if self._current(revision):
                        self._invalidate()
                        self.failed = True
                        self._publish(
                            MicState.ERROR,
                            notice=notice,
                        )
                models = None

    def _wait_idle(self, revision):
        with self.cv:
            while self._current(revision) and self.busy():
                self.cv.wait(0.05)
            deadline = monotonic() + ECHO_SETTLE_S
            while self._current(revision) and monotonic() < deadline:
                self.cv.wait(deadline - monotonic())

    def _interrupt_cycle(self, models, revision):
        models.start_wake(interrupt=True)
        detected = False
        with self.microphone() as source:
            with self.cv:
                if not self._current(revision):
                    return
                self._publish(MicState.INTERRUPT, True)
            while self._current(revision) and self.busy():
                frame = source.read()
                if frame is not None and models.wake(frame):
                    detected = True
                    break
        with self.cv:
            if self._current(revision):
                self._publish(MicState.WAITING)
                if detected and self.busy():
                    self.follow = False
                    self.interrupt()

    def _cycle(self, models, revision, requested, held, follow):
        import numpy as np

        utterance = Utterance(models, held=held) if requested or follow else None
        deadline = monotonic() + WAIT_S
        recent = wake_buffer()
        with self.microphone() as source:
            with self.cv:
                if not self._current(revision):
                    return ""
                self._publish(MicState.LISTENING if utterance else MicState.WAKE, True)
            while self._current(revision) and not self.busy():
                if utterance:
                    if self.finish_requested or (
                        not utterance.speech and not held and monotonic() >= deadline
                    ):
                        break
                frame = source.read()
                if frame is None:
                    continue
                if not self._current(revision) or self.busy():
                    return ""
                if utterance:
                    self.bus.publish(MicLevel(min(1.0, 6 * float(np.sqrt(np.mean(frame**2))))))
                    if utterance.accept(frame):
                        break
                else:
                    recent.append(frame)
                    if models.wake(frame):
                        utterance = Utterance(models, wake=True)
                        for saved in recent:
                            utterance.accept(saved)
                        if utterance.segments:
                            utterance.discard_completed_preroll()
                        deadline = monotonic() + WAIT_S
                        with self.cv:
                            if not self._current(revision):
                                return ""
                            self._publish(MicState.LISTENING, True, "Wake phrase detected")
            # The stream is closed before expensive transcription or AI submission.
        if not self._current(revision) or self.busy() or not utterance:
            return ""
        with self.cv:
            if not self._current(revision):
                return ""
            self._publish(MicState.DECODING)
        text = models.transcribe(utterance.finish())
        if utterance.wake:
            match = WAKE_PREFIX.search(text)
            if match and text[match.end() :].strip():
                return text[match.end() :].strip()
            # Wake-only or uncertain prefix: wait for a fresh command and never submit the wake.
            if self._current(revision) and not self.busy():
                models.discard()
                return self._cycle(models, revision, True, False, False)
            return ""
        return text

    def _complete(self, revision, text, follow):
        with self.cv:
            if not self._current(revision):
                return
            self.requested = self.finish_requested = self.follow = False
            text = text.strip()
            target = MODE_COMMANDS.get(text.casefold().rstrip(".!?"))
            if target and self.switch_mode:
                self.switch_mode(target)
            elif text and STOP.fullmatch(text):
                self.interrupt()
            elif text and len(text) <= 8192 and not SECRET_PATTERN.search(text):
                if self.submit(text, follow):
                    self.follow = self.profile.mode == InputMode.WAKE and self.profile.follow_up
                    self._publish(MicState.WAITING)
                    return
                self._publish(MicState.READY, notice="AI busy or unavailable. Check Settings.")
            else:
                self._publish(
                    MicState.READY,
                    notice="No speech recognised." if text == "" else "Spoken request rejected.",
                )
