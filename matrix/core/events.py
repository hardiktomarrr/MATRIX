from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock

from matrix.audio.events import AudioLevel, VoiceChanged
from matrix.audio.input_events import MicChanged, MicLevel
from matrix.core.session import State
from matrix.providers.base import Provider, Status
from matrix.providers.profile import Profile
from matrix.tools.contracts import Confirmation, Outcome


@dataclass(frozen=True, slots=True)
class SessionStateChanged:
    state: State


@dataclass(frozen=True, slots=True)
class HealthChanged:
    rows: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class AssistantChanged:
    profile: Profile = Profile()
    busy: bool = False
    cloud_active: bool = False
    operation: str = ""
    notice: str = ""
    transcript: str = field(default="", repr=False)
    answer: str = field(default="", repr=False)
    mask: str = field(default="", repr=False)
    masked_provider: Provider | None = None
    local: bool = False
    action: str = ""
    action_id: str = ""
    confirmation: Confirmation | None = None
    action_outcome: Outcome | None = None
    undo_available: bool = False
    memory_enabled: bool = False

    @property
    def status(self):
        current = self.profile.get()
        if current.status in (Status.MISSING, Status.REJECTED):
            return current.status
        if not current.options.local and not (self.profile.cloud and current.options.text):
            return Status.BLOCKED
        return current.status


Event = (
    SessionStateChanged
    | HealthChanged
    | AssistantChanged
    | VoiceChanged
    | AudioLevel
    | MicChanged
    | MicLevel
)


class EventBus:
    """One pending snapshot per type and at most one queued Qt wake-up.

    Only replaceable observations belong here. Cancellation uses a separate path.
    """

    def __init__(self, notify: Callable[[], None]):
        self._notify = notify
        self._lock = Lock()
        self._pending: dict[type[Event], Event] = {}

    def publish(self, event: Event) -> None:
        if type(event) not in (
            SessionStateChanged,
            HealthChanged,
            AssistantChanged,
            VoiceChanged,
            AudioLevel,
            MicChanged,
            MicLevel,
        ):
            raise TypeError("Unsupported event")
        with self._lock:
            wake = not self._pending
            if isinstance(event, VoiceChanged):
                self._pending.pop(AudioLevel, None)
            if isinstance(event, MicChanged):
                self._pending.pop(MicLevel, None)
            self._pending.pop(type(event), None)
            self._pending[type(event)] = event
        if wake:
            self._notify()

    def drain(self) -> tuple[Event, ...]:
        with self._lock:
            batch = tuple(self._pending.values())
            self._pending.clear()
            return batch
