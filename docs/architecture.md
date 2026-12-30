# MATRIX architecture

MATRIX is a new Python package for one primary profile per Linux account.
The delivery baseline is MATRIX Linux Mint SRS v1.1, sections 3, 4 and 15.

## Foundation and startup

1. The entry point creates one QApplication. It checks the desktop environment
   and Qt platform before selecting overlay flags. Wayland evidence takes
   precedence over X11 display variables, including when Qt uses XWayland.
2. One session supplies capabilities and a correlation ID. A Qt bridge and
   health overlay live on the main thread. The session orchestrator runs a
   dedicated asyncio loop on its own thread.
3. One ThreadPoolExecutor worker checks local dependencies. Only one check
   can be admitted at a time. Repeated refresh requests cannot build a backlog.
   The D-Bus probe has a 1.5-second subprocess timeout. The overall check has
   a three-second deadline. A late worker result is discarded. Retry becomes
   available when the worker finishes.
4. The event bus holds the most recent health and state snapshots, at most
   two pending events and one queued Qt wake-up. The bridge drains them on
   the main thread. Snapshot coalescing is unsuitable for ordered transcript
   fragments or confirmations. Those require separate delivery in later phases.
5. Quitting cancels the asyncio task independently of diagnostic events. The
   process waits for the worker after leaving the Qt loop. Python cannot
   forcibly cancel a running native thread.

## Requirements and evidence

| SRS | Implementation | Verification |
| --- | --- | --- |
| §2.2, FR-UI-007, AT-008 | Session detection and conservative fallback | Capability cases, window flags and fallback notice |
| §3.2, §13.3, NFR-PERF-001 | Event bus, orchestrator and Qt bridge | Main-thread delivery, burst coalescing, timeout, retry and cancellation |
| §4.2, §12, FR-SET-003, AT-017 | Preferences, Secret Service, diagnostic filter | Private file modes, backend failure, masking, removal and marker scans |
| §11.1, NFR-REL-001 | Local health checks | Missing dependencies, invalid profile, unresponsive D-Bus and startup checks |
| NFR-TEST-001 | Ruff, pytest-qt and CI | Import every module, launch, refresh and quit in a child process |

These checks cover the foundation portions of the listed requirements.
The full AT-008 and AT-017 scenarios remain open pending a live Wayland session
and actual provider use respectively.

## Desktop verification · 2026-12-20

Linux Mint 22.3 Cinnamon, Python 3.12.3, Qt xcb. The visible window reached
Idle, Cinnamon reported `_NET_WM_STATE_ABOVE`, and the application completed
a refresh and exited normally. The desktop reported a Secret Service owner.
No credentials were accessed. Qt offscreen tests also exercised a simulated
Wayland session. Native Wayland behavior, live keyring operations and Python
3.11 execution remain unverified locally.

## Delivery boundary

The perception namespace remains reserved for later phases.
The tool namespace implements controlled actions in SRS Phase 2.

Phase 1 is split into UI and modes (1A), settings and streamed text (1B),
and voice (1C). AT-012, AT-013 and AT-015 require voice before Phase 1
can close. Later milestones follow the numbering in SRS section 15.

## Phase 1A implementation and evidence

The mode manager owns the two surfaces and one shared interaction object.
The health inspector remains separate from assistant state. Changing modes
shows or hides the surfaces and starts or stops dashboard sampling. It never
replaces the orchestrator. Main-thread Qt timers animate the visible core.
The backdrop and individual orb layers are cached. Reduced motion stops the core timer.

The desktop worker loads the UI profile and recognized desktop entry names,
samples psutil and reads volume through fixed, time-limited pactl calls. It
coalesces requests to one sample and one pending preferences snapshot. Closing
flushes the last preferences change. The X11 shortcut listener uses a separate
connection with a passive grab for the chosen combination and lock-key variants.
It reports conflicts and releases the grab on disconnect. Wayland and unknown
sessions skip the grab and show a standard frameless window.

The weather adapter uses Qt's asynchronous network API. It rejects redirects,
limits the reply buffer, and disposes of cancelled replies. Both views share
the cloud activity flag. Recent Activity contains at most three local UI events
and is never written to disk.

| Requirement | Phase 1A evidence |
| --- | --- |
| FR-UI-001, 002, 007, 008 | Orb controls, menu, edge snapping, seven animation states, reduced motion and timer lifecycle tests |
| FR-UI-004, 009 | Keyboard shortcuts, interface settings, alternate modes on three process launches, profile and display offset tests |
| FR-UI-005, 010 | Same interaction object, task and transcript retained during mode changes, sensor and cloud indicators, stop controls |
| FR-UI-006, AT-011 | Dashboard region and missing-data tests, resized header input and visual review on Cinnamon |
| FR-SEC-004 | Weather consent, cancellation, input bounds and response validation without a live network call |

