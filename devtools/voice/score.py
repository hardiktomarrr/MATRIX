"""Independent local scoring pass, excluded from engine resource measurements."""

import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
import soundfile as sf
import soxr

from devtools.voice.benchmark import PHRASES
from devtools.voice.dataset import decode, embed, recognizer, speaker_model, words


def distance(before, after):
    row = list(range(len(after) + 1))
    for i, a in enumerate(before):
        new = [i + 1]
        for j, b in enumerate(after):
            new.append(min(row[j] + (a != b), row[j + 1] + 1, new[-1] + 1))
        row = new
    return row[-1]


def wav(path):
    y, rate = sf.read(path, dtype="float32")
    return soxr.resample(y, rate, 16000)


def assess(bench, reference, speaker, whisper, utmos):
    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    mos = ort.InferenceSession(str(utmos), options, providers=["CPUExecutionProvider"])
    asr = recognizer(whisper)
    encoder = speaker_model(speaker)
    target = embed(encoder, wav(reference), 16000)
    for item in sorted(bench.glob("*/timing.json")):
        rows = []
        for idx, text in enumerate(PHRASES):
            samples = wav(item.parent / f"{idx}.wav")
            transcription = decode(asr, samples, 16000)
            score = float(mos.run(None, {"wave": samples[None, :]})[0][0])
            similarity = float(target @ embed(encoder, samples, 16000))
            rows.append(
                dict(
                    mos=score,
                    similarity=similarity,
                    asr=transcription,
                    errors=distance(words(text), words(transcription)),
                )
            )
        scores = dict(
            utmos=float(np.mean([r["mos"] for r in rows])),
            similarity=float(np.mean([r["similarity"] for r in rows])),
            wer=sum(r["errors"] for r in rows) / sum(len(words(x)) for x in PHRASES),
        )
        (item.parent / "quality.json").write_text(
            json.dumps(dict(summary=scores, samples=rows), indent=2)
        )
        print(item.parent.name, scores, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("bench", "reference", "speaker", "whisper", "utmos"):
        p.add_argument(name, type=Path)
    assess(**vars(p.parse_args()))
