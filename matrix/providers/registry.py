import asyncio
from collections.abc import AsyncIterator

import httpx

from matrix.providers.base import ChatAdapter, Failure, Provider, Request, Status
from matrix.providers.gemini import Gemini
from matrix.providers.ollama import Ollama
from matrix.providers.openai_compat import OpenAICompatible

ADAPTERS: dict[Provider, ChatAdapter] = {
    Provider.GEMINI: Gemini(),
    Provider.OPENAI_COMPAT: OpenAICompatible(),
    Provider.OLLAMA: Ollama(),
}


class Registry:
    def __init__(self, transport=None):
        self.transport = transport

    async def stream(self, request: Request, key: str | None, *, cloud: bool) -> AsyncIterator[str]:
        options = request.options
        if not options.local:
            if not key:
                raise Failure(Status.MISSING)
            if not cloud or not options.acknowledged or not options.text:
                raise Failure(Status.BLOCKED)
            if key in request.prompt or any(key in text for text in request.context or ()):
                raise Failure(Status.INVALID)
        else:
            key = None
        adapter = ADAPTERS[options.provider]
        emitted = 0
        try:
            async with (
                asyncio.timeout(options.timeout),
                httpx.AsyncClient(
                    timeout=options.timeout,
                    trust_env=False,
                    follow_redirects=False,
                    transport=self.transport,
                    headers={"Accept-Encoding": "identity"},
                ) as client,
            ):
                for attempt in range(request.retries + 1):
                    pending = ""
                    try:
                        async for piece in adapter.stream(client, request, key):
                            if not isinstance(piece, str):
                                raise Failure(Status.INVALID)
                            pending += piece
                            if emitted + len(pending) > 65536:
                                raise Failure(Status.INVALID)
                            # Never release a partial credential, even across SSE boundaries.
                            hold = 0
                            if key:
                                if key in pending:
                                    raise Failure(Status.INVALID)
                                for size in range(min(len(pending), len(key) - 1), 0, -1):
                                    if pending.endswith(key[:size]):
                                        hold = size
                                        break
                            ready, pending = (
                                pending[: len(pending) - hold],
                                pending[len(pending) - hold :],
                            )
                            if ready:
                                emitted += len(ready)
                                yield ready
                        if pending:
                            emitted += len(pending)
                            yield pending
                        if not emitted:
                            raise Failure(Status.INVALID)
                        return
                    except Failure as problem:
                        if (
                            problem.status not in (Status.LIMITED, Status.UNAVAILABLE)
                            or emitted
                            or attempt == request.retries
                            or problem.retry_after > 4
                        ):
                            raise
                        await asyncio.sleep(max(0.4 * 2**attempt, problem.retry_after))
        except (httpx.HTTPError, TimeoutError, OSError):
            raise Failure(Status.OFFLINE) from None
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
            raise Failure(Status.INVALID) from None
