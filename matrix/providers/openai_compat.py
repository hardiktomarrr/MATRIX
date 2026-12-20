from matrix.providers.base import Failure, Status
from matrix.providers.wire import packets


class OpenAICompatible:
    async def stream(self, client, request, key):
        url = request.options.base_url + "/chat/completions"
        payload = {
            "model": request.options.model,
            "stream": True,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        async with client.stream(
            "POST", url, headers={"Authorization": f"Bearer {key}"}, json=payload
        ) as response:
            async for packet in packets(response):
                if packet is None:
                    return
                if not packet.get("choices"):
                    continue
                choice = packet["choices"][0]
                text = choice.get("delta", {}).get("content")
                if text is not None:
                    yield text
                finish = choice.get("finish_reason")
                if finish == "stop":
                    return
                if finish:
                    break
        raise Failure(Status.INVALID)
