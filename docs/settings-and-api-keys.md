# Settings and API keys

Phase 1A has no AI key entry or provider connection. Do not paste an API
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

## Appearance and location

The adjacent `primary-ui.json` stores mode, approved shortcut choice, UI scale,
reduced motion, high contrast and up to 16 monitor-relative positions. The display
identifier is a hash of the Qt screen identity. The file follows the same private
write policy. Invalid UI files are preserved, and changes remain temporary until
the issue is corrected. To reset appearance, close MATRIX and move this one file
aside. The permission file remains unchanged.

No location is detected. The Privacy tab requires both coordinates and consent
for one HTTPS request to [Open-Meteo](https://open-meteo.com/en/docs). The
service sees the request IP and coordinates rounded to one decimal place.
The response supplies current conditions and five daily high/low pairs.
The dashboard keeps this snapshot until cleared or closed. No automatic refresh,
geolocation lookup or persistent weather cache is used. Requests time out after
seven seconds and redirects are refused. Cancelling cannot retract information
already sent. Weather data is attributed to Open-Meteo under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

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
