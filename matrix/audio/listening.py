"""Local microphone, keyword spotting and utterance recognition adapters.

Optional native modules are imported only when the user enables voice input.
No audio files or recordings are produced by these adapters.
"""

from collections import deque
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event
from time import monotonic

from matrix.audio.engines import required, voice_dir
from matrix.audio.install import KWS, WHISPER

RATE = 16000
FRAME = 512
STOP_TOKENS = "▁ST O P :1.5 #0.25 @STOP"


class Microphone:
    """Bounded callback buffer, with streaming resampling for native device rates."""

    def __init__(self):
        import numpy as np
        import sounddevice as sd
        import soxr

        self.np = np
        self.queue = Queue(maxsize=32)
        self.fault = Event()
        self.pending = np.empty(0, dtype=np.float32)
        self.resampler = None
        rate = RATE
        try:
            sd.check_input_settings(channels=1, samplerate=rate, dtype="float32")
        except sd.PortAudioError:
            rate = int(sd.query_devices(kind="input")["default_samplerate"])
            if not 8000 <= rate <= 192000:
                raise ValueError("Unsupported input sample rate") from None
            self.resampler = soxr.ResampleStream(rate, RATE, 1, dtype="float32")

        def callback(indata, frames, time_info, status):
            if status.input_overflow:
                self.fault.set()
                return
            try:
                self.queue.put_nowait(indata[:, 0].copy())
            except Full:
                self.fault.set()

        self.stream = sd.InputStream(
            channels=1,
            samplerate=rate,
            dtype="float32",
            blocksize=round(rate * FRAME / RATE),
            callback=callback,
            latency="low",
        )

    def __enter__(self):
        try:
            self.stream.start()
        except Exception:
            self.stream.close()
            raise
        self.last_frame = monotonic()
        return self

    def __exit__(self, *exc):
        try:
            self.stream.abort()
        finally:
            self.stream.close()

    def read(self):
        if self.fault.is_set() or not self.stream.active:
            raise OSError("Microphone stream interrupted")
        while len(self.pending) < FRAME:
            try:
                samples = self.queue.get(timeout=0.05)
            except Empty:
                if monotonic() - self.last_frame > 2:
                    raise OSError("Microphone not delivering samples") from None
                return None
            self.last_frame = monotonic()
            if self.resampler:
                samples = self.resampler.resample_chunk(samples)
            self.pending = self.np.concatenate((self.pending, samples))
        frame, self.pending = self.pending[:FRAME], self.pending[FRAME:]
        return frame


class LocalRecognition:
    """One set of local CPU models per enabled session."""

    def __init__(self, root=None):
        import sherpa_onnx as so

        self.so = so
        self.root = root or voice_dir()
        folder = self.root / WHISPER
        self.asr = so.OfflineRecognizer.from_whisper(
            encoder=required(folder / "tiny.en-encoder.int8.onnx"),
            decoder=required(folder / "tiny.en-decoder.int8.onnx"),
            tokens=required(folder / "tiny.en-tokens.txt"),
            num_threads=3,
            provider="cpu",
            language="en",
            task="transcribe",
        )
        config = so.VadModelConfig()
        config.sample_rate = RATE
        config.num_threads = 1
        config.provider = "cpu"
        config.silero_vad.model = required(self.root / "silero_vad.onnx")
        config.silero_vad.min_silence_duration = 0.65
        config.silero_vad.min_speech_duration = 0.25
        config.silero_vad.max_speech_duration = 18
        self.vad = so.VoiceActivityDetector(config, buffer_size_in_seconds=25)
        self.kws = None
        self.wake_stream = None

    def start_wake(self, *, interrupt=False):
        if self.kws is None:
            folder = self.root / KWS
            suffix = "-epoch-12-avg-2-chunk-16-left-64"
            self.kws = self.so.KeywordSpotter(
                tokens=required(folder / "tokens.txt"),
                encoder=required(folder / f"encoder{suffix}.int8.onnx"),
                decoder=required(folder / f"decoder{suffix}.onnx"),
                joiner=required(folder / f"joiner{suffix}.int8.onnx"),
                keywords_file=required(Path(__file__).with_name("wake_keywords.txt")),
                num_threads=1,
                provider="cpu",
            )
        self.expected_keyword = "STOP" if interrupt else "HEY_MATRIX"
        self.wake_stream = (
            self.kws.create_stream(STOP_TOKENS) if interrupt else self.kws.create_stream()
        )
        if self.wake_stream is None:
            raise ValueError("Unsupported keyword tokens")
        self.quiet_frames = 0

    def wake(self, samples):
        import numpy as np

        # Periodically clear a silent decoding context. This preserves a fresh
        # keyword stream after long ambient speech/silence and bounds stale state.
        if float(np.sqrt(np.mean(samples * samples))) < 0.005:
            self.quiet_frames += 1
            if self.quiet_frames >= 30:
                self.kws.reset_stream(self.wake_stream)
                self.quiet_frames = 0
        else:
            self.quiet_frames = 0
        self.wake_stream.accept_waveform(RATE, samples)
        while self.kws.is_ready(self.wake_stream):
            self.kws.decode_stream(self.wake_stream)
            result = self.kws.get_result(self.wake_stream)
            if result == self.expected_keyword:
                return True
            if result:
                self.kws.reset_stream(self.wake_stream)
        return False

    def reset(self):
        self.vad.reset()

    def discard(self):
        self.vad.reset()
        self.wake_stream = None

    def activity(self, samples):
        self.vad.accept_waveform(samples)
        result = self.vad.is_speech_detected()
        segments = []
        while not self.vad.empty():
            segments.append(self.vad.front.samples.copy())
            self.vad.pop()
        return result, segments

    def speech_active(self):
        return self.vad.is_speech_detected()

    def finish(self):
        self.vad.flush()
        segments = []
        while not self.vad.empty():
            segments.append(self.vad.front.samples.copy())
            self.vad.pop()
        return segments

    def transcribe(self, segments):
        import numpy as np

        if not segments:
            return ""
        stream = self.asr.create_stream()
        stream.accept_waveform(RATE, np.concatenate(segments))
        self.asr.decode_stream(stream)
        return stream.result.text.strip()


class Utterance:
    """Capture speech only, retaining short pre-roll around a detected wake phrase."""

    def __init__(self, models, *, held=False, wake=False):
        self.models = models
        self.held = held
        self.wake = wake
        self.segments = []
        self.speech = False
        self.frames = 0
        self.models.reset()

    def accept(self, frame):
        active, segments = self.models.activity(frame)
        self.frames += 1
        self.speech |= active or bool(segments)
        self.segments.extend(segments)
        return bool(self.segments) and not self.held or self.frames >= 18 * RATE // FRAME

    def discard_completed_preroll(self):
        # A preceding utterance may have ended before keyword detection.
        # Retain only the current VAD segment as the command arrives.
        self.segments.clear()
        self.speech = self.models.speech_active()
        self.wake = self.speech

    def finish(self):
        self.segments.extend(self.models.finish())
        return self.segments


def wake_buffer():
    return deque(maxlen=round(1.9 * RATE / FRAME))
