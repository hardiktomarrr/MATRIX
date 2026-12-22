"""Immutable local microphone observations."""

from dataclasses import dataclass
from enum import StrEnum


class InputMode(StrEnum):
    OFF = "Off"
    WAKE = "Wake word"
    MANUAL = "Manual"
    PTT = "Push to talk"


class MicState(StrEnum):
    OFF = "Off"
    LOADING = "Preparing"
    READY = "Ready"
    WAKE = "Wake armed"
    LISTENING = "Listening"
    DECODING = "Transcribing"
    WAITING = "Waiting for reply"
    INTERRUPT = "Interrupt phrase armed"
    ERROR = "Unavailable"


@dataclass(frozen=True, slots=True)
class InputProfile:
    mode: InputMode = InputMode.OFF
    follow_up: bool = True
    spoken_interrupt: bool = False

    def __post_init__(self):
        object.__setattr__(self, "mode", InputMode(self.mode))
        if type(self.follow_up) is not bool or type(self.spoken_interrupt) is not bool:
            raise ValueError("Invalid microphone preferences")


@dataclass(frozen=True, slots=True)
class MicChanged:
    profile: InputProfile = InputProfile()
    state: MicState = MicState.OFF
    active: bool = False
    notice: str = ""


@dataclass(frozen=True, slots=True)
class MicLevel:
    level: float
