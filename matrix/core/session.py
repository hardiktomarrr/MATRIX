from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID, uuid4

from matrix.platform.capabilities import Capabilities


class State(StrEnum):
    CHECKING = "Checking"
    IDLE = "Idle"
    ERROR = "Check failed"


@dataclass(frozen=True, slots=True)
class Session:
    capabilities: Capabilities
    id: UUID = field(default_factory=uuid4)
