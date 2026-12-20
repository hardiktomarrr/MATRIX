# Phase 0 architecture

MATRIX is a new Python package for one primary profile per Linux account.
The delivery baseline is MATRIX Linux Mint SRS v1.1, sections 3, 4 and 15.

## Startup and ownership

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

The package namespaces for providers, audio, perception, tools and memory are
reserved for their implementation phases. No provider, model, sensor stream,
action or persistent memory service starts here. Provider contracts and mock
integration tests belong with the first provider in Phase 1. Policy tests
belong with the controlled actions in SRS Phase 2.

Phase 1 is split into UI and modes (1A), settings and streamed text (1B),
and voice (1C). AT-012, AT-013 and AT-015 require voice before Phase 1
can close. Later milestones follow the numbering in SRS section 15.

## Phase 1A implementation and evidence

The mode manager owns the two surfaces and one shared interaction object.
The health inspector remains separate from assistant state. Changing modes
shows or hides the surfaces and starts or stops dashboard sampling. It never
replaces the orchestrator. Main-thread Qt timers animate the visible core.
The static dial and backdrop are cached. Reduced motion stops the core timer.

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
AT-012 and AT-013 acceptance therefore remains open. The current shortcuts
and dock show recognized applications without running them. Configurable
launch actions, scheduling and the persistent audit history belong with
their respective later services.
