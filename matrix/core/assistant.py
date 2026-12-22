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
from matrix.tools.contracts import Outcome, Result, ToolError
from matrix.tools.intent import parse

MESSAGES = {
    Status.MISSING: "No AI provider connected. Open AI settings to connect one.",
    Status.REJECTED: "Key rejected. Cloud AI paused. Replace or retest the key in Settings.",
    Status.LIMITED: "Quota or rate limit reached. Retry later or use local Ollama.",
    Status.OFFLINE: "Network error or timeout. Check the connection and endpoint.",
    Status.UNAVAILABLE: "Provider unavailable. Retry or select another model in Settings.",
    Status.MODEL: "Model unavailable. Check the model name in Settings.",
    Status.BLOCKED: "Cloud text is disabled. Review Privacy and AI settings.",
    Status.INVALID: "Incomplete or invalid response. Check the endpoint and model.",
}


class Assistant:
    def __init__(
        self, bus: EventBus, path: Path, *, registry=None, vault=access, voice=None, tools=None
    ):
        self.bus = bus
        self.path = path
        self.registry = registry or Registry()
        self.vault = vault
        self.voice = voice
        self.tools = tools
        self._action_active = False
        self._approval = None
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
        self._interrupt_sent = False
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
            local_action = (
                operation == "chat"
                and self.tools
                and isinstance(prompt, str)
                and len(prompt) <= 8192
                and parse(prompt) is not None
            )
            if self._busy or not self._loop or (self._read_only and not local_action):
                return False
            self._busy = True
            self._cancel = False
            self._loop.call_soon_threadsafe(
                lambda: self._start(operation, options, secret, prompt, spoken, follow)
            )
            return True

    def _start(self, *args):
        self._interrupt_sent = False
        self._task = asyncio.create_task(self._execute(*args))

    def interrupt(self, *, disable=False):
        if self.voice:
            self.voice.stop()
        with self._lock:
            if self._loop is None:
                return
            if self._read_only:
                disable = False
            if disable:
                self._disable = True
            self._cancel = True
            if self._busy:
                self._loop.call_soon_threadsafe(self._interrupt_pending)
            elif disable:
                self._busy = True
                self._loop.call_soon_threadsafe(lambda: self._start("disable", None, "", ""))

    def _interrupt_pending(self):
        if (
            self._task
            and not self._task.done()
            and not self._interrupt_sent
            and (self._network or self._reading or self._action_active)
        ):
            self._interrupt_sent = True
            self._task.cancel()

    def resolve_confirmation(self, token, accepted):
        """Called by a trusted Qt button, never from chat or provider output."""
        with self._lock:
            if self._loop is None or not self._busy or self._cancel:
                return
            self._loop.call_soon_threadsafe(self._resolve_confirmation, token, accepted)

    def _resolve_confirmation(self, token, accepted):
        pending = self.view.confirmation
        if (
            pending
            and pending.id == token
            and type(accepted) is bool
            and self._approval is not None
            and not self._approval.done()
        ):
            self._approval.set_result(accepted)

    async def close(self):
        with self._lock:
            self._loop = None
            self._cancel = True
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
        self.publish(
            busy=True,
            operation=operation,
            notice="",
            action="",
            action_id="",
            confirmation=None,
            action_outcome=None,
        )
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
        command = parse(prompt) if self.tools else None
        if command:
            await self._action(prompt, command, spoken=spoken)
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

    def _speak_action(self, text, spoken):
        if not self.voice or self._cancel:
            return
        if spoken:
            self.voice.speak_notice(text)
        else:
            turn = self.voice.begin()
            self.voice.feed(turn, text, final=True)

    async def _action(self, prompt, command, *, spoken):
        self._action_active = True
        plan = None
        history = self.view.transcript[-32768:]
        start = (history + "\n\n" if history else "") + f"You   {prompt}\nMATRIX   "
        self.publish(
            operation="action", action="Preparing local action…", local=True, transcript=start
        )
        try:
            if self._cancel:
                raise asyncio.CancelledError
            async with asyncio.timeout(10):
                plan = await self.tools.prepare(*command)
            self.publish(
                action=plan.summary, action_id=str(plan.id), transcript=start + plan.summary
            )
            token = None
            if plan.requires_confirmation:
                request = await self.tools.request_confirmation(plan)
                self._approval = asyncio.get_running_loop().create_future()
                self.publish(confirmation=request, notice="Confirm or cancel this action.")
                self._speak_action(
                    "Please confirm. " + request.summary + ". " + request.consequence, spoken
                )
                try:
                    async with asyncio.timeout(max(0, request.expires - self.tools.clock())):
                        accepted = await self._approval
                except TimeoutError:
                    await self.tools.abandon(plan, expired=True)
                    result = Result(
                        Outcome.CANCELLED, "Confirmation expired.", "No action dispatched."
                    )
                else:
                    if not accepted or self._cancel:
                        await self.tools.abandon(plan)
                        result = Result(
                            Outcome.CANCELLED, "Action cancelled.", "No action dispatched."
                        )
                    else:
                        token = request.id
                        self.publish(confirmation=None, notice="Confirmed. Preparing action…")
                        occupied = getattr(self.voice, "occupied", None)
                        # Speech completion is observed across the audio worker boundary.
                        while occupied and occupied() and self.tools.clock() < request.expires:  # noqa: ASYNC110
                            await asyncio.sleep(0.1)
                self.publish(confirmation=None)
                if self.voice:
                    self.voice.stop()
                self._approval = None
            if not plan.requires_confirmation or token:
                if self._cancel:
                    raise asyncio.CancelledError
                self.publish(notice="Running local action…")
                result = await self.tools.execute(plan, token)
                if result.status == Outcome.BLOCKED:
                    await self.tools.abandon(plan, expired=True)
        except asyncio.CancelledError:
            if plan:
                await self.tools.abandon(plan)
            result = Result(Outcome.CANCELLED, "Action stopped.", "Pending action cancelled.")
        except (ToolError, TimeoutError) as exc:
            if plan:
                await self.tools.abandon(plan)
            else:
                action_id = await self.tools.reject(command[0])
                self.publish(action_id=str(action_id))
            result = Result(
                Outcome.BLOCKED,
                str(exc) if isinstance(exc, ToolError) else "Action preparation timed out.",
                "Action unavailable or rejected. No action dispatched.",
            )
        except Exception:
            result = Result(
                Outcome.UNVERIFIED, "Local action could not be verified.", "Action service error."
            )
        finally:
            try:
                if plan and self.tools.prepared is plan:
                    await self.tools.abandon(plan)
            finally:
                self._approval = None
                self._action_active = False
                self.publish(confirmation=None)
        summary = SECRET_PATTERN.sub("[redacted]", result.summary)
        detail = result.status.value.capitalize() + " · " + summary + "\n" + result.evidence
        self.publish(
            action_outcome=result.status,
            notice=summary,
            answer=summary,
            transcript=self.view.transcript + "\n" + detail,
            undo_available=self.tools.undo is not None,
        )
        self._speak_action(summary[:600], spoken)
