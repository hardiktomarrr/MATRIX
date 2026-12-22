"""Bounded wire decoding. Provider error bodies never become user-facing messages."""

import json
from collections.abc import AsyncIterator

import httpx

from matrix.providers.base import Failure, Status

MAX_PACKET = 256 * 1024


def problem(data):
    error = data.get("error")
    if isinstance(error, dict):
        reasons = [d.get("reason") for d in error.get("details", []) if isinstance(d, dict)]
        if "API_KEY_INVALID" in reasons or error.get("code") == "invalid_api_key":
            return Status.REJECTED
        if error.get("code") == "model_not_found" or error.get("status") == "NOT_FOUND":
            return Status.MODEL
        if error.get("code") in ("rate_limit_exceeded", "insufficient_quota"):
            return Status.LIMITED
        if error.get("status") == "UNAVAILABLE":
            return Status.UNAVAILABLE
    return Status.INVALID


async def bounded_json(response: httpx.Response) -> dict:
    buffer = bytearray()
    async for part in response.aiter_bytes():
        if len(buffer) + len(part) > MAX_PACKET:
            raise Failure(Status.INVALID)
        buffer.extend(part)
    data = json.loads(buffer)
    if not isinstance(data, dict):
        raise Failure(Status.INVALID)
    return data


async def check(response: httpx.Response):
    code = response.status_code
    if code == 200:
        return
    if code in (401, 403):
        raise Failure(Status.REJECTED)
    if code == 429:
        delay = response.headers.get("retry-after", "")
        raise Failure(Status.LIMITED, int(delay) if delay.isdigit() and len(delay) < 9 else 0)
    if code == 404:
        raise Failure(Status.MODEL)
    if code == 400:
        raise Failure(problem(await bounded_json(response)))
    if code >= 500:
        delay = response.headers.get("retry-after", "")
        raise Failure(Status.UNAVAILABLE, int(delay) if delay.isdigit() and len(delay) < 9 else 0)
    raise Failure(Status.OFFLINE if code == 408 else Status.INVALID)


async def packets(response: httpx.Response, *, ndjson=False) -> AsyncIterator[dict | None]:
    await check(response)
    pending = bytearray()
    data = []
    total = 0
    async for block in response.aiter_bytes():
        total += len(block)
        if total > 4 * 1024 * 1024:
            raise Failure(Status.INVALID)
        pending.extend(block)
        while (end := pending.find(b"\n")) >= 0:
            line = bytes(pending[:end]).rstrip(b"\r")
            del pending[: end + 1]
            if len(line) > MAX_PACKET:
                raise Failure(Status.INVALID)
            if ndjson:
                if not line:
                    continue
                raw = line
            else:
                if line.startswith(b"data:"):
                    data.append(line[5:].lstrip())
                if line or not data:
                    continue
                raw = b"\n".join(data)
                data.clear()
                if raw == b"[DONE]":
                    yield None
                    return
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                raise Failure(Status.INVALID)
            if "error" in obj:
                raise Failure(problem(obj))
            yield obj
        if len(pending) > MAX_PACKET or sum(map(len, data)) > MAX_PACKET:
            raise Failure(Status.INVALID)
    if pending.strip() or data:
        raise Failure(Status.INVALID)
