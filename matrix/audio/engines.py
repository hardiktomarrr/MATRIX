"""Offline engines. Import native libraries only on the synthesis worker."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

KOKORO = "kokoro-int8-multi-lang-v1_0"
PIPER = "vits-piper-en_GB-northern_english_male-medium"
LUX = "sherpa-onnx-zipvoice-distill-int8-zh-en-emilia"
FOLDERS = {"kokoro": KOKORO, "piper": PIPER, "lux": LUX}
SPEAKERS = {"daniel": 24, "fable": 25, "george": 26, "lewis": 27}


def voice_dir() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return Path(os.environ.get("MATRIX_VOICE_DIR") or base / "matrix/voices")


@dataclass(frozen=True, slots=True)
class Speech:
    pcm: bytes  # native float32 mono
    rate: int


class Engine(Protocol):
    def synthesize(self, text: str, speed: float) -> Speech: ...


def required(path):
    if not path.is_file() or not path.stat().st_size:
        raise FileNotFoundError(path.name)
    return str(path)


class LocalEngine:
    """One native session per active model. Reference audio stays in memory."""

    def __init__(self, name: str, root: Path, speaker: str, threads: int):
        import sherpa_onnx as so

        folder = root / FOLDERS[name]
        data = folder / "espeak-ng-data"
        required(data / "phondata")
        files = dict(tokens=required(folder / "tokens.txt"), data_dir=str(data))
        self.sid = 0
        self.prompt = None
        if name == "kokoro":
            self.sid = SPEAKERS[speaker]
            config = dict(
                kokoro=so.OfflineTtsKokoroModelConfig(
                    **files,
                    model=required(folder / "model.int8.onnx"),
                    voices=required(folder / "voices.bin"),
                    lexicon=required(folder / "lexicon-gb-en.txt"),
                    lang="en",
                )
            )
        elif name == "piper":
            config = dict(
                vits=so.OfflineTtsVitsModelConfig(
                    **files,
                    model=required(folder / "en_GB-northern_english_male-medium.onnx"),
                    noise_scale=0.667,
                    noise_scale_w=0.8,
                )
            )
        else:
            self.prompt = read_prompt(root)
            config = dict(
                zipvoice=so.OfflineTtsZipvoiceModelConfig(
                    **files,
                    encoder=required(folder / "encoder.int8.onnx"),
                    decoder=required(folder / "decoder.int8.onnx"),
                    vocoder=required(root / "vocos_24khz.onnx"),
                    lexicon=required(folder / "lexicon.txt"),
                    t_shift=0.9,
                )
            )
        model = so.OfflineTtsModelConfig(**config, num_threads=threads, provider="cpu")
        cfg = so.OfflineTtsConfig(model=model)
        if not cfg.validate():
            raise ValueError("Voice model configuration is invalid")
        self.tts = so.OfflineTts(cfg)

    def synthesize(self, text: str, speed: float) -> Speech:
        import numpy as np

        if self.prompt is not None:
            audio = self.tts.generate(text, *self.prompt, speed=speed, num_steps=4)
        else:
            audio = self.tts.generate(text, sid=self.sid, speed=speed)
        pcm = np.asarray(audio.samples, dtype=np.float32)
        if not pcm.size or not np.isfinite(pcm).all() or not 8000 <= audio.sample_rate <= 48000:
            raise ValueError("Empty or invalid speech")
        return Speech(np.clip(pcm, -1, 1).tobytes(), audio.sample_rate)


def read_prompt(root):
    import wave

    import numpy as np

    text = (root / "reference.txt").read_text().strip()
    with wave.open(required(root / "reference.wav"), "rb") as src:
        rate, count = src.getframerate(), src.getnframes()
        if not (
            src.getsampwidth() == 2
            and src.getnchannels() == 1
            and rate in (16000, 24000, 48000)
            and 2 * rate <= count <= 10 * rate
            and 1 <= len(text) <= 350
        ):
            raise ValueError("Invalid voice reference")
        samples = np.frombuffer(src.readframes(count), dtype="<i2").astype(np.float32) / 32768
        if len(samples) != count or not samples.any():
            raise ValueError("Truncated or silent reference")
        return text, samples.tolist(), rate
