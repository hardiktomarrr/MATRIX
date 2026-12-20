# Settings and API keys

The Phase 0 overlay has no key entry or cloud connection. Do not paste an API
key into the terminal, a configuration file, a test or a bug report.

## Primary profile

MATRIX looks for `$XDG_CONFIG_HOME/matrix/primary.json` or, when the XDG path
is missing or relative, `~/.config/matrix/primary.json`. The only permitted fields
are boolean permissions for `microphone`, `camera`, `screen`, `memory` and `cloud`.
Missing values default to false. No capability is activated by the foundation.
A clean startup creates no profile. The preferences writer replaces the file
atomically with owner-only access (0600) and creates a private directory (0700).

If the overlay reports invalid preferences, check ownership and permissions.
Move the invalid file aside, then run checks again. A missing file restores
all defaults. Removing the profile file does not delete keyring entries.

## Secret Service

The worker-only wrapper selects the Linux Secret Service backend explicitly.
The service name is `matrix-mint-assistant.primary`, with separate accounts
for Gemini and OpenAI-compatible credentials. The wrapper supports saving,
replacing, reading, masking and removing a key. Display masking reveals at
most the last four characters. Errors leave storage unavailable without any
file fallback. If an operation fails, check the desktop keyring and unlock
it through the operating system.

Startup checks only whether the session bus has an owner for
`org.freedesktop.secrets`. A detected service does not establish that the
collection is unlocked or that a provider accepts a key.

MATRIX writes structured diagnostics to standard error using fixed event codes
and a per-session correlation ID. It discards exception messages, arguments and
tracebacks from its diagnostic output. It creates no crash report files.
Test scans use a new random marker on each run. Live provider verification,
first-connection disclosure, cloud controls and the full AT-017 scan after
provider use remain part of Phase 1.
