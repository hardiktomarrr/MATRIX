# MATRIX for Linux Mint

MATRIX opens as a floating orb on first launch. The orb and Full Interface
share one session. Phase 1A includes desktop metrics, interface settings,
diagnostics and optional weather. AI chat, voice, app launches and desktop
actions are unavailable in this build.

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
The local interface needs no API key or network access. Only a forecast that
you explicitly request uses the internet.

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

## Permissions and checks

- The microphone, camera, screen sharing, memory and cloud are off. Startup never
  captures media, sends a provider request or opens a keyring collection.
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
separate executable has no audio input and is excluded from the installed
package. The normal application has no simulation switch.

See [Architecture and verification](docs/architecture.md) and the
[change history](CHANGELOG.md).
