"""Local voice identity, delivery and pronunciation. No dialogue generation."""

import re
from dataclasses import dataclass
from enum import StrEnum

from matrix.audio.engines import FOLDERS, SPEAKERS
from matrix.providers.base import SECRET_PATTERN


class Style(StrEnum):
    NORMAL = "normal"
    THINKING = "thinking"
    ALERT = "alert"


# Relative speaking rate and minimum pause between phrases in seconds.
DELIVERY = {Style.NORMAL: (1.0, 0.10), Style.THINKING: (0.90, 0.21), Style.ALERT: (1.08, 0.06)}
PRONUNCIATION = {
    "M.A.T.R.I.X": "Matrix",
    "MATRIX": "Matrix",
    "CPU": "C P U",
    "GPU": "G P U",
    "API": "A P I",
    "GB": "gigabytes",
    "GHz": "gigahertz",
    "RAM": "Ram",
}
TERMS = re.compile(r"\b(" + "|".join(map(re.escape, PRONUNCIATION)) + r")\b")


@dataclass(frozen=True, slots=True)
class VoiceProfile:
    enabled: bool = False
    engine: str = "piper"
    speaker: str = "fable"
    rate: float = 0.96
    style: Style = Style.NORMAL

    def __post_init__(self):
        if (
            type(self.enabled) is not bool
            or self.engine not in FOLDERS
            or self.speaker not in SPEAKERS
        ):
            raise ValueError("Invalid voice profile")
        if type(self.rate) not in (float, int) or not 0.75 <= self.rate <= 1.25:
            raise ValueError("Invalid speech rate")
        object.__setattr__(self, "style", Style(self.style))

    @property
    def speed(self):
        return self.rate * DELIVERY[self.style][0]

    @property
    def pause(self):
        return DELIVERY[self.style][1]


def pronounce(text):
    if SECRET_PATTERN.search(text):
        return ""
    text = re.sub(r"https?://\S+|\b\S+@\S+\b", " ", text)
    text = re.sub(r"[*_#~|<>\[\]{}]+", " ", text)
    text = TERMS.sub(lambda match: PRONUNCIATION[match[0]], text)
    text = re.sub(r"\s+([.?!,])", r"\1", text)
    return " ".join(text.split()) if any(x.isalnum() for x in text) else ""


class Phrases:
    """Split incremental provider text without reading code or splitting long tokens."""

    def __init__(self):
        self.pending = ""
        self.fenced = self.inline = self.skip_token = False
        self.ticks = 0

    def push(self, part, *, final=False):
        for char in part:
            if char == "`":
                self.ticks += 1
                continue
            if self.ticks:
                if self.ticks >= 3:
                    self.fenced = not self.fenced
                    self.inline = False
                elif not self.fenced:
                    self.inline = not self.inline
                self.ticks = 0
                self.pending += " "
            if self.inline and char == "\n":
                self.inline = False
            if self.fenced or self.inline:
                continue
            if self.skip_token:
                self.skip_token = not char.isspace()
                continue
            if char.isspace() and (
                char == "\n"
                or self.pending.endswith((".", "?", "!", "…"))
                or len(self.pending) >= 100
                or len(self.pending) >= 50
                and self.pending.endswith((",", ":", ";"))
            ):
                yield from self.flush()
            elif len(self.pending) >= 150:
                prefix, _, tail = self.pending.rpartition(" ")
                self.pending = prefix
                yield from self.flush()
                self.skip_token = len(tail) >= 100
                self.pending = "" if self.skip_token else tail + char
            else:
                self.pending += char
        if final:
            yield from self.flush()

    def flush(self):
        text = pronounce(self.pending)
        self.pending = ""
        if text:
            yield text
