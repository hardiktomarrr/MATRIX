# MATRIX for Linux Mint

Phase 0 starts a local system health overlay. **Run checks** refreshes diagnostics.
**Quit** ends the session. Drag the header to move the window where the desktop allows it.
The interactive orb, dashboard, voice, provider connection and desktop actions are future work.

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
No API key, optional model or network access is needed at runtime.

## Permissions and checks

- The microphone, camera, screen sharing, memory and cloud are off. Startup never
  captures media, sends a provider request or opens a keyring collection.
- Secret Service detection checks the D-Bus name owner. If unavailable, check
  that the desktop keyring service is running and that `gdbus` is installed.
- Audio checks look for sounddevice and the PortAudio library. Playback and
  recording remain untested. SQLite runs a query in a temporary in-memory database.
- On X11, MATRIX requests a translucent topmost window. Wayland and unknown
  sessions get a standard frameless window and a notice. Screen capture, global
  input and window control remain unavailable in Phase 0.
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
desktop, launch MATRIX, verify the session notice and disabled sensors, select
**Run checks**, wait for **Idle**, then select **Quit**.

See [Architecture and verification](docs/architecture.md) and the
[change history](CHANGELOG.md).
