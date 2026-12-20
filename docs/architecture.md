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
