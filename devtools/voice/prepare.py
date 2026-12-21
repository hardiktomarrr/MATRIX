"""Make private review assets. No automatic enrolment or training."""

import argparse
import json
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

from devtools.voice.dataset import analyse, decode, embed, recognizer, speaker_model, words
from matrix.audio.install import WHISPER


def prepare(archive, inspection, output, speaker, asr):
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    rows = json.loads(inspection.read_text())["files"]
    reviews = {}
    with zipfile.ZipFile(archive) as source:
        for item in rows:
            if not item.get("asr_draft") or not item["candidate"] or item["digest"] in reviews:
                continue
            member = source.getinfo(item["name"])
            if member.file_size > 40_000_000:
                raise ValueError("Oversized archive entry")
            info, audio = analyse(source.read(member), item["name"])
            if info["digest"] != item["digest"] or not info["candidate"]:
                raise ValueError("Source no longer matches inspection")
            pcm = soxr.resample(audio, info["rate"], 24000)
            pcm *= min(1.0, 0.89 / np.max(np.abs(pcm)))
            folder = output / info["digest"]
            folder.mkdir(mode=0o700)
            sf.write(folder / "reference.wav", pcm, 24000, subtype="PCM_16")
            np.save(folder / "speaker.npy", embed(speaker, pcm, 24000), allow_pickle=False)
            draft = item["asr_draft"]
            second = decode(asr, pcm, 24000)
            match = bool(words(draft)) and words(draft) == words(second)
            if match:
                (folder / "agreed-draft.txt").write_text(second)
            reviews[info["digest"]] = dict(
                source=item["name"],
                draft=draft,
                second_pass=second,
                word_agreement=match,
                matches_supplied_text=match and item.get("matches_source", False),
                needs_human_review=True,
            )
    (output / "review.json").write_text(json.dumps(reviews, indent=2))
    return len(reviews), sum(r["word_agreement"] for r in reviews.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ["archive", "inspection", "output", "models"]:
        parser.add_argument(arg, type=Path)
    a = parser.parse_args()
    n, agreed = prepare(
        a.archive,
        a.inspection,
        a.output,
        speaker_model(a.models / "titanet.onnx"),
        recognizer(a.models / WHISPER, precision=""),
    )
    print(f"{n} references for review, {agreed} transcripts with two-pass word agreement")
