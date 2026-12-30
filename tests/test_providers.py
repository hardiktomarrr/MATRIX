import asyncio
import json
import secrets
from dataclasses import replace

import httpx
import pytest

from matrix.providers.base import Failure, Options, Provider, Request, Status
from matrix.providers.profile import Connection, Profile
from matrix.providers.registry import Registry


def options(name=Provider.GEMINI):
    return replace(Options.default(name), acknowledged=True)


def event(text, final=False):
    candidate = {"content": {"parts": [{"text": text}]}}
    if final:
        candidate["finishReason"] = "STOP"
    return ("data: " + json.dumps({"candidates": [candidate]}) + "\r\n\r\n").encode()


class Chunks(httpx.AsyncByteStream):
    def __init__(self, *parts):
        self.parts = parts

    async def __aiter__(self):
        for part in self.parts:
            yield part


def collect(handler, req, key, cloud=True):
    async def run():
        adapter = Registry(httpx.MockTransport(handler))
        return [s async for s in adapter.stream(req, key, cloud=cloud)]

    return asyncio.run(run())


@pytest.mark.parametrize("provider", list(Provider))
def test_stream_contract(provider):
    marker = secrets.token_urlsafe()
    request = Request(options(provider), "Test message")

    def handler(r):
        assert marker not in str(r.url) and marker.encode() not in r.content
        if provider == Provider.OLLAMA:
            assert "authorization" not in r.headers
            if r.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "test:latest"}]})
            if r.url.path == "/api/show":
                return httpx.Response(200, json={"details": {"family": "test"}})
            assert r.url.path == "/api/chat"
            data = b'{"message":{"content":"A"}}\n{"message":{"content":"B"},"done":true}\n'
        elif provider == Provider.GEMINI:
            assert r.headers["x-goog-api-key"] == marker
            assert "streamGenerateContent" in r.url.path
            assert json.loads(r.content) == {
                "systemInstruction": {"parts": [{"text": request.system}]},
                "contents": [{"role": "user", "parts": [{"text": request.prompt}]}],
            }
            data = event("A") + event("B", True)
        else:
            assert r.headers["authorization"] == "Bearer " + marker
            assert r.url.path == "/v1/chat/completions"
            assert json.loads(r.content)["messages"] == [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.prompt},
            ]
            data = (
                b'data: {"choices":[{"delta":{"content":"A"}}]}\n\n'
                b'data: {"choices":[{"delta":{"content":"B"}}]}\n\ndata: [DONE]\n\n'
            )
        return httpx.Response(200, stream=Chunks(data[:3], data[3:29], data[29:]))

    assert "".join(collect(handler, request, marker)) == "AB"


@pytest.mark.parametrize(
    ("code", "status"),
    [
        (401, Status.REJECTED),
        (403, Status.REJECTED),
        (404, Status.MODEL),
        (503, Status.UNAVAILABLE),
        (307, Status.INVALID),
        (400, Status.REJECTED),
    ],
)
def test_fail_closed(code, status):
    calls = []

    def handler(r):
        calls.append(r)
        return httpx.Response(
            code,
            headers={"Location": "https://example.invalid"},
            json={"error": {"details": [{"reason": "API_KEY_INVALID"}]}},
        )

    with pytest.raises(Failure) as caught:
        collect(handler, Request(options(), "test"), secrets.token_urlsafe())
    assert caught.value.status == status
    assert len(calls) == (3 if code == 503 else 1)


def test_provider_recovers_from_temporary_unavailability():
    calls = 0

    def handler(r):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503)
        return httpx.Response(200, content=event("OK", True))

    assert "".join(collect(handler, Request(options(), "test"), secrets.token_urlsafe())) == "OK"
    assert calls == 2


def test_retry_bound_and_backoff(monkeypatch):
    sleeps = []

    async def delay(duration):
        sleeps.append(duration)

    monkeypatch.setattr(asyncio, "sleep", delay)
    with pytest.raises(Failure) as caught:
        collect(lambda r: httpx.Response(429), Request(options(), "test"), secrets.token_urlsafe())
    assert caught.value.status == Status.LIMITED and sleeps == [0.4, 0.8]


def test_cloud_gate_and_media():
    def forbidden(r):
        pytest.fail("No request permitted")

    for opt, enabled in [
        (options(), False),
        (Options.default(Provider.GEMINI), True),
        (replace(options(), text=False), True),
    ]:
        with pytest.raises(Failure) as caught:
            collect(forbidden, Request(opt, "test"), secrets.token_urlsafe(), enabled)
        assert caught.value.status == Status.BLOCKED
    with pytest.raises(ValueError):
        Request(options(), "test", media=("camera",))


