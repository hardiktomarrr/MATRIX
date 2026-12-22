from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID, uuid4

from matrix.platform.capabilities import Capabilities


class State(StrEnum):
    CHECKING = "Checking"
    IDLE = "Idle"
    TIMED_OUT = "Timed out"
    ERROR = "Error"
    LISTENING = "Listening"
    THINKING = "Thinking"
    SPEAKING = "Speaking"
    EXECUTING = "Task running"
    BLOCKED = "Privacy blocked"


@dataclass(slots=True)
class Interaction:
    """Main-thread presentation state. Health checks never replace an active turn."""

    state: State = State.IDLE
    transcript: str = ""
    task: str = ""
    cloud: bool = False
    provider_status: str = "Not configured"
    preview: str = ""
    notice: str = ""
    busy: bool = False
    audio_level: float = 0.0
    speech_status: str = "Voice unavailable"
    mic_status: str = "off"
    mic_enabled: bool = False
    mic_active: bool = False
    mic_ptt: bool = False


@dataclass(frozen=True, slots=True)
class Session:
    capabilities: Capabilities
    id: UUID = field(default_factory=uuid4)
    interaction: Interaction = field(default_factory=Interaction, compare=False)
