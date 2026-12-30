import asyncio
import secrets
from dataclasses import replace

import httpx
import pytest

from matrix.core.assistant import Assistant
from matrix.core.events import EventBus
from matrix.providers.base import Options, Provider, Status
from matrix.providers.profile import Profile
from matrix.providers.registry import Registry
from matrix.security.keyring import SecretUnavailable


class MemoryVault:
    def __init__(self):
        self.values = {}

    async def __call__(self, opt, action, value=""):
        key = (opt.provider, opt.base_url)
        if action == "save":
            self.values[key] = value
        elif action == "remove":
            self.values.pop(key, None)
        else:
            return self.values.get(key)


def response(text):
    import json

    payload = {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}
    return httpx.Response(200, content="data: " + json.dumps(payload) + "\n\n")


def service(tmp_path, handler):
    records = []
    bus = EventBus(lambda: records.extend(bus.drain()))
    result = Assistant(
        bus,
        tmp_path / "ai.json",
        registry=Registry(httpx.MockTransport(handler)),
        vault=MemoryVault(),
    )
    return result, records


def test_test_save_chat_restart_and_remove(tmp_path):
    marker = secrets.token_urlsafe()

    def handler(r):
        assert r.headers["x-goog-api-key"] == marker
        return response("Output from the transport")

    ai, records = service(tmp_path, handler)
    opts = replace(Options.default(Provider.GEMINI), acknowledged=True)

    async def run():
        await ai.open()
        await ai._execute("enable", None, "", "")
        await ai._execute("test", opts, marker, "")
        assert ai.view.status == Status.CONNECTED
        assert ai.view.mask == "••••" + marker[-4:]
        assert not ai.view.transcript
        await ai._execute("chat", None, "", "What is Java?")
        assert ai.view.answer == "Output from the transport"
        before = ai.view.transcript
        await ai._execute("chat", None, "", marker)
        assert ai.view.transcript == before
        assert marker not in ai.path.read_text()
        await ai.open()
        assert ai.view.status == Status.UNVERIFIED
        await ai._execute("remove", opts, "", "")
        assert not ai.vault.values
        assert ai.view.status == Status.MISSING

    asyncio.run(run())
    assert all(marker not in str(vars_for_scan(v)) for v in records)
    assert all(marker.encode() not in p.read_bytes() for p in tmp_path.iterdir())


def vars_for_scan(view):
    from dataclasses import asdict

    return asdict(view)


def test_pause_persists_and_fallback_is_local(tmp_path):
    calls = []

    def handler(r):
        if r.url.host == "127.0.0.1":
            assert "x-goog-api-key" not in r.headers
            if r.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "local"}]})
            if r.url.path == "/api/show":
                return httpx.Response(200, json={"details": {"family": "test"}})
            return httpx.Response(200, content=b'{"message":{"content":"result"},"done":true}\n')
        calls.append(r.url.host)
        return httpx.Response(403)

    ai, _ = service(tmp_path, handler)

    async def run():
        opt = replace(Options.default(Provider.GEMINI), acknowledged=True)
        await ai.open()
        await ai._execute("enable", None, "", "")
        await ai._execute("save", opt, secrets.token_urlsafe(), "")
        await ai._execute("chat", None, "", "Question")
        assert ai.view.status == Status.REJECTED
        assert ai.view.answer == "result" and ai.view.local
        await ai.open()
        await ai._execute("chat", None, "", "Question")
        assert ai.view.status == Status.REJECTED
        assert len(calls) == 1

    asyncio.run(run())


def test_no_key_no_fabricated_answer(tmp_path):
    def handler(r):
        assert r.url.host == "127.0.0.1" and r.url.path == "/api/tags"
        raise httpx.ConnectError("offline")

    ai, events = service(tmp_path, handler)
    asyncio.run(ai._execute("chat", None, "", "Question"))
    assert "No AI provider connected" in ai.view.notice and not ai.view.answer
    assert not any(e.cloud_active for e in events)


def test_endpoint_rotation_requires_removal(tmp_path):
    def forbidden(r):
        pytest.fail("Must not send key to changed endpoint")

    ai, _ = service(tmp_path, forbidden)
    opt = replace(Options.default(Provider.OPENAI_COMPAT), acknowledged=True)

    async def run():
        await ai._execute("enable", None, "", "")
        await ai._execute("save", opt, secrets.token_urlsafe(), "")
        await ai._execute("test", replace(opt, base_url="https://example.invalid/v1"), "", "")
        assert "Remove" in ai.view.notice
        await ai._execute("remove", opt, "", "")
        assert ai.view.status == Status.MISSING

    asyncio.run(run())


