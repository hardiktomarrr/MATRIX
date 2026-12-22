"""Local playback controls in the existing Voice tab."""

from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from matrix.audio.engines import SPEAKERS
from matrix.audio.events import VoiceEvent
from matrix.audio.profile import Style, VoiceProfile

STATUS = {
    VoiceEvent.IDLE: "Ready to preview",
    VoiceEvent.THINKING: "Waiting for a reply…",
    VoiceEvent.PREPARING: "Preparing local speech…",
    VoiceEvent.STARTED: "Speaking locally",
    VoiceEvent.PAUSED: "Speech paused",
    VoiceEvent.INTERRUPTED: "Stopped",
    VoiceEvent.ENDED: "Playback finished",
}


class VoicePanel(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.reflecting = False
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        self.enabled = QCheckBox("Read new replies aloud")
        layout.addWidget(self.enabled)
        info = QLabel(
            "Speech stays on this device. People nearby may hear replies. "
            "Microphone controls are in the adjacent tab. Changes apply immediately."
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        form = QFormLayout()
        self.engine = QComboBox()
        for name, key in (
            ("Piper · Northern England", "piper"),
            ("Kokoro · British", "kokoro"),
            ("LuxTTS · Local reference", "lux"),
        ):
            self.engine.addItem(name, key)
        form.addRow("Voice engine", self.engine)
        self.speaker = QComboBox()
        for name in SPEAKERS:
            self.speaker.addItem(name.capitalize(), name)
        form.addRow("Kokoro speaker", self.speaker)
        self.style = QComboBox()
        for style in Style:
            self.style.addItem(style.value.capitalize(), style.value)
        form.addRow("Delivery", self.style)
        self.rate = QDoubleSpinBox()
        self.rate.setRange(0.75, 1.25)
        self.rate.setSingleStep(0.05)
        self.rate.setSuffix(" ×")
        self.rate.setKeyboardTracking(False)
        form.addRow("Base speed", self.rate)
        layout.addLayout(form)
        self.reference = QLabel(
            "Use an authorised recording and matching transcript. "
            "See the local voice guide for the required format."
        )
        self.reference.setWordWrap(True)
        layout.addWidget(self.reference)
        row = QHBoxLayout()
        self.preview = QPushButton("Preview voice")
        self.pause = QPushButton("Pause")
        self.stop = QPushButton("Stop")
        for button in (self.preview, self.pause, self.stop):
            button.setAutoDefault(False)
            row.addWidget(button)
        layout.addLayout(row)
        self.status = QLabel("Loading preferences…" if controller else "Local speech unavailable")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addStretch()
        self.setEnabled(False)
        if controller:
            self.preview.clicked.connect(controller.preview)
            self.stop.clicked.connect(lambda: controller.stop())
            self.pause.clicked.connect(lambda: controller.pause(not self.paused))
            for box in (self.engine, self.speaker, self.style):
                box.currentIndexChanged.connect(self.change)
            self.rate.valueChanged.connect(self.change)
            self.enabled.toggled.connect(self.change)

    def change(self):
        if not self.reflecting:
            self.controller.configure(
                VoiceProfile(
                    enabled=self.enabled.isChecked(),
                    engine=self.engine.currentData(),
                    speaker=self.speaker.currentData(),
                    rate=self.rate.value(),
                    style=Style(self.style.currentData()),
                )
            )

    def reflect(self, event):
        self.reflecting = True
        self.setEnabled(True)
        profile = event.profile
        self.enabled.setChecked(profile.enabled)
        self.rate.setValue(profile.rate)
        for box, value in (
            (self.engine, profile.engine),
            (self.speaker, profile.speaker),
            (self.style, profile.style.value),
        ):
            box.setCurrentIndex(box.findData(value))
        self.speaker.setEnabled(profile.engine == "kokoro")
        self.reference.setVisible(profile.engine == "lux")
        self.paused = event.kind == VoiceEvent.PAUSED
        self.pause.setText("Resume" if self.paused else "Pause")
        self.pause.setEnabled(self.paused or event.playing)
        self.stop.setEnabled(event.active or event.kind == VoiceEvent.THINKING)
        self.status.setText(event.notice or STATUS.get(event.kind, "Speech unavailable"))
        self.reflecting = False
