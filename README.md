# MATRIX for Linux Mint

MATRIX opens as a floating orb on first launch. The orb and Full Interface
share one session. MATRIX recognizes its configured owner, Hardik Tomar, and
shares conversation context and memory across text and voice. It streams
answers through Gemini, OpenAI-compatible endpoints or local Ollama. Local
microphone input and speech output are available from Settings → Voice.
Desktop actions report the result observed by the Linux runtime.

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
For full X11 window controls, install Mint's `wmctrl`, `xdotool` and
`x11-utils` packages if missing. GIO, D-Bus and PulseAudio-compatible `pactl`
are used for app, media and audio actions. Brightness control additionally
requires `brightnessctl` and an accessible backlight.

## Connect and chat

1. Open **Settings → AI Provider** and select a provider. For cloud providers,
   choose a model and paste the key only in the masked API key field. Check
   the selected endpoint, enable **Allow cloud access** and acknowledge the
   disclosure. For local Ollama, select an installed model or leave it blank.
2. Choose **Test connection**. The short test may consume provider quota.
   A successful test selects the provider and saves its settings. **Save**
   also lets you store a connection without verifying it.
3. Close Settings and click the orb or use the full assistant window.
   Type a message and press Enter. The session transcript follows mode changes.
   The provider receives the current message and relevant context from the
   same destination. **Stop** or Escape interrupts a pending response.
   The transcript is visible in the full window and the expanded orb.

See [connection setup and troubleshooting](docs/settings-and-api-keys.md)
for data handling, fallback rules and endpoint changes.

## Personal memory

Try “Hello Matrix,” “Who am I?” or “Who are you?” These work offline.
“Remember that DeTix is my blockchain ticket-booking project” saves a local
fact. “What is DeTix?” recalls it after a restart. Use “Remember DeTix: …” to
update the same topic, “List memories” to see recent facts, and “Forget DeTix”
to remove it after confirming.

Turn on **Settings → Memory → Save recent conversations and preferences on
this device** to restore recent completed conversations after a restart and
learn clear preferences and verified app usage. Automatic storage starts
off. Explicitly saved facts work in either mode. “New conversation” clears
the transcript and saved chat context after confirmation.

## Local voice

Install the optional local neural models once.

```bash
.venv/bin/python -m pip install -e '.[voice]'
.venv/bin/python -m matrix.audio.install piper listening
.venv/bin/python -m matrix
```

Connect an AI provider as above, then open **Settings → Voice → Microphone**.
Choose **Wake word** and say “Hey MATRIX, what time is it?” Voice requests are
transcribed offline and their replies are spoken locally. Wake mode can reopen
an eight-second follow-up window. Speech and text share relevant conversation
context. Local Ollama supports fully local
reasoning if a compatible model is installed. See [Local speech](docs/local-voice.md)
for microphone modes, device troubleshooting and privacy details.

## Personality

MATRIX starts with a little wit. Change it by saying or typing “Be funnier”,
“Less jokes”, “Be serious”, “That was funny”, “Add to your personality that you call
me boss”, “What is your personality” or “Reset your personality”. It changes only
when you ask. It is stored in `primary-personality.json` in the profile folder and is
sent with chat requests to your AI provider. It does not change MATRIX's fixed replies,
such as confirmations and errors.

## Desktop actions (Phase 2)

Say or type one of these requests in either interface. Supported commands are
handled locally and work without an AI provider.

| Action | Example request |
| --- | --- |
| Applications | Open Chrome; Open Firefox; List apps; Launch music |
| X11 windows | List windows; Focus Firefox; Minimize Firefox; Maximize Firefox; Restore Firefox; Snap left Firefox; Close Firefox |
| Files | List files in Downloads; Open folder Documents; Delete Downloads/example.txt; Undo last deletion |
| Media and audio | Pause media; Resume media; Next track; Previous track; Set volume to 40%; Mute volume; Unmute volume |
| System | System information; Set brightness to 60%; Lock screen |
| Browser | Open YouTube; Search YouTube for Java tutorials; Open https://example.org |
| Bus search | Find buses from Delhi to Jaipur on 5 January; Show buses from Pune to Mumbai tomorrow; Open redBus |
| Action history | Action history; Clear action history |

