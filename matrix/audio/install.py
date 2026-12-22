"""Explicit, integrity-checked provisioning. This module never runs at app startup."""

import argparse
import hashlib
import shutil
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from matrix.audio.engines import KOKORO, LUX, PIPER, voice_dir

RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
WHISPER = "sherpa-onnx-whisper-tiny.en"
KWS = "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"
FILES = {
    "wake": (
        RELEASE + f"kws-models/{KWS}.tar.bz2",
        KWS,
        "f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a",
    ),
    "vad": (
        RELEASE + "asr-models/silero_vad.onnx",
        "silero_vad.onnx",
        "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
    ),
    "kokoro": (
        RELEASE + f"tts-models/{KOKORO}.tar.bz2",
        KOKORO,
        "72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653",
    ),
    "piper": (
        RELEASE + f"tts-models/{PIPER}.tar.bz2",
        PIPER,
        "2bb2c1e709f58c11f17c693b3b38f500e110e7f54f2651774ec48b8d41f12c55",
    ),
    "lux": (
        RELEASE + f"tts-models/{LUX}.tar.bz2",
        LUX,
        "77219c8b40f4ee8d73a7f902305ff6c1128ef9b54461c41b4ca6ed890b6c2803",
    ),
    "vocos": (
        RELEASE + "vocoder-models/vocos_24khz.onnx",
        "vocos_24khz.onnx",
        "bcb3b970e384161c4d634f0bb9e999ff1c471b34c9bc0b1049a5014065ed3cc0",
    ),
    "whisper": (
        RELEASE + f"asr-models/{WHISPER}.tar.bz2",
        WHISPER,
        "2bd6cf965c8bb3e068ef9fa2191387ee63a9dfa2a4e37582a8109641c20005dd",
    ),
    "titanet": (
        RELEASE + "speaker-recongition-models/nemo_en_titanet_small.onnx",
        "titanet.onnx",
        "ad4a1802485d8b34c722d2a9d04249662f2ece5d28a7a039063ca22f515a789e",
    ),
    "utmos": (
        "https://huggingface.co/TigreGotico/utmos-onnx/resolve/main/utmos22_strong.onnx",
        "utmos.onnx",
        "ece7ddb0999d0f12ffe8d7586b3618b8b6fa89269b5152288e4440d686409f69",
    ),
}


def extract(archive, destination, folder):
    with tarfile.open(archive, mode="r|bz2") as stream:
        for item in stream:
            path = Path(item.name)
            if not item.isfile() or not path.parts or path.parts[0] != folder or ".." in path.parts:
                continue
            if "test_wavs" in path.parts or path.suffix in (".py", ".sh"):
                continue
            target = destination / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with stream.extractfile(item) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)


def provision(name, root, source=None):
    url, folder, digest = FILES[name]
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (root / folder).exists():
        print(f"Already present: {folder}")
        return
    with TemporaryDirectory(dir=root) as temp:
        work = Path(temp)
        blob = source or work / "download"
        if source is None:
            with urlopen(url, timeout=60) as response, blob.open("xb") as dst:
                shutil.copyfileobj(response, dst)
        with blob.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                raise ValueError(f"Checksum mismatch for {name}")
        if url.endswith(".tar.bz2"):
            extract(blob, work, folder)
        else:
            shutil.copyfile(blob, work / folder)
        (work / folder).rename(root / folder)
    print(f"Installed {name} in {root}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "models", choices=["kokoro", "piper", "lux", "listening", "evaluation"], nargs="+"
    )
    parser.add_argument("--root", type=Path, default=voice_dir())
    parser.add_argument(
        "--cache", type=Path, help="Offline downloads named after the original files"
    )
    args = parser.parse_args()
    for model in args.models:
        group = {
            "lux": ["lux", "vocos"],
            "listening": ["wake", "vad", "whisper"],
            "evaluation": ["whisper", "titanet", "utmos"],
        }.get(model, [model])
        for name in group:
            source = args.cache / FILES[name][0].split("/")[-1] if args.cache else None
            provision(name, args.root, source)


if __name__ == "__main__":
    main()
