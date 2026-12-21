"""Run one local voice in a clean process. Measure time to the first playable chunk."""

import argparse
import json
import resource
import statistics
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from matrix.audio.engines import FOLDERS, SPEAKERS, LocalEngine

PHRASES = (
    "Good evening. How can I help?",
    "Your battery is at seventy five percent.",
    "I will check the weather in London tomorrow.",
    "Matrix is running locally on Linux Mint.",
    "Please review the file before you confirm the change.",
)


def run(root, out, name, speaker, threads, repeats):
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    t0 = time.perf_counter()
    engine = LocalEngine(name, root, speaker, threads)
    load = time.perf_counter() - t0
    cold = engine.synthesize(PHRASES[0], 1.0)
    first = time.perf_counter() - t0
    assert len(cold.pcm) >= cold.rate  # At least a quarter second of float32
    measurements = []
    for repeat in range(repeats):
        for idx, text in enumerate(PHRASES):
            cpu = time.process_time()
            start = time.perf_counter()
            chunk = engine.synthesize(text, 1.0)
            elapsed = time.perf_counter() - start
            cpu = time.process_time() - cpu
            duration = len(chunk.pcm) / (4 * chunk.rate)
            measurements.append(
                dict(synthesis=elapsed, seconds=duration, cpu=cpu, rtf=elapsed / duration)
            )
            if repeat == 0:
                sf.write(out / f"{idx}.wav", np.frombuffer(chunk.pcm, np.float32), chunk.rate)
    total = sum(r["synthesis"] for r in measurements)
    result = dict(
        engine=name,
        speaker=speaker if name == "kokoro" else name,
        threads=threads,
        load_s=load,
        cold_pcm_s=first,
        warm_pcm_s=statistics.median(r["synthesis"] for r in measurements),
        synthesis_s=total,
        audio_s=sum(r["seconds"] for r in measurements),
        rtf=total / sum(r["seconds"] for r in measurements),
        peak_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        cpu_percent=100 * sum(r["cpu"] for r in measurements) / total,
    )
    (out / "timing.json").write_text(
        json.dumps(dict(summary=result, measurements=measurements), indent=2)
    )
    print(json.dumps(result))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("engine", choices=list(FOLDERS))
    p.add_argument("--speaker", choices=list(SPEAKERS), default="george")
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--repeats", type=int, default=2)
    a = p.parse_args()
    run(a.root, a.out, a.engine, a.speaker, a.threads, a.repeats)
