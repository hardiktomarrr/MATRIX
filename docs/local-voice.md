# Local speech

Open **Settings → Voice → Preview voice** to hear the installed Piper
British male preset. Select **Read new replies aloud** to speak subsequent
AI responses. Preview works independently of the AI provider and cloud
permission. Both desktop modes share playback and preferences. Open the
Microphone tab to enable spoken requests.

Piper, Kokoro (British speaker presets), and LuxTTS (authorized local
reference) are selectable. Delivery controls the rate and phrase pauses.
Use Thinking for a measured delivery, Alert for shorter pauses, and Normal
for conversation. Style changes affect speech without changing AI text.
Technical terms use the pronunciation dictionary in `matrix/audio/profile.py`.

Pause, Resume and Stop are available in the Voice tab. Stop and Escape in
either desktop mode also cancel speech. Automatic speech for typed replies is opt-in. Spoken requests receive local
spoken replies. People nearby may hear them.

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
existing motion model. Reduced motion takes precedence. Listening, wake-word detection and recognition use the same shared motion
model through separate microphone lifecycle and level events.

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


## Voice conversation

The listening model group installs the English Zipformer GigaSpeech 3.3M
keyword spotter, Silero VAD and INT8 Whisper tiny.en. It uses the same local
Sherpa-ONNX CPU runtime as speech output.

```sh
.venv/bin/python -m matrix.audio.install listening
```

Open **Settings → Voice → Microphone** and select a mode.

| Mode | Use |
| --- | --- |
| Off | No microphone stream. |
| Wake word | Say “Hey MATRIX” followed by the question, or wait for Listening and ask. |
| Manual | Click the microphone icon or Talk, speak, then let the silence detector finish or click again. |
| Push to talk | Hold the microphone icon or Talk while speaking. Release to transcribe the captured speech. |

In wake mode, the default follow-up option opens a new eight-second listening
window after the reply. Speak another question without repeating the wake
phrase. One previous successful spoken question and answer (maximum 2,048
characters each) may be sent as text context to the same provider/model/endpoint.
Typed requests and fresh wake requests do not use that context. Disable the
follow-up option to require a wake phrase for each request. No context is
written to disk.

Select an available AI provider to receive answers. With cloud off, a
compatible installed local Ollama model is needed for fully offline reasoning.
The microphone and speech output operate locally regardless of the selected AI
provider. The audio itself is never transmitted or written to disk.

Raw microphone capture is off by default. Only a saved Wake word mode
opens capture at startup. Manual and Push to talk do not capture until
explicitly activated. All capture uses the current default input selected in
Linux Mint Sound settings. The microphone indicator changes in both modes
when the stream opens. System health reflects the live indicator.

Speech is segmented locally after about 650 ms of silence and recognized
when the utterance ends. A short pre-roll preserves speech around a wake
detection. The keyword spotter does not invoke Whisper for unrelated audio.
The live orb waveform in Listening uses actual microphone RMS. The capture
stream closes before transcription and provider submission. The app suppresses
capture during generation and playback, including a short settling period,
to avoid hearing its own replies.

For hands-free interruption, optionally enable **Listen for “MATRIX stop”
during replies (headphones)** in Wake word mode. During the reply, only
the local stop-keyword detector is active. The detector targets the word
“stop”, with “MATRIX stop” more reliable in the generated-audio check.
Headphones reduce false stops caused by speaker echo. This option is
off by default. Stop, Escape and explicit Talk interruption remain available.
The exact spoken commands “Switch to full interface” and “Switch to orb mode”
switch the UI locally and never go to the AI provider.

If audio stops or a model is missing, the Microphone tab reports the failure.
Check the input routing and microphone permission in Mint Sound settings,
then retry Talk. Wake detection accuracy depends on the speaker, accent and
background noise. User-microphone accuracy has not been evaluated. A clean
wake phrase followed by a short pause helps when recognition is uncertain.

Models:
[Zipformer keyword spotting](https://k2-fsa.github.io/sherpa/onnx/kws/pretrained_models/index.html),
[Silero VAD](https://github.com/snakers4/silero-vad),
[Whisper](https://github.com/openai/whisper).

## Listening verification on Cinnamon

On 22 December 2026 the actual PortAudio input was connected to an isolated
PipeWire virtual source. Locally synthesized unrelated speech was ignored.
“Hey Matrix, what time is it?” was detected and transcribed as “Hey Matrix,
what time is it?” The wake prefix was removed before submitting the question.
The test switched into Full Interface while listening. Actual Piper audio
played an explicitly marked mock-provider test response. The microphone was
closed throughout playback, then reopened for a follow-up. “What about
tomorrow?” was recognized and passed with previous user and assistant roles.
The UI observed actual input levels up to 1.0. A 25 ms Qt timer probe measured
32.4 ms p95 and 106.8 ms maximum during the test. Muting closed the capture.

A preliminary native run revealed a problem with completed speech in the
wake pre-roll. The fix clears completed earlier segments and resets the
keyword context during quiet periods. The repeated run passed.
These tests use generated audio and a mock provider to avoid recording
personal speech or spending provider quota. They do not establish live
provider access or real-world recognition accuracy.

A second native run used separate silent input and playback devices to simulate
headphones. The opt-in stop detector interrupted an active Piper reply after the
generated phrase “Matrix stop” without submitting another provider request.
Push to talk subsequently recognized “What about tomorrow?” only after release.
It sent a standalone request with no prior exchange attached. Stop then cancelled
playback and mute closed the virtual microphone. Both tests exited cleanly and
the temporary audio devices were removed.
