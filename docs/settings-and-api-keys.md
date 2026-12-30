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

**Allow cloud access** controls AI requests across both modes. Text is the
only supported AI data class. Audio, camera and screen controls stay disabled.
Testing a cloud connection requires the global switch, Text permission and
the disclosure checkbox. The request includes authentication, the model and
the short prompt “Reply OK” and MATRIX's identity instructions. A successful
text stream saves the connection.
A failed first test leaves the key unsaved. Choose **Save** to retain an
unverified key. A rejected key stays paused until a successful retest.
Hold **Hold to show** to reveal a newly entered value for at most five seconds.
Saved keys display only their last four characters. To replace a key, enter
the new one and test or save. **Remove key** deletes the saved credential and
disconnects the provider. It does not revoke the key at the provider.

## Chat and recovery

Text and speech use one router. A model request includes MATRIX's identity,
the configured owner's name, the current message, and relevant recent
exchanges or excerpts from the same provider endpoint. It may also include
up to three relevant saved facts. The provider sees only text. For supported
ambiguous requests, it can suggest a tool from a limited list. The desktop
shows the resolved target and requires confirmation before executing that
proposal. Switching interfaces preserves the stream.
Turning cloud access off cancels active cloud AI requests.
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
in the adjacent `primary-mic.json`. Raw microphone data stays in process
memory. The global switch is stored in the adjacent `primary-ai.json` along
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

## Owner and memory storage

The bundled owner profile identifies Hardik Tomar as MATRIX's primary owner.
An optional `primary-owner.json` in the profile directory can override the
display names using the string fields `full_name` and `given_name`. The
owner profile provides conversational identity. Linux permissions and the
app's confirmation controls authorize desktop operations.

`primary-memory.sqlite3` holds explicitly saved facts and any observations
made with automatic storage enabled. `primary-conversation.sqlite3` holds
completed model exchanges when **Settings → Memory** enables restoration.
The databases use owner-only permissions and are created on the first saved
entry. Disabling automatic storage pauses new disk writes to conversation
history and automatic memories. Explicit recall and memory commands remain
available. “New conversation” clears the saved chat after confirmation.
“Forget <topic>” removes a saved fact after confirmation.
