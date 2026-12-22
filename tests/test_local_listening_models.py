"""Optional installed-model smoke test. Runs on generated speech, never microphone data."""

from pathlib import Path

import pytest

from matrix.audio.engines import PIPER, LocalEngine, voice_dir
from matrix.audio.install import KWS, WHISPER
from matrix.audio.listening import FRAME, RATE, LocalRecognition, Utterance, wake_buffer

np = pytest.importorskip("numpy")
soxr = pytest.importorskip("soxr")


def test_local_wake_vad_and_asr_with_generated_speech():
    root: Path = voice_dir()
    if not all((root / model).exists() for model in (PIPER, KWS, WHISPER, "silero_vad.onnx")):
        pytest.skip("Offline voice models not installed")
    pytest.importorskip("sherpa_onnx")
    synth = LocalEngine("piper", root, "fable", 2)
    models = LocalRecognition(root)

    def clip(text):
        result = synth.synthesize(text, 0.96)
        waveform = soxr.resample(np.frombuffer(result.pcm, dtype=np.float32), result.rate, RATE)
        return np.pad(waveform, (RATE // 4, RATE // 2))

    def frames(data):
        for start in range(0, len(data) - FRAME + 1, FRAME):
            yield data[start : start + FRAME]

    background = clip("The matrix has many rows.")
    question = clip("Hey Matrix, what time is it?")
    models.start_wake()
    assert not any(models.wake(frame) for frame in frames(background))
    recent = wake_buffer()
    command = None
    waveform = np.concatenate((np.zeros(RATE), question, np.zeros(RATE)))
    for frame in frames(waveform):
        if command is None:
            recent.append(frame)
            if models.wake(frame):
                command = Utterance(models, wake=True)
                for before in recent:
                    command.accept(before)
        elif command.accept(frame):
            break
    assert command is not None
    assert "time is it" in models.transcribe(command.finish()).lower()
    models.start_wake(interrupt=True)
    stop = np.concatenate((clip("Matrix stop"), np.zeros(RATE)))
    assert any(models.wake(frame) for frame in frames(stop))
