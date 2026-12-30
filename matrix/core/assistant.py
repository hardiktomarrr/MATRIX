"""One active AI operation per session. Only immutable display snapshots cross into Qt."""

import asyncio
from dataclasses import replace
from pathlib import Path
from threading import Lock
from time import monotonic, time

from matrix.config import load_preferences, save_preferences
from matrix.core import personality
from matrix.core.conversation import STORAGE_ERRORS, Conversation, scope_for
from matrix.core.events import AssistantChanged, EventBus
from matrix.core.identity import DEFAULT_OWNER, Owner, system_prompt
from matrix.core.intent import SELECT_TOOL, Intent, model_command, route
from matrix.core.personality import Personality
from matrix.memory.store import Fact, InvalidMemory, Memory, draft
from matrix.providers.base import SECRET_PATTERN, Failure, Provider, Request, Status
from matrix.providers.profile import Connection, Profile
from matrix.providers.registry import Registry
from matrix.security.keyring import SecretUnavailable
from matrix.security.redaction import Code
from matrix.security.vault import access
from matrix.tools.contracts import Outcome, Result, ToolError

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
        self,
        bus: EventBus,
        path: Path,
        *,
        registry=None,
        vault=access,
        voice=None,
        tools=None,
        logger=None,
    ):
        self.bus = bus
        self.path = path
        self.owner = DEFAULT_OWNER
        self.personality = Personality()
        self.personality_path = path.with_name("primary-personality.json")
        self._last_reply = ""
        self.preferences_path = path.with_name("primary.json")
        self.conversation = Conversation(path.with_name("primary-conversation.sqlite3"))
        self.memory = Memory(path.with_name("primary-memory.sqlite3"))
        self.registry = registry or Registry()
        self.vault = vault
        self.voice = voice
        self.tools = tools
        self.logger = logger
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

    def publish(self, **changes):
        self.view = replace(self.view, **changes)
        self.bus.publish(self.view)

    def _log(self, code):
        if self.logger:
            self.logger.warning(code)

    async def open(self):
        try:
            self.owner = await asyncio.to_thread(
                Owner.load, self.path.with_name("primary-owner.json")
            )
        except (ValueError, OSError):
            self.view = replace(
                self.view, notice="Invalid primary-owner.json. Using bundled owner."
            )
        try:
            self.personality = Personality.load(self.personality_path)  # one small file
        except (ValueError, TypeError, OSError):
            self.view = replace(
                self.view, notice="Invalid primary-personality.json. Using the default tone."
            )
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
        try:
            prefs = await asyncio.to_thread(load_preferences, self.preferences_path)
            self.conversation.enabled = prefs.memory
            if prefs.memory:
                await asyncio.to_thread(self.conversation.restore)
            self.view = replace(
                self.view,
                memory_enabled=prefs.memory,
                transcript=self.conversation.transcript() if prefs.memory else self.view.transcript,
            )
        except (*STORAGE_ERRORS, ValueError):
            self._log(Code.STORAGE_FAILED)
            self.view = replace(self.view, notice="Saved conversation history could not be loaded.")
        with self._lock:
            self._loop = asyncio.get_running_loop()
        self.publish(operation="ready")

    def occupied(self):
        with self._lock:
            return self._busy

    def submit(self, operation, options=None, *, secret="", prompt="", spoken=False, follow=False):
        """Direct call from the UI. No credential-bearing signal or command queue."""
        with self._lock:
            local_action = False
            if self._read_only and operation == "chat" and isinstance(prompt, str):
                if len(prompt) <= 8192:
                    intent = route(prompt, follow=follow, spoken=spoken)
                    local_action = (self.tools and intent.command) or intent.intent in {
                        Intent.GREETING,
                        Intent.IDENTITY,
                        Intent.PERSONALITY,
                        Intent.MEMORY_SAVE,
                        Intent.MEMORY_RETRIEVAL,
                    }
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
            elif operation == "memory":
                await self._memory_setting(options)
            elif operation != "disable":
                await self._settings(operation, options, secret)
        except asyncio.CancelledError:
            notice = "Stopped. Any partial response is incomplete."
            if operation == "chat" and self.view.transcript != previous_transcript:
                self.publish(notice=notice, transcript=self.view.transcript + "\n" + notice)
            else:
                self.publish(notice=notice)
        except Failure as failure:
            self._log(Code.PROVIDER_FAILED)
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

    async def _memory_setting(self, enabled):
        if type(enabled) is not bool:
            return
        prefs = await asyncio.to_thread(load_preferences, self.preferences_path)
        await asyncio.to_thread(
            save_preferences, self.preferences_path, replace(prefs, memory=enabled)
        )
        self.conversation.enabled = enabled
        self.publish(
            memory_enabled=enabled,
            notice="Conversation storage enabled." if enabled else "Conversation storage paused.",
        )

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
                await self._stream(
                    Request(
                        opt,
                        "Reply OK.",
                        allow_fallback=False,
                        system=system_prompt(
                            self.owner, task="Connection test. Reply with OK only."
                        ),
                    ),
                    key,
                    test=True,
                )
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
                answer += part
                if test and len(answer) > 2048:
                    raise Failure(Status.INVALID)
                if not test:
                    if turn:
                        self.voice.feed(turn, part)
                    if monotonic() - last > 0.04:
                        self.publish(answer=answer, transcript=start + answer)
                        last = monotonic()
            if not answer.strip():
                raise Failure(Status.INVALID)
            if not test:
                self.publish(answer=answer, transcript=start + answer)
                if turn:
                    self.voice.feed(turn, "", final=True)
                    turn = None
            return answer
        finally:
            if turn:
                self.voice.stop(turn)
            self._network = False
            self.publish(cloud_active=False)

    def _speak_error(self, spoken, notice):
        if spoken and self.voice and not self._cancel:
            self.voice.speak_notice(notice)

    async def _chat(self, prompt, *, spoken=False, follow=False):
        if self._cancel:
            raise asyncio.CancelledError
        if self.voice:
            self.voice.stop()
        profile = self.view.profile
        conn = profile.get()
        opt = conn.options
        self._last_reply = self.view.answer
        self.publish(answer="", local=opt.local)
        if (
            not isinstance(prompt, str)
            or not prompt.strip()
            or len(prompt) > 8192
            or SECRET_PATTERN.search(prompt)
        ):
            self.publish(notice="Enter a message without credentials (up to 8192 characters).")
            self._speak_error(spoken, self.view.notice)
            return
        intent = route(prompt, follow=follow, spoken=spoken)
        if intent.command:
            if self.tools:
                await self._action(prompt, intent.command, spoken=spoken)
            else:
                self._answer_local(
                    prompt, "Desktop actions are unavailable in this session.", spoken
                )
            return
        reply, memories = await self._local_context(prompt, intent)
        if reply is not None:
            if not self._cancel or intent.intent == Intent.MEMORY_SAVE:
                self._answer_local(prompt, reply, spoken)
            return
        if self._cancel:
            raise asyncio.CancelledError
        key = await self._read(opt) if conn.stored else None
        if key and key in prompt:
            self.publish(notice="Remove the credential before sending.")
            self._speak_error(spoken, self.view.notice)
            return
        history = self.view.transcript[-32768:]
        start = (history + "\n\n" if history else "") + f"You   {prompt}\n"
        self.publish(transcript=start + "MATRIX   ", answer="", local=opt.local)

        def request_for(options, credential=None):
            history, summaries = self.conversation.context(
                scope_for(options),
                prompt,
                follow=intent.intent == Intent.FOLLOW_UP,
                key=credential,
            )
            return Request(
                options,
                prompt,
                history=history,
                system=system_prompt(
                    self.owner,
                    summary=summaries,
                    memories=tuple(
                        fact.value
                        for fact in memories
                        if not credential or credential not in fact.value
                    ),
                    spoken=spoken,
                    style=self.personality.style,
                    task=f"Current turn intent: {intent.intent.value}.",
                ),
            )

        request = request_for(opt, key)
        try:
            if conn.paused:
                raise Failure(Status.REJECTED)
            answered = await self._provider_chat(request, key, intent, start, spoken)
        except Failure as failure:
            self._log(Code.PROVIDER_FAILED)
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
                answered = await self._provider_chat(
                    replace(request_for(local, key), allow_fallback=False),
                    None,
                    intent,
                    start,
                    spoken,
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
                if answered:
                    self.publish(notice=why + " Answered locally by Ollama.")
                    await self._remember_conversation(local, prompt)
        else:
            if conn.last != Status.CONNECTED:
                await self._record(conn, Status.CONNECTED)
            if answered:
                self.publish(notice="Local Ollama" if opt.local else "")
                await self._remember_conversation(opt, prompt)

    async def _provider_chat(self, request, key, intent, start, spoken):
        if self.tools and intent.intent == Intent.UNKNOWN:
            selection = await self._stream(
                replace(request, system=request.system + "\n\n" + SELECT_TOOL, retries=0),
                key,
                test=True,
            )
            if command := model_command(selection):
                await self._action(
                    request.prompt, command, spoken=spoken, proposed=True, start=start + "MATRIX   "
                )
                return False
        await self._stream(request, key, spoken=spoken)
        return True

    def _answer_local(self, prompt, reply, spoken):
        self.publish(answer=reply, transcript=self._turn_start(prompt) + reply, local=True)
        self._speak_action(reply[:600], spoken)

    async def _local_context(self, prompt, intent):
        if intent.intent == Intent.GREETING:
            return f"Hey {self.owner.given_name}! I'm here. What can I do for you?", ()
        if intent.intent == Intent.IDENTITY:
            if intent.value == "owner":
                return f"You're {self.owner.full_name}, my owner.", ()
            return f"I'm M.A.T.R.I.X., {self.owner.full_name}'s personal desktop assistant.", ()
        if intent.intent == Intent.PERSONALITY:
            return await self._adjust_personality(intent.value), ()
        try:
            if intent.intent == Intent.MEMORY_SAVE:
                fact = draft(intent.value)
                await asyncio.to_thread(self.memory.save, fact)
                return f"I’ll remember this under {fact.topic}.", ()
            if intent.intent == Intent.MEMORY_RETRIEVAL:
                if not intent.value or intent.value == "applications":
                    facts = await asyncio.to_thread(
                        self.memory.recent, applications=bool(intent.value)
                    )
                else:
                    exact = await asyncio.to_thread(self.memory.exact, intent.value)
                    facts = (
                        (exact,)
                        if exact
                        else await asyncio.to_thread(self.memory.relevant, intent.value)
                    )
                text = "\n".join(
                    f"• {fact.value}"
                    + (f" ({fact.uses} launches)" if fact.kind == "application" else "")
                    for fact in facts
                )
                return text or "I don't have any saved memories that match.", ()
            if intent.intent == Intent.KNOWLEDGE_REQUEST and intent.value:
                fact = await asyncio.to_thread(self.memory.exact, intent.value)
                if fact and fact.kind != "application":
                    return f"You told me, “{fact.value}.”", ()
            return None, await asyncio.to_thread(self.memory.relevant, prompt)
        except InvalidMemory as exc:
            return str(exc), ()
        except STORAGE_ERRORS:
            self._log(Code.STORAGE_FAILED)
            if intent.intent in {Intent.MEMORY_SAVE, Intent.MEMORY_RETRIEVAL}:
                return "I couldn't access local memory. Check the MATRIX profile folder.", ()
            return None, ()

    async def _adjust_personality(self, text):
        updated, reply = personality.apply(
            self.personality, *personality.command(text), self._last_reply
        )
        if updated != self.personality:
            try:
                await asyncio.to_thread(updated.save, self.personality_path)
            except OSError:
                self._log(Code.STORAGE_FAILED)
                return "I couldn't save that change. Check the MATRIX profile folder."
            self.personality = updated
        return reply

    async def _remember_conversation(self, options, prompt):
        if self._cancel:
            return
        try:
            await asyncio.to_thread(
                self.conversation.append, scope_for(options), prompt, self.view.answer
            )
        except STORAGE_ERRORS:
            self._log(Code.STORAGE_FAILED)
            self.publish(notice="Reply received. Conversation history could not be saved.")
        if self.view.memory_enabled and (fact := draft(prompt, automatic=True)):
            await self._observe(fact)

    async def _observe(self, fact):
        try:
            await asyncio.to_thread(self.memory.save, fact)
        except (*STORAGE_ERRORS, InvalidMemory):
            self._log(Code.STORAGE_FAILED)
            self.publish(notice="The optional memory could not be saved.")

    def _turn_start(self, prompt):
        history = self.view.transcript[-32768:]
        return (history + "\n\n" if history else "") + f"You   {prompt}\nMATRIX   "

    def _speak_action(self, text, spoken):
        if not self.voice or self._cancel:
            return
        if spoken:
            self.voice.speak_notice(text)
        else:
            turn = self.voice.begin()
            self.voice.feed(turn, text, final=True)

    async def _action(self, prompt, command, *, spoken, proposed=False, start=None):
        self._action_active = True
        plan = None
        start = start if start is not None else self._turn_start(prompt)
        self.publish(
            operation="action", action="Preparing local action…", local=True, transcript=start
        )
        try:
            if self._cancel:
                raise asyncio.CancelledError
            async with asyncio.timeout(10):
                plan = (
                    await self.tools.prepare(*command, proposed=True)
                    if proposed
                    else (await self.tools.prepare(*command))
                )
            self.publish(
                action=plan.summary, action_id=str(plan.id), transcript=start + plan.summary
            )
            token = None
            if plan.requires_confirmation:
                request = await self.tools.request_confirmation(plan)
                self._approval = asyncio.get_running_loop().create_future()
                self.publish(confirmation=request, notice="Confirm or cancel this action.")
                spoken_target = (
                    plan.manifest.description
                    # Read a bus route aloud so that a misheard city or date is noticed.
                    if plan.manifest.capability == "browser"
                    and plan.manifest.name != "browser.bus_search"
                    else request.summary
                )
                self._speak_action(
                    "Please confirm. " + spoken_target + ". " + request.consequence, spoken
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
                        if plan.manifest.capability != "browser":
                            occupied = getattr(self.voice, "occupied", None)
                            # Let the other consequential actions finish speaking their plans.
                            while occupied and occupied() and self.tools.clock() < request.expires:  # noqa: ASYNC110, E501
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
        transcript = self.view.transcript + "\n" + detail
        if result.status == Outcome.SUCCEEDED and command[0] == "conversation.clear":
            self.conversation.turns.clear()
            transcript = ""
        if result.status in {Outcome.FAILED, Outcome.UNVERIFIED}:
            self._log(Code.ACTION_UNVERIFIED)
        self.publish(
            action_outcome=result.status,
            notice=summary,
            answer=summary,
            transcript=transcript,
            undo_available=self.tools.undo is not None,
        )
        self._speak_action(summary[:600], spoken)
        if (
            result.status == Outcome.SUCCEEDED
            and plan
            and command[0] == "app.launch"
            and self.view.memory_enabled
        ):
            await self._observe(Fact(plan.target.name, plan.target.name, "application", "observed"))
