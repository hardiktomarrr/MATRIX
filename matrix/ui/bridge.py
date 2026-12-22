from PyQt6.QtCore import QObject, Qt, pyqtSignal, pyqtSlot

from matrix.audio.events import AudioLevel, VoiceChanged
from matrix.audio.input_events import MicChanged, MicLevel
from matrix.core.appearance import Mode
from matrix.core.events import AssistantChanged, EventBus, HealthChanged, SessionStateChanged


class Bridge(QObject):
    _ready = pyqtSignal()
    voice_changed = pyqtSignal(VoiceChanged)
    audio_level = pyqtSignal(AudioLevel)
    mic_changed = pyqtSignal(MicChanged)
    mic_level = pyqtSignal(MicLevel)
    voice_mode_requested = pyqtSignal(Mode)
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
            if isinstance(event, VoiceChanged):
                self.voice_changed.emit(event)
            elif isinstance(event, AudioLevel):
                self.audio_level.emit(event)
            elif isinstance(event, MicChanged):
                self.mic_changed.emit(event)
            elif isinstance(event, MicLevel):
                self.mic_level.emit(event)
            elif isinstance(event, HealthChanged):
                self.health_changed.emit(event)
            elif isinstance(event, AssistantChanged):
                self.assistant_changed.emit(event)
            else:
                self.state_changed.emit(event)
