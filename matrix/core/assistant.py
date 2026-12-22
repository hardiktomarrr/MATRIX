"""One active AI operation per session. Only immutable display snapshots cross into Qt."""

import asyncio
from dataclasses import replace
from pathlib import Path
from threading import Lock
from time import monotonic, time

from matrix.core.events import AssistantChanged, EventBus
from matrix.providers.base import SECRET_PATTERN, Failure, Provider, Request, Status
from matrix.providers.profile import Connection, Profile
from matrix.providers.registry import Registry
from matrix.security.keyring import SecretUnavailable
from matrix.security.vault import access

MESSAGES = {
    Status.MISSING: "No AI provider connected. Open AI settings to connect one.",
    Status.REJECTED: "Key rejected. Cloud AI paused. Replace or retest the key in Settings.",
    Status.LIMITED: "Quota or rate limit reached. Retry later or use local Ollama.",
    Status.OFFLINE: "Network error or timeout. Check the connection and endpoint.",
    Status.MODEL: "Model unavailable. Check the model name in Settings.",
    Status.BLOCKED: "Cloud text is disabled. Review Privacy and AI settings.",
    Status.INVALID: "Incomplete or invalid response. Check the endpoint and model.",
}


class Assistant:
    def __init__(self, bus: EventBus, path: Path, *, registry=None, vault=access, voice=None):
        self.bus = bus
        self.path = path
        self.registry = registry or Registry()
        self.vault = vault
        self.voice = voice
        self.view = AssistantChanged()
        self._lock = Lock()
        self._loop = None
        self._busy = False
        self._task = None
        self._reading = False
        self._network = False
        self._disable = False
        self._read_only = False
        self._cancel = False
        self._voice_context = None

    def publish(self, **changes):
        self.view = replace(self.view, **changes)
        self.bus.publish(self.view)

    async def open(self):
        try:
            profile = await asyncio.to_thread(Profile.load, self.path)
            # A previous successful check is historical, not proof of connectivity now.
            for conn in profile.connections:
                if conn.last == Status.CONNECTED:
                    profile = profile.update(replace(conn, last=Status.UNVERIFIED), select=False)
            self.view = replace(self.view, profile=profile)
        except (ValueError, OSError):
            self._read_only = True
            self.view = replace(self.view, notice="Check primary-ai.json. AI settings unavailable.")
        with self._lock:
            self._loop = asyncio.get_running_loop()
        self.publish(operation="ready")

    def occupied(self):
        with self._lock:
            return self._busy

    def submit(self, operation, options=None, *, secret="", prompt="", spoken=False, follow=False):
        """Direct call from the UI. No credential-bearing signal or command queue."""
        with self._lock:
            if self._busy or not self._loop or self._read_only:
                return False
            self._busy = True
            self._cancel = False
            self._loop.call_soon_threadsafe(
                lambda: self._start(operation, options, secret, prompt, spoken, follow)
            )
            return True

    def _start(self, *args):
        self._task = asyncio.create_task(self._execute(*args))

    def interrupt(self, *, disable=False):
        if self.voice:
            self.voice.stop()
        with self._lock:
            if self._loop is None or self._read_only:
                return
            if disable:
                self._disable = True
            self._cancel = True
            if self._busy:
                self._loop.call_soon_threadsafe(self._interrupt_pending)
            elif disable:
                self._busy = True
                self._loop.call_soon_threadsafe(lambda: self._start("disable", None, "", ""))

    def _interrupt_pending(self):
        if self._task and (self._network or self._reading):
            self._task.cancel()

    async def close(self):
        with self._lock:
            self._loop = None
        if self._task and not self._task.done():
            self._interrupt_pending()
            await self._task

    async def _save(self, profile):
        self.view = replace(self.view, profile=profile)
        await asyncio.to_thread(profile.save, self.path)

    async def _execute(self, operation, options, secret, prompt, spoken=False, follow=False):
        previous_transcript = self.view.transcript
        if operation != "chat":
            self._voice_context = None
        self.publish(busy=True, operation=operation, notice="")
        try:
            if operation == "enable":
                await self._save(replace(self.view.profile, cloud=True))
                self.publish(notice="Cloud enabled. Each provider requires consent.")
            elif operation == "chat":
                await self._chat(prompt, spoken=spoken, follow=follow)
            elif operation != "disable":
                await self._settings(operation, options, secret)
        except asyncio.CancelledError:
            notice = "Stopped. Any partial response is incomplete."
            if operation == "chat" and self.view.transcript != previous_transcript:
                self.publish(notice=notice, transcript=self.view.transcript + "\n" + notice)
            else:
                self.publish(notice=notice)
        except Failure as failure:
            self.publish(notice=MESSAGES[failure.status])
            self._speak_error(spoken, MESSAGES[failure.status])
        except SecretUnavailable:
            self.publish(notice="Keyring unavailable. Unlock Secret Service and retry.")
            self._speak_error(spoken, self.view.notice)
        except OSError:
            self.publish(notice="Settings could not be saved. Check folder permissions.")
            self._speak_error(spoken, self.view.notice)
        except Exception:
            self.publish(notice="Operation unverified. Review AI settings and retry.")
            self._speak_error(spoken, self.view.notice)
        finally:
            self._network = False
            # Decide whether to release admission under the same lock used by
            # interrupt(). A disable request must never be lost at turn completion.
            with self._lock:
                disable = self._disable
                if not disable:
                    self._busy = False
                    self._task = None
            if disable:
                try:
                    await self._save(replace(self.view.profile, cloud=False))
                    self.publish(notice="Cloud disabled.")
                except (OSError, ValueError):
                    self.publish(notice="Cloud off for this session. Could not save the change.")
                finally:
                    with self._lock:
                        self._busy = False
                        self._disable = False
                        self._task = None
            self.publish(busy=False, cloud_active=False)

    async def _read(self, opt):
        self._reading = True
        try:
            return await self.vault(opt, "read")
        finally:
            self._reading = False

    async def _settings(self, operation, opt, secret):
        profile = self.view.profile
        previous = profile.get(opt.provider)
        if operation == "remove":
            if previous.stored:
                await self.vault(previous.options, "remove")
            await self._save(
                profile.update(
                    Connection(replace(previous.options, acknowledged=False)), select=False
                )
            )
            self.publish(
                mask="", masked_provider=None, notice="Key removed. Provider disconnected."
            )
            return
        if previous.stored and previous.options.base_url != opt.base_url:
            self.publish(notice="Remove the saved key before changing the endpoint.")
            return
        if not opt.local and not opt.acknowledged:
            self.publish(notice="Acknowledge the provider disclosure before connecting.")
            return
        if secret and (
            not 5 <= len(secret) <= 512
            or not secret.isascii()
            or not secret.isprintable()
            or " " in secret
        ):
            self.publish(notice="Check the key format and try again.")
            return
        key = None if opt.local else secret or (await self._read(opt) if previous.stored else None)
        if not opt.local and not key:
            if previous.stored:
                await self._save(profile.update(Connection(opt), select=False))
                self.publish(mask="", masked_provider=None)
            raise Failure(Status.MISSING)
        if key and (key in opt.model or key in opt.base_url):
            self.publish(notice="Remove credentials from the model and endpoint fields.")
            return
        if operation == "mask":
            self.publish(mask="••••" + key[-4:], masked_provider=opt.provider)
            return
        tested = operation == "test"
        if tested:
            try:
                await self._stream(Request(opt, "Reply OK.", allow_fallback=False), key, test=True)
            except Failure as failure:
                if not previous.stored:
                    # A failed first test records only non-secret status. The user
                    # must explicitly choose Save to keep an unverified credential.
                    await self._record(
                        Connection(opt),
                        failure.status,
                        select=profile.get().status == Status.MISSING,
                    )
                elif not secret or failure.status == Status.REJECTED:
                    await self._record(previous, failure.status)
                raise
        if secret and not opt.local:
            await self.vault(opt, "save", secret)
        status = Status.CONNECTED if tested else Status.UNVERIFIED
        conn = Connection(
            opt, not opt.local, status, int(time()) if tested else 0, previous.paused and not tested
        )
        await self._save(profile.update(conn))
        message = "Connection successful. Settings saved." if tested else "Saved · Unverified."
        if conn.paused:
            message += " Calls paused until a successful test."
        self.publish(
            mask="••••" + key[-4:] if key else "", masked_provider=opt.provider, notice=message
        )

    async def _record(self, conn, status, *, select=False):
        updated = replace(
            conn, last=status, checked=int(time()), paused=conn.paused or status == Status.REJECTED
        )
        await self._save(self.view.profile.update(updated, select=select))

    async def _stream(self, request, key, *, test=False, spoken=False):
        if self._cancel:
            raise asyncio.CancelledError
        opt = request.options
        if not opt.local:
            if not key:
                raise Failure(Status.MISSING)
            if not (self.view.profile.cloud and opt.acknowledged and opt.text):
                raise Failure(Status.BLOCKED)
        turn = None
        if self.voice and not test:
            turn = self.voice.begin(force=True) if spoken else self.voice.begin()
        self._network = True
        self.publish(cloud_active=not opt.local)
        start = self.view.transcript
        answer = ""
        last = 0
        try:
            async for part in self.registry.stream(request, key, cloud=self.view.profile.cloud):
                if self._cancel:
                    raise asyncio.CancelledError
                if not test:
                    answer += part
                    if turn:
                        self.voice.feed(turn, part)
                    if monotonic() - last > 0.04:
                        self.publish(answer=answer, transcript=start + answer)
                        last = monotonic()
            if not test:
                self.publish(answer=answer, transcript=start + answer)
                if turn:
                    self.voice.feed(turn, "", final=True)
                    turn = None
        finally:
            if turn:
                self.voice.stop(turn)
            self._network = False
            self.publish(cloud_active=False)

    def _speak_error(self, spoken, notice):
        if spoken and self.voice and not self._cancel:
            self.voice.speak_notice(notice)

    @staticmethod
    def _context_identity(opt):
        return opt.provider, opt.model, opt.base_url

    def _remember_voice(self, spoken, opt, prompt, key):
        if spoken and self.view.answer:
            pair = (prompt, self.view.answer)
            if all(
                len(t) <= 2048 and not SECRET_PATTERN.search(t) and (not key or key not in t)
                for t in pair
            ):
                self._voice_context = (self._context_identity(opt), pair)

    async def _chat(self, prompt, *, spoken=False, follow=False):
        if self.voice:
            self.voice.stop()
        profile = self.view.profile
        conn = profile.get()
        opt = conn.options
        previous = self._voice_context if spoken and follow else None
        self._voice_context = None
        self.publish(answer="", local=opt.local)
        if not prompt.strip() or len(prompt) > 8192 or SECRET_PATTERN.search(prompt):
            self.publish(notice="Enter a message without credentials (up to 8192 characters).")
            self._speak_error(spoken, self.view.notice)
            return
        key = await self._read(opt) if conn.stored else None
        if key and key in prompt:
            self.publish(notice="Remove the credential before sending.")
            self._speak_error(spoken, self.view.notice)
            return
        history = self.view.transcript[-32768:]
        start = (history + "\n\n" if history else "") + f"You   {prompt}\n"
        self.publish(transcript=start + "MATRIX   ", answer="", local=opt.local)

        def context_for(options):
            if previous and previous[0] == self._context_identity(options):
                return previous[1]
            return None

        request = Request(opt, prompt, context=context_for(opt))
        try:
            if conn.paused:
                raise Failure(Status.REJECTED)
            await self._stream(request, key, spoken=spoken)
        except Failure as failure:
            status = failure.status
            if status != Status.BLOCKED and (conn.stored or opt.local):
                await self._record(conn, status)
            why = MESSAGES[status]
            if self.view.answer or opt.local or not request.allow_fallback:
                self.publish(notice=why, transcript=self.view.transcript + "\n" + why)
                self._speak_error(spoken, why)
                return
            local = profile.get(Provider.OLLAMA).options
            self.publish(
                notice=why + " Checking local Ollama…",
                local=True,
                transcript=start + why + "\nOllama   ",
            )
            try:
                await self._stream(
                    Request(local, prompt, allow_fallback=False, context=context_for(local)),
                    None,
                    spoken=spoken,
                )
            except Failure:
                reason = why + " Local fallback unavailable."
                self.publish(
                    notice=reason,
                    transcript=(
                        self.view.transcript + "\n" + reason if self.view.answer else start + reason
                    ),
                    local=False,
                )
                self._speak_error(spoken, reason)
            else:
                self._remember_voice(spoken, local, prompt, None)
                self.publish(notice=why + " Answered locally by Ollama.")
        else:
            await self._record(conn, Status.CONNECTED)
            self._remember_voice(spoken, opt, prompt, key)
            self.publish(notice="Local Ollama" if opt.local else "")
