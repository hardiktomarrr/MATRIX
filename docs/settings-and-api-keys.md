# Settings and API keys

## Connect a provider

Open **Settings → AI Provider** from either view. Put credentials only in the
masked API key field. Never paste them into chat, source code or a bug report.

| Provider | Setup |
| --- | --- |
| [Gemini](https://ai.google.dev/api/generate-content) | Choose an available model ID. MATRIX sends the key in the authentication header to Google's fixed Gemini endpoint. |
| [OpenAI-compatible](https://developers.openai.com/api/reference/resources/chat) | Enter the provider's API root including the version prefix, for example `https://api.openai.com/v1`. MATRIX appends `/chat/completions`. Pick a streaming model supported by that endpoint. |
| [Ollama](https://docs.ollama.com/api/chat) | Run an existing local installation on `127.0.0.1:11434`. Choose a local model tag or leave it empty for automatic selection. No API key is used. |

The editable defaults are [Gemini 3.8 Flash](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash)
and [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini).
Availability depends on your account. For a custom endpoint, verify who operates
it before entering a key. HTTPS is required except for explicit IPv4 loopback.
URLs containing credentials, query strings or fragments are rejected. Remove
the old key before changing the endpoint. A new endpoint requires fresh consent.

**Allow cloud access** controls AI and weather across both modes. Text is the
only supported AI data class. Audio, camera and screen controls stay disabled.
Testing a cloud connection requires the global switch, Text permission and
the disclosure checkbox. The request includes authentication, the model and
the short prompt “Reply OK.” A successful text stream saves the connection.
A failed first test leaves the key unsaved. Choose **Save** to retain an
unverified key. A rejected key stays paused until a successful retest.
Hold **Hold to show** to reveal a newly entered value for at most five seconds.
Saved keys display only their last four characters. To replace a key, enter
the new one and test or save. **Remove key** deletes the saved credential and
disconnects the provider. It does not revoke the key at the provider.

## Chat and recovery

Typed and fresh spoken requests send only the current message. In Wake word
mode, the optional eight-second voice follow-up can send one preceding
successful spoken question and reply as text context to the same provider/model/endpoint.
The visible transcript is a bounded session history, cleared on exit.
The model receives no desktop tools, raw audio, other media or profile fields. Switching modes preserves the stream.
Turning cloud access off cancels active cloud work and clears weather.
Cancellation cannot retract information already sent.

| Status | Next action |
| --- | --- |
| Not configured | Open AI settings and choose a provider. MATRIX tries local Ollama if available. |
| Unverified | Test the saved connection. Startup never contacts the provider to revalidate a prior success. |
| Connected | A text stream succeeded for this session. |
| Key rejected | Cloud calls to the affected provider are paused. Check the key and permissions, then retest. |
| Rate limited | Check quota or wait before trying again. Automatic retries are bounded. |
| Offline | Check connectivity, the endpoint and the 3–120 second timeout. |
| Service unavailable | The provider encountered a server error. MATRIX retries before asking you to retry or choose another model. |
| Model unavailable | Verify the model ID and account access, or install the local model separately. |
| Cloud off | Check global cloud access and the text permission. Ollama remains local. |
| Invalid response | Check streaming protocol support. Incomplete responses are never marked successful. |

With no usable cloud connection, MATRIX tries the configured local Ollama
model, or the first compatible installed model when none is selected. It
checks model metadata and skips remote models. No model is downloaded.
A partial cloud response is never silently continued by a different model.
If local inference is unavailable, the transcript reports the limitation.

## Primary profile

MATRIX looks for `$XDG_CONFIG_HOME/matrix/primary.json` or, when the XDG path
is missing or relative, `~/.config/matrix/primary.json`. The only permitted fields
are boolean permissions for `microphone`, `camera`, `screen`, `memory` and `cloud`.
Missing values default to false. The legacy cloud field does not grant network
access. Microphone mode, follow-up and optional spoken interruption are stored
in the adjacent primary-mic.json. Neither raw microphone data nor voice
context is saved. The global switch is stored in the adjacent `primary-ai.json` along
with the active provider, models, base URL, timeouts, text and disclosure
settings, keyring reference flags, last check and authentication pause.
This file contains no key material. A malformed AI profile disables AI
operations until corrected. Close the app before repairing a profile.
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

No location is detected. The Privacy tab requires global cloud access, coordinates and consent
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
Test scans use a new random marker on each run. Only transient process
memory and private pipes carry the key between the form, Secret Service
and the authenticated request. The helper uses a 20-second timeout. No
credential is passed on the command line or through environment variables.