On 2026-12-20, Cinnamon X11 reported the orb above other windows at 1440 × 900
logical pixels and 2× display scale. Ctrl+Alt+M switched to the dashboard with
a test task active. The header switched back. CPU, RAM, battery, local link
and volume readings were observed. A 2.5-second idle sample measured 2.7% of
one CPU core after reducing idle animation frequency. This is a short local
measurement. No hardware-independent performance threshold is inferred.

Native Wayland, physical multi-monitor transitions and live forecast responses
remain unverified. Idle click-through (FR-UI-003, Should) is deferred. Voice
switching, microphone activation and live waveforms await Phase 1C. Full
AT-012 and AT-013 acceptance therefore remains open at that milestone. The Phase 1A shortcuts
and dock showed recognized applications. Configurable
launch actions, scheduling and the persistent audit history belong with
their respective later services.

## Phase 1B implementation and evidence

The orchestrator owns one assistant on its asyncio loop. Admission allows one
operation at a time. Stop and cloud revocation use a separate control path.
A typed AssistantChanged snapshot includes the cumulative transcript and
current status. The event bus can coalesce an intermediate update without
losing tokens. The bridge updates both views on the Qt main thread. Transcript
rendering uses plain text and never interprets provider output as instructions.

Each adapter implements the text streaming contract. Gemini and OpenAI-compatible
servers use server-sent events. Ollama uses newline-delimited JSON. HTTPX uses a
per-call deadline, disabled redirects and no environment proxies. HTTP 429
permits at most two retries before output. The decoder rejects malformed,
oversized or incomplete streams. Only confirmed local Ollama models are
eligible for fallback. API keys are isolated by provider and endpoint. Requests
for Secret Service run in a time-bounded helper, with no plaintext file fallback.

| SRS | Phase 1B evidence |
| --- | --- |
| FR-SET-001–003, AT-017 | Mask and reveal controls, keyring lifecycle, endpoint binding and generated-marker scans of profile files, logs, exception output and UI snapshots |
| FR-SET-004–006, AT-014 | Three adapter contracts, consent and payload checks, local fallback and no-provider behavior |
| FR-SET-007–008, FR-OFF-004, AT-016 | Rejection pause across restart, 429 backoff, deadline expiry, cancellation, disabled cloud and malformed streams |
| FR-UI-005, AT-012, AT-015 | Text stream continues across both modes with a shared transcript. Voice and live-provider acceptance remain pending. |

On 2026-12-20 an isolated D-Bus session and temporary GNOME Keyring verified
save, read, replacement, removal and a plaintext marker scan. A separate
offscreen run exercised the application against a loopback HTTP server with
that isolation. The first chunk appeared in the orb, the dashboard received
the second, and a 401 prevented a subsequent cloud request. No personal
keyring or external provider was used. Live-provider verification was
explicitly left pending. The test server and generated markers are absent
from the installed app.


## Deep Teal redesign · 2026-12-21

The visual reference is the supplied Deep Teal HTML. The existing PyQt6 views
retain the regions and controls in FR-UI-001–010. Both projections share a
single main-thread motion model. An elapsed-time clock advances independent
orbital angles, plasma flow and breathing. Eased state parameters change the
speed, radial spacing, light and core scale without resetting the angles.
Only the visible view advances the clock. Reduced motion stops it entirely.

The assistant bridge marks a pending message as thinking and streamed text
as processing. Completion, cancellation and failed requests update the same
interaction object. Speech and listening use the existing audio level field
with a fast attack and a slower release. Live speech levels now arrive from the local playback worker. The source-only
preview can use manual input. Text tokens never stand in for speech levels.

Qt paints cached vector layers on an OpenGL surface when a desktop context
can be created. The same painter supports software rendering. The dashboard
positions the core over the viewport using the scene transform so zoom and
scrolling keep it centered without repainting the dashboard every frame.
The Core timers target 50 ms idle and 32 ms active with OpenGL, or 66 ms
and 40 ms with software painting.

Space Grotesk was instantiated at weight 700 from the Google Fonts variable
font. Space Mono Regular is bundled unchanged. The licenses are included in
the installed package under `matrix/ui/fonts`. Ubuntu comes from Linux Mint.

