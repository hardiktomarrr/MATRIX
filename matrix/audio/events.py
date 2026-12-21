"""Only state and numeric levels cross the UI bridge, never text or PCM."""

from dataclasses import dataclass
from enum import StrEnum

from matrix.audio.profile import VoiceProfile


class VoiceEvent(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    PREPARING = "preparing"
    STARTED = "speech_started"
    LEVEL = "audio_level"
    PAUSED = "speech_paused"
    ENDED = "speech_ended"
    INTERRUPTED = "interrupted"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class VoiceChanged:
    kind: VoiceEvent = VoiceEvent.IDLE
    profile: VoiceProfile = VoiceProfile()
    notice: str = ""

    @property
    def playing(self):
        return self.kind == VoiceEvent.STARTED

    @property
    def active(self):
        return self.playing or self.kind in (VoiceEvent.PAUSED, VoiceEvent.PREPARING)


@dataclass(frozen=True, slots=True)
class AudioLevel:
    level: float
    kind: VoiceEvent = VoiceEvent.LEVEL
