"""Inspect a local speech ZIP without extracting archive paths or executing its contents."""

import argparse
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf

AUDIO = {".aif", ".aiff", ".wav", ".flac", ".ogg", ".mp3"}
TEXT = {".txt", ".csv", ".tsv", ".json", ".srt", ".vtt", ".lab"}
EFFECT = re.compile("ringtone|alarm|decrypt|self_destruct|trs[0-9]|intro|reminder", re.I)


def db(value):
    return round(20 * np.log10(max(1e-7, float(value))), 2)


def analyse(blob, name):
    with sf.SoundFile(io.BytesIO(blob)) as stream:
        rate, channels = stream.samplerate, stream.channels
        if not 8000 <= rate <= 96000 or channels > 2 or not 0 < len(stream) <= 90 * rate:
            raise ValueError("Unsupported duration, channels or rate")
        data = stream.read(dtype="float32", always_2d=True)
        encoding = stream.subtype
    if not np.isfinite(data).all():
        raise ValueError("Invalid waveform")
    samples = data.mean(axis=1)
    peak = float(np.max(np.abs(samples)))
    hop = rate // 50
    frames = samples[: len(samples) // hop * hop].reshape(-1, hop)
    levels = np.sqrt(np.mean(frames * frames, axis=1))
    active = np.flatnonzero(levels > max(0.002, peak * 0.035))
    start, end = (max(0, active[0] - 3), active[-1] + 4) if len(active) else (0, 0)
    trimmed = samples[start * hop : end * hop]
    rms = float(np.sqrt(np.mean(trimmed**2))) if len(trimmed) else 0
    clipped = int(np.count_nonzero(np.abs(data) >= 0.9999))
    result = dict(
        name=name,
        rate=rate,
        channels=channels,
        encoding=encoding,
        duration=round(len(samples) / rate, 5),
        trimmed=round(len(trimmed) / rate, 3),
        clipped=clipped,
        peak_dbfs=db(peak),
        rms_dbfs=db(rms),
        activity=round(len(active) / max(1, len(levels)), 3),
        digest=hashlib.sha256(blob).hexdigest(),
        candidate=bool(
            3 <= len(trimmed) / rate <= 9
            and not clipped
            and rms > 0.008
            and len(active) > len(levels) * 0.45
            and not EFFECT.search(name)
        ),
    )
    # Preserve native rate, pad the speech edges and target -20 dBFS RMS with peak headroom.
    return result, trimmed * min(0.1 / max(rms, 1e-6), 0.89 / max(peak, 1e-6))


def embed(extractor, samples, rate):
    stream = extractor.create_stream()
    stream.accept_waveform(rate, samples)
    stream.input_finished()
    if not extractor.is_ready(stream):
        raise ValueError("No speaker embedding")
    vector = np.asarray(extractor.compute(stream), dtype=np.float32)
    return vector / max(float(np.linalg.norm(vector)), 1e-9)


def speaker_model(path):
    import sherpa_onnx as so

    return so.SpeakerEmbeddingExtractor(
        so.SpeakerEmbeddingExtractorConfig(model=str(path), num_threads=2, provider="cpu")
    )


def recognizer(directory, *, precision=".int8"):
    import sherpa_onnx as so

    return so.OfflineRecognizer.from_whisper(
        encoder=str(next(directory.glob(f"*-encoder{precision}.onnx"))),
        decoder=str(next(directory.glob(f"*-decoder{precision}.onnx"))),
        tokens=str(next(directory.glob("*tokens.txt"))),
        num_threads=3,
        provider="cpu",
    )


def decode(model, samples, rate):
    stream = model.create_stream()
    stream.accept_waveform(rate, samples)
    model.decode_stream(stream)
    return stream.result.text.strip()


def inspect(archive, output, speaker=None, asr=None, metadata=None):
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    rows, sidecars, vectors, errors = [], {}, [], []
    with zipfile.ZipFile(archive) as source:
        members = [f for f in source.infolist() if not f.is_dir()]
        if len(members) > 10000 or sum(m.file_size for m in members) > 1_000_000_000:
            raise ValueError("Archive exceeds inspection limits")
        for item in members:
            path = Path(item.filename)
            if path.suffix.lower() in TEXT and item.file_size < 1_000_000:
                sidecars[path] = source.read(item).decode("utf8", errors="replace").strip()
        for item in members:
            path = Path(item.filename)
            if path.suffix.lower() not in AUDIO:
                continue
            try:
                if item.file_size > 40_000_000:
                    raise ValueError("File too large")
                row, samples = analyse(source.read(item), item.filename)
                row["source_text"] = sidecars.get(path.with_suffix(".txt")) or None
                if speaker and row["trimmed"] >= 1.5:
                    vectors.append((row, embed(speaker, samples, row["rate"])))
                rows.append(row)
            except (ValueError, RuntimeError, zipfile.BadZipFile):
                errors.append(item.filename)
        if vectors:
            matrix = np.stack([v for _, v in vectors])
            scores = matrix @ matrix.T
            centre = scores.mean(axis=1).argmax()
            for (row, _), score in zip(vectors, scores[centre], strict=True):
                row["speaker_cosine"] = round(float(score), 4)
        candidates = sorted(
            (r for r in rows if r["candidate"]), key=lambda r: -r.get("speaker_cosine", 0)
        )
        for row in candidates[:12]:
            _, audio = analyse(source.read(row["name"]), row["name"])
            if asr:
                row["asr_draft"] = decode(asr, audio, row["rate"])
                if row["source_text"]:
                    row["matches_source"] = words(row["source_text"]) == words(row["asr_draft"])
    summary = dict(
        files=len(members),
        audio=len(rows),
        text_files=len(sidecars),
        seconds=round(sum(r["duration"] for r in rows), 3),
        duplicates=len(rows) - len({r["digest"] for r in rows}),
        clipped=sum(r["clipped"] > 0 for r in rows),
        candidates=len(candidates),
        formats=dict(Counter(f"{r['rate']} Hz {r['channels']}ch {r['encoding']}" for r in rows)),
        errors=errors,
    )
    if metadata:
        info = json.loads(metadata.read_text())
        summary["listing"] = {
            key: info.get(key)
            for key in ("ref", "currentVersionNumber", "licenseName", "description")
        }
    if vectors:
        summary["medoid"] = vectors[centre][0]["name"]
        summary["speaker_count_scored"] = len(vectors)
        summary["cosine_p10_median_p90"] = [
            round(float(v), 3) for v in np.percentile(scores[centre], [10, 50, 90])
        ]
    (output / "inspection.json").write_text(json.dumps(dict(summary=summary, files=rows), indent=2))
    return summary


def words(text):
    return re.findall(r"[a-z0-9']+", text.lower())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--speaker", type=Path)
    parser.add_argument("--whisper", type=Path)
    parser.add_argument("--metadata", type=Path)
    a = parser.parse_args()
    print(
        json.dumps(
            inspect(
                a.archive,
                a.output,
                speaker_model(a.speaker) if a.speaker else None,
                recognizer(a.whisper) if a.whisper else None,
                a.metadata,
            ),
            indent=2,
        )
    )