def test_disabled_cloud_cancels_stream_and_persists(tmp_path):
    started = asyncio.Event()

    async def handler(r):
        started.set()
        await asyncio.sleep(10)
        pytest.fail("Expected cancellation")

    ai, events = service(tmp_path, handler)

    async def run():
        await ai.open()
        await ai._execute("enable", None, "", "")
        await ai._execute(
            "save",
            replace(Options.default(Provider.GEMINI), acknowledged=True),
            secrets.token_urlsafe(),
            "",
        )
        assert ai.submit("chat", prompt="test")
        assert not ai.submit("chat", prompt="another")
        await asyncio.wait_for(started.wait(), 2)
        task = ai._task
        ai.interrupt(disable=True)
        await asyncio.wait_for(task, 1)

    asyncio.run(run())
    assert not ai.view.cloud_active and not ai.view.busy
    assert any(e.cloud_active for e in events)
    assert not Profile.load(ai.path).cloud


def test_keyring_unavailable_never_saves_plaintext(tmp_path):
    marker = secrets.token_urlsafe()

    async def failed(*args):
        raise SecretUnavailable(marker)

    ai, records = service(tmp_path, None)
    ai.vault = failed
    asyncio.run(
        ai._execute(
            "save", replace(Options.default(Provider.GEMINI), acknowledged=True), marker, ""
        )
    )
    assert not ai.path.exists()
    assert "Keyring unavailable" in ai.view.notice
    assert all(marker not in str(vars_for_scan(r)) for r in records)


def test_rejected_first_test_is_visible_but_not_saved(tmp_path):
    ai, _ = service(tmp_path, lambda r: httpx.Response(401))
    opt = replace(Options.default(Provider.OPENAI_COMPAT), acknowledged=True)
    marker = secrets.token_urlsafe()

    async def run():
        await ai._execute("enable", None, "", "")
        await ai._execute("test", opt, marker, "")
        assert ai.view.status == Status.REJECTED
        assert not ai.vault.values
        assert not ai.view.profile.get().stored
        await ai._execute("save", opt, marker, "")
        assert ai.view.status == Status.REJECTED
        assert ai.view.profile.get().last == Status.UNVERIFIED
        assert "Unverified" in ai.view.notice
        assert marker not in ai.path.read_text()

    asyncio.run(run())


def test_speech_receives_only_new_chat_text_and_aborts_failed_stream(tmp_path):
    from matrix.providers.base import Failure, Request

    calls = []

    class Voice:
        def begin(self):
            calls.append("begin")
            return object()

        def feed(self, turn, text, *, final=False):
            calls.append("end" if final else text)

        def stop(self, turn=None):
            calls.append("stop")

    class Stream:
        async def stream(self, request, key, **kwargs):
            yield "First. "
            if request.prompt == "fail":
                raise Failure(Status.OFFLINE)
            yield "Second."

    ai = Assistant(EventBus(lambda: None), tmp_path / "profile", registry=Stream(), voice=Voice())
    opt = Options.default(Provider.OLLAMA)

    async def run():
        await ai._stream(Request(opt, "Test"), None, test=True)
        assert not calls
        await ai._stream(Request(opt, "Private prompt"), None)
        assert calls == ["begin", "First. ", "Second.", "end"]
        with pytest.raises(Failure):
            await ai._stream(Request(opt, "fail"), None)
        assert calls[-3:] == ["begin", "First. ", "stop"]

    asyncio.run(run())


def test_spoken_followup_uses_shared_relevant_conversation(tmp_path):
    from matrix.providers.base import Provider
    from matrix.providers.profile import Connection, Profile

    requests, spoken = [], []

    class Stream:
        async def stream(self, request, key, **kwargs):
            requests.append(request)
            yield "A real test stream."

    class Voice:
        def begin(self, *, force=False):
            spoken.append(force)
            return object()

        def feed(self, *args, **kwargs):
            pass

        def stop(self, *args):
            pass

    ai = Assistant(EventBus(lambda: None), tmp_path / "profile", registry=Stream(), voice=Voice())
    ai.publish(profile=Profile().update(Connection(Options.default(Provider.OLLAMA))))

    async def run():
        await ai._chat("Explain Java functions.", spoken=True)
        await ai._chat("And the second?", spoken=True, follow=True)
        await ai._chat("Give me an example.")
        await ai._chat("What is a kelp forest?", spoken=True)
        assert not requests[0].history
        assert requests[1].history == (("Explain Java functions.", "A real test stream."),)
        assert requests[2].history == (
            ("Explain Java functions.", "A real test stream."),
            ("And the second?", "A real test stream."),
        )
        assert not requests[3].history
        assert spoken == [True, True, False, True]
        assert "Explain Java functions." not in ai.path.read_text()

    asyncio.run(run())
