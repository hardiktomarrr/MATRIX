"""XTTS-v2 evaluation in its own CPU-only environment under the Coqui model license."""

import argparse
import hashlib
import json
import os
import resource
import statistics
import time
from pathlib import Path

PHRASES = (
    "Good evening. How can I help?",
    "Your battery is at seventy five percent.",
    "I will check the weather in London tomorrow.",
    "Matrix is running locally on Linux Mint.",
    "Please review the file before you confirm the change.",
)
DIGEST = "c7ea20001c6a0a841c77e252d8409f6a74fb423e79b3206a0771ba5989776187"


def run(root, reference, out):
    os.environ["HF_HUB_OFFLINE"] = "1"
    with (root / "model.pth").open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != DIGEST:
            raise ValueError("Unrecognised XTTS-v2 checkpoint")
    start = time.perf_counter()
    import numpy as np
    import soundfile as sf
    import torch
    from TTS.tts.configs.xtts_config import XttsConfig
    from TTS.tts.models.xtts import Xtts

    torch.set_num_threads(3)
    torch.set_num_interop_threads(1)
    torch.manual_seed(42)
    config = XttsConfig()
    config.load_json(str(root / "config.json"))
    model = Xtts.init_from_config(config)
    model.load_checkpoint(config, checkpoint_dir=str(root), eval=True)
    with torch.inference_mode():
        latent, speaker = model.get_conditioning_latents(audio_path=[str(reference)])
        load = time.perf_counter() - start

        def synthesize(text):
            return np.asarray(model.inference(text, "en", latent, speaker)["wav"])

        synthesize(PHRASES[0])
        cold = time.perf_counter() - start
        print("Cold PCM", cold, flush=True)
        out.mkdir(parents=True, exist_ok=True)
        rows = []
        for repeat in range(2):
            for i, text in enumerate(PHRASES):
                tick, cpu = time.perf_counter(), time.process_time()
                wav = synthesize(text)
                elapsed, consumed = time.perf_counter() - tick, time.process_time() - cpu
                secs = len(wav) / 24000
                rows.append(dict(synthesis=elapsed, seconds=secs, cpu=consumed, rtf=elapsed / secs))
                if repeat == 0:
                    sf.write(out / f"{i}.wav", wav, 24000)
                print(repeat, i, elapsed, secs, flush=True)
    total = sum(row["synthesis"] for row in rows)
    durations = sum(row["seconds"] for row in rows)
    summary = dict(
        engine="xtts",
        speaker="reference",
        threads=3,
        load_s=load,
        cold_pcm_s=cold,
        warm_pcm_s=statistics.median(r["synthesis"] for r in rows),
        synthesis_s=total,
        audio_s=durations,
        rtf=total / durations,
        peak_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        cpu_percent=100 * sum(r["cpu"] for r in rows) / total,
    )
    (out / "timing.json").write_text(json.dumps(dict(summary=summary, measurements=rows), indent=2))
    print(summary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "reference", "out"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    run(args.root, args.reference, args.out)