def test_split_secret_never_emitted():
    marker = secrets.token_urlsafe()
    seen = []

    async def run():
        def handler(r):
            return httpx.Response(
                200, stream=Chunks(event("first" + marker[:9]), event(marker[9:], True))
            )

        reg = Registry(httpx.MockTransport(handler))
        async for piece in reg.stream(Request(options(), "test"), marker, cloud=True):
            seen.append(piece)

    with pytest.raises(Failure):
        asyncio.run(run())
    assert seen == ["first"]


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"data: {}\n\n",
        event("incomplete"),
        event("", True),
        b'data: {"error":"bad"}\n\n',
        b"x" * 270000,
    ],
)
def test_missing_or_incomplete_answer(body):
    with pytest.raises(Failure):
        collect(
            lambda r: httpx.Response(200, content=body),
            Request(options(), "test"),
            secrets.token_urlsafe(),
        )


@pytest.mark.parametrize(
    "base",
    [
        "http://example.org",
        "https://user@host",
        "https://host/?key=x",
        "https://host/#evil",
        "https://example.com/../escape",
        "https://host:99999",
    ],
)
def test_validate_url(base):
    with pytest.raises(ValueError):
        replace(options(Provider.OPENAI_COMPAT), base_url=base)


def test_profile(tmp_path):
    path = tmp_path / "ai.json"
    p = Profile().update(Connection(options(), True, Status.REJECTED, 17, True))
    p.save(path)
    assert Profile.load(path) == p
    assert path.stat().st_mode & 0o777 == 0o600
    assert not p.cloud


def test_cloud_model_on_local_daemon_not_used():
    def handler(r):
        if r.url.path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"name": "remote:cloud"}, {"name": "remote"}]}
            )
        assert r.url.path == "/api/show"
        return httpx.Response(200, json={"remote_host": "example.invalid", "details": {"x": 1}})

    with pytest.raises(Failure):
        collect(handler, Request(options(Provider.OLLAMA), "test"), None, cloud=False)


def test_network_timeout_has_safe_category():
    marker = secrets.token_urlsafe()

    def handle(r):
        raise httpx.ReadTimeout(marker)

    with pytest.raises(Failure) as caught:
        collect(handle, Request(options(), "test"), marker)
    assert caught.value.status == Status.OFFLINE
    assert marker not in str(caught.value)


def test_complete_request_deadline():
    async def slow(r):
        await asyncio.sleep(10)
        pytest.fail("Exceeded request deadline")

    with pytest.raises(Failure) as caught:
        collect(slow, Request(replace(options(), timeout=3), "test"), secrets.token_urlsafe())
    assert caught.value.status == Status.OFFLINE


@pytest.mark.parametrize("provider", list(Provider))
def test_voice_followup_uses_chat_roles_and_no_audio(provider):
    request = Request(options(provider), "Then what?", context=("Prior question", "Prior reply"))
    key = secrets.token_urlsafe()

    def handler(r):
        if r.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "test:latest"}]})
        if r.url.path == "/api/show":
            return httpx.Response(200, json={"details": {"family": "test"}})
        body = json.loads(r.content)
        if provider == Provider.GEMINI:
            assert body["systemInstruction"] == {"parts": [{"text": request.system}]}
            assert body["contents"] == [
                {"role": "user", "parts": [{"text": "Prior question"}]},
                {"role": "model", "parts": [{"text": "Prior reply"}]},
                {"role": "user", "parts": [{"text": "Then what?"}]},
            ]
            return httpx.Response(200, content=event("OK", True))
        assert body["messages"] == [
            {"role": "system", "content": request.system},
            {"role": "user", "content": "Prior question"},
            {"role": "assistant", "content": "Prior reply"},
            {"role": "user", "content": "Then what?"},
        ]
        if provider == Provider.OLLAMA:
            return httpx.Response(200, content=b'{"message":{"content":"OK"},"done":true}\n')
        return httpx.Response(
            200,
            content=b'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\n',
        )

    assert "".join(collect(handler, request, key)) == "OK"


def test_voice_context_rejects_credentials_and_oversized_values():
    with pytest.raises(ValueError):
        Request(options(), "Hello", context=("Bearer secret", "reply"))
    with pytest.raises(ValueError):
        Request(options(), "Hello", context=("a" * 2049, "reply"))
