# MATRIX for Linux Mint

MATRIX opens as a floating orb on first launch. The orb and Full Interface
share one session. Phase 1B supports streamed text chat through Gemini,
OpenAI-compatible endpoints and local Ollama. Local microphone input, wake-word detection, speech recognition and neural voice output
are available from Settings → Voice. Application launching and desktop automation are pending.

## Install and run

Use Python 3.11 or 3.12 in a Linux Mint Cinnamon desktop session. On Mint 22.3,
the relevant system packages are `python3-venv`, `libportaudio2`, `libxcb-cursor0`,
`libgl1`, `libegl1` and `libglib2.0-bin` (for `gdbus`). The desktop normally provides
a session bus and Secret Service through GNOME Keyring. Install missing packages
with Mint's package manager. Run MATRIX as the signed-in desktop user.

From the repository root, create an isolated development environment.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m matrix
```

For an existing installation, launch with `.venv/bin/matrix-assistant`.
After upgrading from Phase 1A, repeat the editable install to add HTTPX.
The local interface works without an API key. Cloud access defaults to off.

## Connect and chat

1. Open **Settings → AI Provider** and select a provider. For cloud providers,
   choose a model and paste the key only in the masked API key field. Check
   the selected endpoint, enable **Allow cloud access** and acknowledge the
   disclosure. For local Ollama, select an installed model or leave it blank.
2. Choose **Test connection**. The short test may consume provider quota.
   A successful test selects the provider and saves its settings. **Save**
   also lets you store a connection without verifying it.
3. Close Settings and click the orb or use the dashboard's Assistant panel.
   Type a message and press Enter. The session transcript follows mode changes.
   Typed requests send only the new message. **Stop** or Escape interrupts a
   pending response. Use **Transcript** to reopen a hidden dashboard transcript.

See [connection setup and troubleshooting](docs/settings-and-api-keys.md)
for data handling, fallback rules and endpoint changes.

## Local voice

Install the optional local neural models once.

```bash
.venv/bin/python -m pip install -e '.[voice]'
.venv/bin/python -m matrix.audio.install piper listening
.venv/bin/python -m matrix
```

Connect an AI provider as above, then open **Settings → Voice → Microphone**.
Choose **Wake word** and say “Hey MATRIX, what time is it?” Voice requests are
transcribed offline and their replies are spoken locally. The selected AI provider
supplies the actual answer. Wake mode can reopen an eight-second follow-up window
with one previous spoken exchange as context. Local Ollama supports fully local
reasoning if a compatible model is installed. See [Local speech](docs/local-voice.md)
for microphone modes, device troubleshooting and privacy details.

## Using the two modes

- Click the orb or press Space to expand or collapse it. Hover for quick controls.
  Right-click, long-press or press Shift+F10 for the menu. Drag to move on X11.
  Snap occurs within 24 logical pixels of a usable screen edge.
- Choose **Switch to Full Interface** in the menu. Return with **Orb Mode**
  in the header. On X11, **Ctrl+Alt+M** switches either way when registration
  succeeds. Settings shows the registration result and alternate combinations.
- Open **Settings** from either mode or press Ctrl+comma. The Interface tab
  offers mode, scale, contrast and motion controls. Apply saves the choice.
  The last selected mode returns at startup. Access diagnostics with
  **System health** or the dashboard's **Health** button.
- The dashboard shows local CPU and memory usage, available battery and audio
  data and network link state. A link does not prove internet access.
  Volume requires `pactl`. Shortcuts identify installed applications where
  recognized. Launch, power and scheduler controls remain unavailable.
- **Privacy** offers one forecast for coordinates you provide. Escape or
  **Stop** cancels a pending forecast. **Disable cloud and clear weather**
  clears the result. Quit from the orb menu or close the dashboard.

## Deep Teal and motion

The two modes share the same breathing core. While MATRIX waits for text, the
rings draw closer and brighten. They spread as the response streams and ease
back to idle when it ends. **Transcript** replaces the greeting under the orb.
**Settings → Interface → Reduce motion** freezes movement while keeping state
and privacy indicators visible.

Space Grotesk Bold and Space Mono Regular ship with MATRIX under their SIL
Open Font Licenses. Body text uses Ubuntu from the desktop. No font downloads
are needed at runtime. Qt uses the same artwork with OpenGL or software painting.

## Permissions and checks

- Microphone, camera, screen sharing, memory and cloud default to off. Startup never
  sends a provider request or opens a keyring collection. Only an explicitly saved
  Wake word mode opens the microphone automatically at subsequent launches.
- Secret Service detection checks the D-Bus name owner. If unavailable, check
  that the desktop keyring service is running and that `gdbus` is installed.
- Audio checks look for sounddevice and the PortAudio library. Playback and
  recording remain untested. SQLite runs a query in a temporary in-memory database.
- On X11, MATRIX requests a translucent topmost window. Wayland and unknown
  sessions get a standard frameless window and a notice. Screen capture, global
  input injection and window control remain unavailable.
- If preferences fail validation, MATRIX keeps the original file and uses safe
  defaults. See [Settings and API keys](docs/settings-and-api-keys.md) for recovery.

## Verify

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
.venv/bin/python -m pip check
```

The tests require working local Unix sockets for asyncio wake-ups. Offscreen Qt
tests can run without a display. No test requires a live key. To check your
desktop, launch MATRIX, verify the disabled sensors and switch views. Open
**System health**, select **Run checks** and wait for **Idle**. Quit, then
relaunch and check the mode.

Developers can run `.venv/bin/python devtools/state_demo.py` from a source
checkout for a clearly labeled simulation of seven animation states. This
separate executable lets you set an example level manually for listening and
speaking. It has no audio input and is excluded from the installed package.
The normal application has no simulation switch.

See [Architecture and verification](docs/architecture.md) and the
[change history](CHANGELOG.md).
