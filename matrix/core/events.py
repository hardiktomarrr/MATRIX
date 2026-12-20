from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

from matrix.core.session import State


@dataclass(frozen=True, slots=True)
class SessionStateChanged:
    state: State


@dataclass(frozen=True, slots=True)
class HealthChanged:
    rows: tuple[tuple[str, str], ...]


Event = SessionStateChanged | HealthChanged


class EventBus:
    """One pending snapshot per type and at most one queued Qt wake-up.

    Only replaceable observations belong here. Cancellation uses a separate path.
    """

    def __init__(self, notify: Callable[[], None]):
        self._notify = notify
        self._lock = Lock()
        self._pending: dict[type[Event], Event] = {}

    def publish(self, event: Event) -> None:
        if type(event) not in (SessionStateChanged, HealthChanged):
            raise TypeError("Unsupported event")
        with self._lock:
            wake = not self._pending
            self._pending.pop(type(event), None)
            self._pending[type(event)] = event
        if wake:
            self._notify()

    def drain(self) -> tuple[Event, ...]:
        with self._lock:
            batch = tuple(self._pending.values())
            self._pending.clear()
            return batch