### Verification

On Cinnamon X11 at 1440 × 900 logical pixels and 2× display scale, the app
started with temporary preferences, expanded the orb, switched modes, opened
the transcript, settings and health, applied reduced motion and high contrast,
switched back and exited. The default shortcut was already occupied in this
session. The UI reported the conflict. Menu and header switching worked.

| Visible view | Idle sample | CPU usage as a fraction of one core | Median frame interval |
| --- | --- | --- | --- |
| Orb | 2.6 s | 3.8% | 50.08 ms |
| Full Interface | 4.2 s | 8.8% | 50.05 ms |

These are short local observations. The 107-test suite passed both on the
desktop and with offscreen Qt, including mock streaming, error handling,
a frozen software frame and shared motion across modes. Live audio, an
external AI provider and a native Wayland session remain unverified.

## Local speech integration

The assistant forwards new verified reply deltas to a bounded voice controller.
An isolated persistent inference process owns the selected model and caches its
reference. A playback thread consumes PCM blocks and publishes lifecycle and RMS
observations through typed Qt events. The mode manager applies speaking state
and the existing continuous motion model handles smoothing. Mode switching
keeps the same controller. Preferences are stored independently of credentials.


## Offline microphone and spoken turns

The microphone controller owns a dedicated input thread and a bounded
PortAudio callback queue. Rate conversion and CPU keyword spotting, VAD and
Whisper recognition happen on the worker. The stream closes before decoding
and admission to the provider. An activation generation discards stale results
after mute, cancellation, mode change or shutdown. Device errors stop capture
and require explicit retry. Profile writes run on the worker.

MicChanged and MicLevel snapshots are independently coalesced by the existing
EventBus. Both UI modes project one shared interaction state. Recognized text
is submitted directly to the existing thread-safe assistant admission method
only after a successful local command capture. Text and microphone turns now
share the role-structured conversation service described below. Exact UI mode
switches use a separate typed Qt signal and local
stop uses the existing interrupt path. During generation/playback, input is
closed unless the user explicitly opts into the dedicated stop detector.
No raw audio enters the provider abstraction or persisted preferences.

FR-VOI-001 activation modes, FR-VOI-002 cancellation and FR-VOI-004 transcript
display are covered by microphone service, provider, UI and installed-model
tests. Consequential-tool spoken transparency is supplied by the Phase 2 runtime.

## Phase 2 controlled actions

Direct typed and recognized speech inputs enter the same assistant admission
path. An explicit local command grammar derives one structured plan before
provider routing. Display text, transcripts, filenames and window titles
stay outside the command interpreter. The separate model selector uses
structured proposals and local validation.

Each registered manifest declares parameter schema, capability, supported
session types, impact, preconditions, deadline, verification, handler and
optional undo. The runtime resolves the target locally and creates an immutable
invocation with its own ID. Policy derives confirmation requirements from the
registered impact. Session-bound one-time confirmation IDs expire after 45
seconds, are bound to that exact plan and are consumed before dispatch.
Only the trusted Qt controls resolve the pending decision. Model output and
spoken affirmative phrases cannot satisfy it. Confirmation cards survive
mode switches and the stop path cancels pending and cancellable running work.

Native commands use a fixed executable allowlist, individual arguments, bounded
output and deadlines. GIO receives only validated system desktop entries or
approved directory and HTTP(S) addresses. X11 window targets bind window ID,
PID, class and displayed title; the running MATRIX process is excluded.
Window results use window manager state or absolute frame geometry. The
MPRIS adapter binds one player to its unique D-Bus name. Volume and brightness
read back the native state. Screen-lock and browser handoff uncertainty is
explicit when reliable confirmation is unavailable.

Files are constrained to named home directories. Directory descriptors are
opened without following symbolic links and the selected item's identity is
checked again after approval. The Linux no-overwrite rename operation moves
items into a private freedesktop Trash and creates matching metadata. Restore
uses the same non-overwrite operation on the remembered item. A dispatched
atomic filesystem move is allowed to return its observed result if interrupted.
Cross-filesystem trash operations fail safely.

The local history records fixed tool and policy metadata, excluding raw
requests, target values, credentials and audio. A high-impact action requires
the pending and approving decisions to be recorded before dispatch, with a
confirmed history-clear command as the recovery path for a damaged history.
The history is bounded to 100 entries and a 30-day window, pruned on writes.
The routine audit view remains a later milestone.

