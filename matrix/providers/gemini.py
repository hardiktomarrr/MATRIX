from matrix.providers.base import Failure, Status
from matrix.providers.wire import packets


class Gemini:
    async def stream(self, client, request, key):
        model = request.options.model
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": request.system}]},
            "contents": [
                {
                    "role": "model" if m["role"] == "assistant" else "user",
                    "parts": [{"text": m["content"]}],
                }
                for m in request.dialogue()
            ],
        }
        async with client.stream(
            "POST", url, params={"alt": "sse"}, headers={"x-goog-api-key": key}, json=payload
        ) as response:
            async for packet in packets(response):
                if packet is None:
                    break
                candidates = packet.get("candidates", [])
                if not candidates:
                    continue
                candidate = candidates[0]
                for part in candidate.get("content", {}).get("parts", []):
                    if "text" in part and not part.get("thought"):
                        yield part["text"]
                finish = candidate.get("finishReason")
                if finish == "STOP":
                    return
                if finish:
                    break
        raise Failure(Status.INVALID)
