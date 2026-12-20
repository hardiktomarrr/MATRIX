from matrix.providers.base import LOCAL, MODEL, Failure, Status
from matrix.providers.wire import bounded_json, check, packets


async def local_model(client, preferred):
    async with client.stream("GET", LOCAL + "/api/tags") as response:
        await check(response)
        models = (await bounded_json(response)).get("models", [])
    for entry in models[:128]:
        name = entry.get("name", "")
        if not MODEL.fullmatch(name) or "cloud" in name.lower() or entry.get("remote_host"):
            continue
        if preferred and name not in (preferred, preferred + ":latest"):
            continue
        async with client.stream("POST", LOCAL + "/api/show", json={"model": name}) as response:
            await check(response)
            info = await bounded_json(response)
        if info.get("remote_model") or info.get("remote_host") or not info.get("details"):
            continue
        if "completion" in info.get("capabilities", ["completion"]):
            return name
    raise Failure(Status.MODEL)


class Ollama:
    async def stream(self, client, request, key):
        model = await local_model(client, request.options.model)
        payload = {
            "model": model,
            "stream": True,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        async with client.stream("POST", LOCAL + "/api/chat", json=payload) as response:
            async for packet in packets(response, ndjson=True):
                if packet.get("message", {}).get("content"):
                    yield packet["message"]["content"]
                if packet.get("done") is True:
                    if packet.get("done_reason", "stop") != "stop":
                        break
                    return
        raise Failure(Status.INVALID)