| SRS | Phase 2 evidence |
| --- | --- |
| FR-AI-001–002, FR-SEC-003 | Registered schemas, explicit intent routing, hostile provider output isolated from execution, bounded native argv |
| FR-SEC-001–002, FR-UI-004, FR-UI-010, FR-VOI-003, AT-002, AT-003 | Immutable target, one-time and expiring confirmation, cancellation and replay tests, trusted buttons in both modes and spoken plans |
| FR-OS-001, AT-001 | Installed entry resolution, native launch of Calculator with new process observed, Firefox resolution, spoken-command admission |
| FR-OS-002, AT-008, AT-012 | Native X11 focus, minimize, restore, maximize, snap left/right and confirmed close of a disposable window; simulated Wayland denial and shared mode state |
| FR-OS-003 | Temporary-file Trash, non-overwriting restore, traversal and symbolic-link rejection, stale-target and directory-preview tests |
| FR-OS-004, FR-OS-005, FR-OS-007 | Confirmed browser handoff, MPRIS and audio read-back, optional brightness, confirmed native lock with explicit uncertainty |
| FR-SEC-005, NFR-TEST-001 | Local bounded history and clearing tests, policy and mock-adapter tests |

On 2026-12-22, Linux Mint Cinnamon X11 at 2880 × 1800 physical pixels
verified the native launch of Calculator and the disposable-window control
sequence. Tests exercised confirmed closure of those newly created windows.
The X11 frame verification accounts for Cinnamon's window decorations and 2×
scaling. File tests used isolated temporary homes and Trash directories.
All 168 offscreen automated tests and Ruff lint/format checks passed.
Live microphone-to-Firefox launch, actual media/backlight changes, screen lock,
and native Wayland remain manual acceptance items. Browser navigation and
external submissions beyond approved URL/search handoff, arbitrary execution,
power/network/Bluetooth reconfiguration, and reminders are outside the
implemented action set.

## Personal assistant intelligence

| Phase | Implementation |
| --- | --- |
| Owner identity and prompts | `core/identity.py` loads the packaged `core/owner.json` and the optional profile override. `providers/base.py` builds role-structured messages. Gemini uses its system-instruction field, and Ollama and OpenAI-compatible providers use a system message. Connection probes, fallback, chat and tool selection share the same prompt builder. |
| Conversation | `core/conversation.py` holds six recent exchanges and up to eighteen compact excerpts. It selects context by destination, topic and follow-up, and caps the recent context sent to a provider at 6,000 characters. SQLite restores recent completed exchanges when enabled in `ui/settings/panel.py`. |
| Long-term memory | `memory/store.py` stores facts with normalized topics, categories, origin and revision. Relevant facts are selected locally, explicit updates replace an existing topic, and deletes require confirmation tied to the observed revision. `memory/database.py` opens private SQLite databases for both stores. |
| Intent and actions | `core/intent.py` identifies local greetings, identity and memory requests, controls and conversation. `tools/intent.py` handles explicit commands. All model proposals come from a small allowlist and require the existing trusted confirmation. `tools/runtime.py` validates targets, dispatches registered actions and reports observations. `tools/desktop.py` resolves Chrome to an installed Google Chrome launcher. |
| Voice and diagnostics | `core/assistant.py` runs one flow for typed and transcribed text. It forwards local replies and verified action outcomes to the existing speech service. The listening and playback workers still drive orb states. `core/orchestrator.py` supplies the existing redacted diagnostic logger. |

Explicit memory uses a separate database from conversation history and works
with automatic storage off. Conversation summaries are extractive and do
not call a provider. The owner profile is included in every model request.
Local greetings and owner identification require no model request.

The regression suite covers provider request roles, personalized offline
replies, Java follow-ups, restoration, memory updates and confirmation, and
Chrome success and failure paths. The installed-model test uses synthesized
speech to exercise local recognition and the shared assistant route.
A native X11 run on 2026-12-29 observed a new Chrome process through the
desktop runtime. Two isolated Qt application launches verified saving DeTix
on the first run and recalling it on the next.

## Focused assistant interface

The full view uses native Qt layout widgets for the shared orb, transcript,
composer, action confirmation and settings. Only the visible view renders
streaming updates, and an unsent draft follows mode switches. The desktop
worker handles appearance persistence. System metrics are sampled when the
user asks for system information. The weather feature has no live UI entry
point.

Typed and spoken YouTube commands use deterministic routing. The existing
browser runtime shows the destination or search terms, then hands the
approved address to the default browser. A browser confirmation can be
accepted while its spoken prompt is still playing. The app records the
handoff and leaves playback selection to the browser.
