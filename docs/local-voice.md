# Local speech

Open **Settings → Voice → Preview voice** to hear the installed Piper
British male preset. Select **Read new replies aloud** to speak subsequent
AI responses. Preview works independently of the AI provider and cloud
permission. Both desktop modes share playback and preferences.

Piper, Kokoro (British speaker presets), and LuxTTS (authorized local
reference) are selectable. Delivery controls the rate and phrase pauses.
Use Thinking for a measured delivery, Alert for shorter pauses, and Normal
for conversation. Style changes affect speech without changing AI text.
Technical terms use the pronunciation dictionary in `matrix/audio/profile.py`.

Pause, Resume and Stop are available in the Voice tab. Stop and Escape in
either desktop mode also cancel speech. Speech output is opt-in and the
microphone stays off. People nearby may hear the spoken reply.

## Install

```sh
.venv/bin/pip install -e '.[voice]'
.venv/bin/python -m matrix.audio.install piper kokoro lux
```

The installer checks model hashes and extracts regular files only. Downloads
are required once. Models default to `~/.local/share/matrix/voices` or the
equivalent XDG data path. `MATRIX_VOICE_DIR` can override this. For offline
installation supply the original model archives using `--cache DIRECTORY`.
The voice service does not download on startup or contact a provider.
If a model or output device is unavailable, Settings shows a recoverable
error. Switch to Piper or retry after correcting the installation.

Lux uses a user-provided authorized 2–10 second mono PCM16 WAV (16, 24 or
48 kHz) and matching UTF-8 transcript, named `reference.wav` and
`reference.txt` in the voice model directory. Reference audio is cached in
the process; the native engine may recompute conditioning features when
synthesizing a phrase. The experimental Kaggle clips are kept separate.
No model weights, speaker audio or transcript history are tracked in Git.

The worker loads a model once, uses bounded text and waveform queues, and
unloads after inactivity. PortAudio plays short blocks on a dedicated thread.
Actual PCM RMS drives the orb's scale, glow and ring spacing, smoothed by the
existing motion model. Reduced motion takes precedence. Microphone-driven
listening, STT and wake words belong to the subsequent voice input work.

See [the benchmark](voice-benchmarks.md) and [dataset report](voice-dataset.md)
for measured performance and reference preparation.

## Verification on Cinnamon

The 123-test suite passed on 22 December 2026. A native X11 run used a temporary
PipeWire null sink, an isolated settings profile and the installed Piper model.
It observed 93 amplitude changes (0–1), speech through a switch into Full
Interface, a pause with zero level, resume, completion and Escape interruption.
The first preview started after 7.24 seconds under memory pressure following
the XTTS comparison. The warm preview started after 128 ms. A 10 ms Qt timer
probe measured 26.1 ms at the 95th percentile and 231.5 ms maximum; this includes
window transitions and concurrent evaluation activity. The app exited cleanly.
The private sink exercises the actual audio routing but does not assess
physical speaker sound or room acoustics.
