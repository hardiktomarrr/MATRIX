"""Optional installed-model smoke test. Runs on generated speech, never microphone data."""

import asyncio
from pathlib import Path

import pytest

from matrix.audio.engines import PIPER, LocalEngine, voice_dir
from matrix.audio.input_controller import InputController
from matrix.audio.install import KWS, WHISPER
from matrix.audio.listening import FRAME, RATE, LocalRecognition, Utterance, wake_buffer
from matrix.core.assistant import Assistant
from matrix.core.events import EventBus

np = pytest.importorskip("numpy")
soxr = pytest.importorskip("soxr")


def test_local_wake_vad_and_asr_with_generated_speech(tmp_path, monkeypatch):
    root: Path = voice_dir()
    if not all((root / model).exists() for model in (PIPER, KWS, WHISPER, "silero_vad.onnx")):
        pytest.skip("Offline voice models not installed")
    sherpa = pytest.importorskip("sherpa_onnx")
    synth = LocalEngine("piper", root, "fable", 2)
    models = LocalRecognition(root)

    def clip(text, engine=synth):
        result = engine.synthesize(text, 0.96)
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

    vits = sherpa.OfflineTtsVitsModelConfig
    with monkeypatch.context() as patch:
        # Use fixed synthesis parameters for the short greeting round trip.
        patch.setattr(
            sherpa,
            "OfflineTtsVitsModelConfig",
            lambda **options: vits(**(options | {"noise_scale": 0.0, "noise_scale_w": 0.0})),
        )
        greeting_engine = LocalEngine("piper", root, "fable", 2)
    utterance = Utterance(models)
    for frame in frames(np.concatenate((clip("Hello Matrix.", greeting_engine), np.zeros(RATE)))):
        if utterance.accept(frame):
            break
    greeting = models.transcribe(utterance.finish())
    assert greeting.casefold().rstrip(".!?") == "hello matrix", greeting
    replies = []

    class Voice:
        def stop(self):
            pass

        def speak_notice(self, text):
            replies.append(text)

    async def run():
        bus = EventBus(lambda: None)
        ai = Assistant(bus, tmp_path / "primary-ai.json", voice=Voice())
        microphone = InputController(
            bus,
            tmp_path / "primary-mic.json",
            lambda text, follow: ai.submit("chat", prompt=text, spoken=True, follow=follow),
            ai.occupied,
            ai.interrupt,
        )
        await ai.open()
        microphone._complete(microphone.revision, greeting, False)
        await asyncio.sleep(0)
        await asyncio.wait_for(ai._task, 3)
        assert replies == [ai.view.answer]
        assert ai.view.answer.startswith("Hey Hardik!")
        await ai.close()

    asyncio.run(run())
