# Voice reference inspection

On 21 December 2026 the scanner read version 1 of the
[Kaggle Jarvis voice dataset](https://www.kaggle.com/datasets/fotiemconstant/jarvis-dataset).
The ZIP SHA-256 was `ed525ee93706f34d53c0337e82f76723fc54d40f126b14c664f91e013a1d8b77`.
Archive entries stayed in memory during decoding. The scanner never executes or
extracts a member by its supplied path.

| Observation | Result |
| --- | --- |
| Files | 380 AIFF, all decoded, zero text or transcript files |
| Recording format | Stereo, 48 kHz, signed 16-bit PCM |
| Total audio | 882.511 seconds, including repeats and sound effects |
| Median duration | 1.20 seconds |
| Additional byte-identical copies | 9 |
| Peak and trimmed RMS, median | −14.03 and −30.92 dBFS |
| Files with samples at or above 0.9999 absolute amplitude | 0 |
| Candidates after screening | 54 |
| Clips long enough for speaker comparison | 158 |

The scan measures mono energy in 20 ms frames and retains three frames of
padding. Candidates need 3–9 seconds of trimmed audio, over 45% active frames,
RMS above 0.008, no digital clipping and a filename outside likely sound-effect
categories. Filename screening misses some background sounds. Normalize to
−20 dBFS RMS with a peak ceiling of 0.89. This preserves headroom but cannot
remove room sound, music or processing.

[NVIDIA TitaNet Small](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models)
compared normalized embeddings for clips with at least 1.5 seconds after trimming.
Cosine similarity to the most central clip had 10th, 50th and 90th percentiles
of 0.655, 0.746 and 0.835. The central clip was a sound-effect candidate.
These measurements suggest a recurring voice and varying recording conditions.
They cannot establish identity or a single speaker across the collection.

[Whisper tiny.en](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)
produced local draft transcripts for the 12 highest-ranked candidate clips.
Some drafts have apparent substitution errors. Filenames are intent labels.
There is no transcript ground truth in the archive. Keep draft text separate
from reviewed references.

The listing says Apache 2.0. Its description says the uploader collected the
recordings online and disclaims rights to them. Speaker and recording rights
are unresolved. No bundled clips, training, or automatic production enrolment.
The quantity of unique clean aligned speech has not been established.
