# Local voice engine comparison

Measurements on the target Linux Mint 22.3 workstation, December 2026.
Intel Core i5-13500H, 16 logical processors, 15.3 GiB RAM, Intel integrated
graphics, no detected CUDA driver. The ONNX runtime exposes CPU inference.
All tests use the CPU with three requested inference threads.

Five representative sentences were synthesized twice after a cold request.
The first playable PCM measurement includes model loading when cold. Warm
latency is the median complete sentence synthesis time. The real-time factor
is total synthesis time divided by synthesized duration. Peak RSS includes
the inference process. CPU percentage uses process CPU time divided by wall
time (100% is one logical processor). Playback and scoring are separate.

| Engine | Cold PCM (s) | Warm PCM (s) | RTF | Peak RSS (MiB) | CPU % | UTMOS | Speaker cosine |
|---|---:|---:|---:|---:|---:|---:|---:|
| Piper Northern English male | 1.04 | 0.076 | 0.040 | 221 | 300 | 3.94 | 0.115 |
| Kokoro Fable | 3.30 | 2.204 | 0.753 | 442 | 300 | 3.68 | 0.109 |
| Kokoro Daniel | 3.32 | 2.169 | 0.802 | 436 | 300 | 3.38 | 0.036 |
| Kokoro George | 3.51 | 2.324 | 0.850 | 448 | 300 | 3.14 | 0.021 |
| Kokoro Lewis | 3.67 | 2.508 | 0.974 | 450 | 300 | 3.22 | 0.057 |
| LuxTTS through Sherpa ZipVoice | 2.08 | 0.956 | 0.496 | 433 | 466 | 2.59 | 0.691 |
| XTTS-v2 (CPU) | 23.03 | 6.126 | 3.484 | 4171 | 300 | 3.55 | 0.662 |

UTMOS is an automated naturalness estimate out of five. TitaNet cosine
compares embeddings with the same short reference given to the cloning
system, which favours cloning and is not an independent identity test.
Whisper tiny.en had 8.1% raw word error on every listed candidate, entirely
from rendering “seventy five percent” as “75%”. These are automated proxies,
not listening panel scores. The benchmark is small and the models may behave
differently on longer or uncommon text.

XTTS-v2 was evaluated in an isolated CPU-only Python environment with Coqui
0.27.5, Transformers 4.57.3 and PyTorch 2.8.0. The second repeat coincided
with desktop tests and memory pressure, so its timing includes contention.
Even its first five warmed sentences each took 4.77–6.86 seconds. Its measured
4.1 GiB peak RSS and first audio delay make it a poor interactive default on
this workstation. It remains an evaluation-only engine under the accepted
[Coqui Public Model License](https://huggingface.co/coqui/XTTS-v2/blob/main/LICENSE.txt).
The pinned model digest is validated by the XTTS benchmark script.

Piper is the default because it has the lowest delay, smallest memory
footprint and highest automated naturalness score here. Its Northern English
male preset provides a stable British voice. Kokoro offers other British
voices. LuxTTS gives substantially higher reference similarity. The Lux
encoder, decoder and tokens match the upstream CPU files byte-for-byte.
Sherpa uses a 24 kHz Vocos vocoder for this comparison. The upstream
48 kHz pipeline was not benchmarked. The dataset licensing and transcript
limitations are documented separately in [voice-dataset.md](voice-dataset.md).

## Reproduce

Install the lab dependencies in the MATRIX environment and explicitly
provision the desired models in a private folder.

```sh
.venv/bin/pip install -e '.[voice,voice-lab,voice-eval]'
LAB=/tmp/matrix-voice-lab
.venv/bin/python -m matrix.audio.install piper kokoro lux evaluation --root "$LAB"
.venv/bin/python -m devtools.voice.hardware
.venv/bin/python -m devtools.voice.benchmark "$LAB" "$LAB/results/piper" piper
.venv/bin/python -m devtools.voice.benchmark "$LAB" "$LAB/results/fable" kokoro --speaker fable
```

For the Lux benchmark, add an authorized mono PCM16 reference and its
accurate text as `reference.wav` and `reference.txt` beside the models.
Then run the same benchmark command with engine `lux`.
Score the results with the local evaluation models.

```sh
.venv/bin/python -m devtools.voice.score "$LAB/results" "$LAB/reference.wav" \
  "$LAB/titanet.onnx" "$LAB/sherpa-onnx-whisper-tiny.en" "$LAB/utmos.onnx"
```

Source projects and model licensing:
[Piper voice card](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_GB/northern_english_male/medium/MODEL_CARD),
[Kokoro](https://huggingface.co/hexgrad/Kokoro-82M),
[LuxTTS](https://huggingface.co/YatharthS/LuxTTS),
[Sherpa-ONNX](https://github.com/k2-fsa/sherpa-onnx),
[UTMOS evaluator](https://huggingface.co/TigreGotico/utmos-onnx).

To reproduce the separate XTTS evaluation, use an isolated Python 3.12
environment with CPU PyTorch 2.8.0 and Torchaudio 2.8.0, then install
 coqui-tts==0.27.5 transformers==4.57.3 six. After accepting the model
license, download the official revision
6c2b0d75eae4b7047358e3b6bd9325f857d43f77 (model.pth, config.json and
vocab.json) from the [XTTS-v2 repository](https://huggingface.co/coqui/XTTS-v2).
Run python -m devtools.voice.xtts_benchmark MODEL_DIR REFERENCE_WAV RESULTS_DIR.
