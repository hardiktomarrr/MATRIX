"""Text-only contracts. Adapters never receive a widget, filesystem or tool context."""

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal, Protocol
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx

from matrix.core.identity import system_prompt


class Provider(StrEnum):
    GEMINI = "gemini"
    OPENAI_COMPAT = "openai_compat"
    OLLAMA = "ollama"


class Status(StrEnum):
    MISSING = "Not configured"
    UNVERIFIED = "Unverified"
    CONNECTED = "Connected"
    REJECTED = "Key rejected"
    LIMITED = "Rate limited"
    OFFLINE = "Offline"
    UNAVAILABLE = "Service unavailable"
    MODEL = "Model unavailable"
    BLOCKED = "Cloud off"
    INVALID = "Invalid response"


class Failure(Exception):
    def __init__(self, status: Status, retry_after: float = 0):
        super().__init__(status.value)
        self.status = status
        self.retry_after = retry_after


DEFAULT_MODELS = {
    Provider.GEMINI: "gemini-3.8-flash",
    Provider.OPENAI_COMPAT: "gpt-5.4-mini",
    Provider.OLLAMA: "",
}
OPENAI_BASE = "https://api.openai.com/v1"
LOCAL = "http://127.0.0.1:11434"
MODEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,119}")
SECRET_PATTERN = re.compile(r"(?:AIza[\w-]{25,}|sk-[\w-]{15,}|Bearer\s+\S+)", re.I)


def validate_endpoint(value: str) -> None:
    if (
        not isinstance(value, str)
        or len(value) > 260
        or not re.fullmatch(r"https?://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9._~-]+)*", value)
    ):
        raise ValueError
    url = urlsplit(value)
    if not url.hostname or url.port == 0 or ".." in value or SECRET_PATTERN.search(value):
        raise ValueError
    if url.scheme != "https" and url.hostname != "127.0.0.1":
        raise ValueError


@dataclass(frozen=True, slots=True)
class Options:
    provider: Provider
    model: str
    base_url: str = ""
    timeout: int = 30
    text: bool = True
    acknowledged: bool = False

    def __post_init__(self):
        if not isinstance(self.provider, Provider) or not isinstance(self.model, str):
            raise ValueError
        if self.model or self.provider != Provider.OLLAMA:
            if not MODEL.fullmatch(self.model) or SECRET_PATTERN.search(self.model):
                raise ValueError
            if ".." in self.model or (self.provider == Provider.GEMINI and "/" in self.model):
                raise ValueError
        if type(self.timeout) is not int or not 3 <= self.timeout <= 120:
            raise ValueError
        if type(self.text) is not bool or type(self.acknowledged) is not bool:
            raise ValueError
        if self.provider == Provider.OPENAI_COMPAT:
            validate_endpoint(self.base_url)
        elif self.base_url != "":
            raise ValueError

    @classmethod
    def default(cls, provider):
        return cls(
            provider,
            DEFAULT_MODELS[provider],
            OPENAI_BASE if provider == Provider.OPENAI_COMPAT else "",
        )

    @property
    def local(self):
        return self.provider == Provider.OLLAMA


@dataclass(frozen=True, slots=True)
class Request:
    options: Options
    prompt: str = field(repr=False)
    request_id: UUID = field(default_factory=uuid4)
    classification: Literal["text"] = "text"
    media: tuple[()] = ()
    retries: int = 2
    allow_fallback: bool = True
    context: tuple[str, str] | None = field(default=None, repr=False)
    history: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    system: str = field(default_factory=system_prompt, repr=False)

    def __post_init__(self):
        if self.classification != "text" or self.media or not 0 <= self.retries <= 2:
            raise ValueError
        if not self.prompt.strip() or len(self.prompt) > 8192:
            raise ValueError
        if self.context is not None and (
            type(self.context) is not tuple
            or len(self.context) != 2
            or any(
                not isinstance(t, str) or not t.strip() or len(t) > 2048 or SECRET_PATTERN.search(t)
                for t in self.context
            )
        ):
            raise ValueError
        if (
            not isinstance(self.system, str)
            or not self.system.strip()
            or len(self.system) > 16384
            or SECRET_PATTERN.search(self.system)
            or type(self.history) is not tuple
            or len(self.history) > 8
            or any(
                type(pair) is not tuple
                or len(pair) != 2
                or any(
                    not isinstance(text, str) or not text.strip() or SECRET_PATTERN.search(text)
                    for text in pair
                )
                for pair in self.history
            )
            or sum(len(text) for pair in self.history for text in pair) > 6000
        ):
            raise ValueError

    def dialogue(self):
        messages = []
        history = self.history + (self.context,) if self.context else self.history
        for prompt, answer in history:
            messages.extend(
                (
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": answer},
                )
            )
        messages.append({"role": "user", "content": self.prompt})
        return messages

    def messages(self):
        return [{"role": "system", "content": self.system}, *self.dialogue()]


class ChatAdapter(Protocol):
    def stream(
        self, client: httpx.AsyncClient, request: Request, key: str | None
    ) -> AsyncIterator[str]: ...
