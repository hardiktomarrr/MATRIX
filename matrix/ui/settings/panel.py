from dataclasses import replace

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from matrix.core.appearance import SHORTCUTS, Mode
from matrix.providers.base import Provider
from matrix.ui.settings.microphone import MicrophonePanel
from matrix.ui.settings.provider import ProviderPanel
from matrix.ui.settings.voice import VoicePanel
from matrix.ui.theme import panel_style


def paragraph(text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class Settings(QDialog):
    applied = pyqtSignal(object)

    def __init__(self, actions, weather, assistant, microphone=None):
        super().__init__()
        self.setWindowTitle("MATRIX · Settings")
        self.resize(625, 635)
        self.weather = weather
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(16)
        title = QLabel("MATRIX   /   Settings")
        title.setObjectName("title")
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        self.cloud = QCheckBox("Allow cloud access")
        self.cloud.setToolTip("Applies to AI and weather. Turn off to stop both immediately.")
        self.cloud.clicked.connect(self.change_cloud)
        header.addWidget(self.cloud)
        root.addLayout(header)
        self.assistant = assistant
        self.microphone = microphone
        self.disabling = False
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        interface = self.page("Interface")
        form = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItems(["Orb Mode", "Full Interface"])
        form.addRow("Interface and startup mode", self.mode)
        self.keys = QComboBox()
        self.keys.addItems(SHORTCUTS)
        form.addRow("Global mode shortcut", self.keys)
        self.shortcut_status = paragraph("Checking shortcut availability…")
        form.addRow("", self.shortcut_status)
        self.scale = QComboBox()
        self.scale.addItems(["85%", "100%", "115%", "130%"])
        form.addRow("Display scale", self.scale)
        self.reduced = QCheckBox("Reduce motion")
        self.contrast = QCheckBox("High contrast")
        form.addRow(self.reduced, self.contrast)
        interface.addLayout(form)
        self.save_status = paragraph("The last selected mode is restored at startup.")
        interface.addWidget(self.save_status)
        interface.addStretch()
        privacy = self.page("Privacy")
        privacy.addWidget(
            paragraph(
                "Camera, screen sharing and memory are off. "
                "Cloud access covers AI and weather. Disable it above to stop both."
            )
        )
        mic_privacy = QPushButton("Microphone settings")
        mic_privacy.clicked.connect(lambda: actions.settings.emit("Microphone"))
        privacy.addWidget(mic_privacy)
        privacy.addWidget(
            paragraph(
                "Weather & location   /   One forecast\n"
                "Open-Meteo will receive coordinates rounded to 0.1° and your IP address. "
                "MATRIX keeps the forecast only for this session."
            )
        )
        coords = QFormLayout()
        self.latitude = QDoubleSpinBox()
        self.longitude = QDoubleSpinBox()
        for field, maximum, title in [
            (self.latitude, 90, "Latitude"),
            (self.longitude, 180, "Longitude"),
        ]:
            field.setDecimals(1)
            field.setRange(-maximum - 0.1, maximum)
            field.setValue(field.minimum())
            field.setSpecialValueText("Enter degrees")
            coords.addRow(title, field)
            field.valueChanged.connect(self._enable_request)
        privacy.addLayout(coords)
        self.consent = QCheckBox("Allow this cloud request to Open-Meteo")
        self.consent.toggled.connect(self._enable_request)
        privacy.addWidget(self.consent)
        self.send = QPushButton("Get forecast")
        self.send.setEnabled(False)
        self.send.clicked.connect(self._weather)
        privacy.addWidget(self.send)
        self.disable = QPushButton("Disable cloud and clear weather")
        self.disable.clicked.connect(lambda: self.change_cloud(False))
        privacy.addWidget(self.disable)
        privacy.addStretch()
        self.ai = ProviderPanel(assistant)
        self.tabs.addTab(self.ai, "AI Provider")
        self.voice = VoicePanel(assistant.voice)
        self.mic = MicrophonePanel(microphone, actions)
        self.voice_tabs = QTabWidget()
        self.voice_tabs.addTab(self.voice, "Speech output")
        self.voice_tabs.addTab(self.mic, "Microphone")
        self.tabs.addTab(self.voice_tabs, "Voice")
        for name, message in [
            ("Memory", "Memory is off. No transcript or activity history is saved."),
            ("Routines", "Routine authoring and execution are unavailable."),
        ]:
            layout = self.page(name)
            layout.addWidget(paragraph(message))
            layout.addStretch()
        row = QHBoxLayout()
        health = QPushButton("System health")
        health.clicked.connect(actions.health.emit)
        row.addWidget(health)
        row.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        self.save_button = QPushButton("Apply interface")
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(self._apply)
        row.addWidget(self.save_button)
        self.tabs.currentChanged.connect(lambda i: self.save_button.setVisible(i == 0))
        root.addLayout(row)

    def page(self, name):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        self.tabs.addTab(widget, name)
        return layout

    def present(self, name, prefs):
        self.prefs = prefs
        if name == "Microphone":
            name = "Voice"
            self.voice_tabs.setCurrentWidget(self.mic)
        self.ai.provider.setCurrentIndex(list(Provider).index(self.ai.view.profile.active))
        self.setStyleSheet(panel_style(prefs.high_contrast))
        self.mode.setCurrentIndex(int(prefs.mode == Mode.FULL))
        self.keys.setCurrentText(prefs.hotkey)
        self.scale.setCurrentText(f"{prefs.scale}%")
        self.reduced.setChecked(prefs.reduced_motion)
        self.contrast.setChecked(prefs.high_contrast)
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == name:
                self.tabs.setCurrentIndex(index)
        self.show()
        self.raise_()
        self.activateWindow()

    def _apply(self):
        self.applied.emit(
            replace(
                self.prefs,
                mode=Mode.FULL if self.mode.currentIndex() else Mode.ORB,
                scale=int(self.scale.currentText()[:-1]),
                hotkey=self.keys.currentText(),
                reduced_motion=self.reduced.isChecked(),
                high_contrast=self.contrast.isChecked(),
            )
        )
        self.accept()

    def _enable_request(self):
        self.send.setEnabled(
            self.cloud.isChecked()
            and self.consent.isChecked()
            and all(field.value() > field.minimum() for field in (self.latitude, self.longitude))
        )

    def reflect(self, view):
        if not view.busy and not view.profile.cloud:
            self.disabling = False
        self.cloud.setChecked(view.profile.cloud and not self.disabling)
        self.cloud.setEnabled(not self.disabling and (view.profile.cloud or not view.busy))
        self._enable_request()
        self.ai.reflect(view)

    def change_cloud(self, enabled):
        if enabled:
            self.cloud.setChecked(False)
            if not self.assistant.submit("enable"):
                self.ai.result.setText("Wait for the current operation to finish.")
        else:
            self.disabling = True
            self.cloud.setChecked(False)
            self.cloud.setEnabled(False)
            self.clear_weather()
            self.assistant.interrupt(disable=True)
        self._enable_request()

    def _weather(self):
        if self.send.isEnabled():
            self.weather.request(self.latitude.value(), self.longitude.value())
            self._reset()
            self.accept()

    def _reset(self):
        self.consent.setChecked(False)
        for field in (self.latitude, self.longitude):
            field.setValue(field.minimum())

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            listening = self.microphone.stop() if self.microphone else False
            speaking = self.assistant.voice and self.assistant.voice.occupied()
            if listening or speaking or self.assistant.occupied():
                self.assistant.interrupt()
                event.accept()
                return
        super().keyPressEvent(event)

    def reject(self):
        self._reset()
        super().reject()

    def clear_weather(self):
        self._reset()
        self.weather.clear()
