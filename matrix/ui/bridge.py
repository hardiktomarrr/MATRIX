from PyQt6.QtCore import QObject, Qt, pyqtSignal, pyqtSlot

from matrix.core.events import AssistantChanged, EventBus, HealthChanged, SessionStateChanged


class Bridge(QObject):
    _ready = pyqtSignal()
    assistant_changed = pyqtSignal(AssistantChanged)
    health_changed = pyqtSignal(HealthChanged)
    state_changed = pyqtSignal(SessionStateChanged)

    def __init__(self):
        super().__init__()
        self.events = EventBus(self._ready.emit)
        self._ready.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    @pyqtSlot()
    def _deliver(self) -> None:
        for event in self.events.drain():
            if isinstance(event, HealthChanged):
                self.health_changed.emit(event)
            elif isinstance(event, AssistantChanged):
                self.assistant_changed.emit(event)
            else:
                self.state_changed.emit(event)