Bus search opens the redBus route page after you confirm it. It does not pass the
date to redBus, so choose the date on the page. MATRIX does not read fares, book
tickets or pay.

Use **List apps** for exact installed system desktop IDs. If several windows
match a name, use the ID shown by **List windows**. Application shortcuts and
the dock launch the same registered actions. Media commands require a single
active MPRIS-compatible player.

Closing a window, moving an item to Trash, locking the screen, opening a web
address or search, forgetting a memory, clearing history, and model-selected
actions require an explicit **Confirm** or **Cancel** click in either mode.
The action card shows its exact target and
consequences and expires after 45 seconds. Escape or **Stop** cancels a pending
action. Spoken requests announce consequential plans and results locally.
Confirmations use trusted UI controls, including keyboard access, and remain
bound to one action during mode switches.

File actions are limited to Desktop, Documents, Downloads, Music, Pictures and
Videos under your home directory. Use explicit relative or absolute paths.
Deletion moves an item to the desktop Trash, including any contents of a
selected folder, using a same-filesystem move. The last verified Trash operation
can be undone in the current session if the original location remains vacant.
Hidden paths, symbolic-link targets, traversal and overwriting are rejected.

Browser commands hand the approved address to the system browser. Say or
type **“Open YouTube”** to open the site, or **“Play [title] on YouTube”** to
open search results and choose a video in the browser. The confirmation shows
the destination or search terms. Use **Edit search** if the microphone
misheard the title. General chat stays within the selected provider's text
interface.
Arbitrary shell commands, software installation, external submissions,
downloads and privilege escalation are unavailable.

Action history stores bounded local metadata (invocation ID, tool, time, impact,
confirmation and outcome) in the private profile. Targets and request text stay
in the active transcript. History retains up to 100 recent entries within a
30-day window and can be cleared through a confirmed command.

## Using the two modes

- Click the orb or press Space to expand or collapse it. Hover for quick controls.
  Right-click, long-press or press Shift+F10 for the menu. Drag to move on X11.
  Snap occurs within 24 logical pixels of a usable screen edge.
- Choose **Switch to Full Interface** in the menu. Return with **Orb Mode**
  in the header. On X11, **Ctrl+Alt+M** switches either way when registration
  succeeds. Settings shows the registration result and alternate combinations.
- The full window keeps the conversation, microphone and Stop control in one
  view. A draft follows you when you switch to the orb.
- Open **Settings** from either mode or press Ctrl+comma. The Interface tab
  offers mode, scale, contrast and motion controls. Apply saves the choice.
  The last selected mode returns at startup. Access diagnostics with
  **System health**. Ask **“System information”** for local CPU, memory and
  battery readings. Quit from the orb menu or close the full window.

## Deep Teal and motion

The two modes share the same breathing core. While MATRIX waits for text, the
rings draw closer and brighten. They spread as the response streams and ease
back to idle when it ends. Click the floating orb to expand its transcript.
**Settings → Interface → Reduce motion** freezes movement while keeping state
and privacy indicators visible.

Space Grotesk Bold and Space Mono Regular ship with MATRIX under their SIL
Open Font Licenses. Body text uses Ubuntu from the desktop. No font downloads
are needed at runtime. Qt uses the same artwork with OpenGL or software painting.

## Permissions and checks

- Microphone, camera, screen sharing, automatic memory and cloud default to off. Startup never
  sends a provider request or opens a keyring collection. Only an explicitly saved
  Wake word mode opens the microphone automatically at subsequent launches.
- Secret Service detection checks the D-Bus name owner. If unavailable, check
  that the desktop keyring service is running and that `gdbus` is installed.
- Audio checks look for sounddevice and the PortAudio library. Playback and
  recording remain untested. SQLite runs a query in a temporary in-memory database.
- On X11, MATRIX requests a translucent topmost window and probes the window
  manager before offering window control. Wayland and unknown sessions get a
  standard frameless window and an explicit window-control limitation. Screen
  capture and global input injection remain unavailable.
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
