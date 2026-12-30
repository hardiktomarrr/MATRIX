from dataclasses import replace

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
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

    def __init__(self, actions, assistant, microphone=None):
        super().__init__()
        self.setWindowTitle("MATRIX · Settings")
        self.resize(625, 635)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(16)
        title = QLabel("MATRIX   /   Settings")
        title.setObjectName("title")
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        self.cloud = QCheckBox("Allow cloud access")
        self.cloud.setToolTip("Allow the selected AI provider to receive conversation text.")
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
        self.ai = ProviderPanel(assistant)
        self.tabs.addTab(self.ai, "AI Provider")
        self.voice = VoicePanel(assistant.voice)
        self.mic = MicrophonePanel(microphone, actions)
        self.voice_tabs = QTabWidget()
        self.voice_tabs.addTab(self.voice, "Speech output")
        self.voice_tabs.addTab(self.mic, "Microphone")
        self.tabs.addTab(self.voice_tabs, "Voice")
        memory = self.page("Memory")
        self.memory = QCheckBox("Save recent conversations and preferences on this device")
        self.memory.clicked.connect(self.change_memory)
        memory.addWidget(self.memory)
        memory.addWidget(
            paragraph(
                "MATRIX saves completed chats, clear preferences and verified app usage "
                "when enabled. Say or type “Remember that…” to save a fact at any time. "
                "Use “Forget <topic>” to remove a memory or “New conversation” to clear the chat."
            )
        )
        self.memory_status = paragraph("")
        memory.addWidget(self.memory_status)
        memory.addStretch()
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

    def reflect(self, view):
        if not view.busy and not view.profile.cloud:
            self.disabling = False
        self.cloud.setChecked(view.profile.cloud and not self.disabling)
        self.cloud.setEnabled(not self.disabling and (view.profile.cloud or not view.busy))
        self.ai.reflect(view)
        self.memory.setChecked(view.memory_enabled)
        self.memory.setEnabled(not view.busy)
        if view.operation == "memory":
            self.memory_status.setText(view.notice)

    def change_memory(self, enabled):
        self.memory.setChecked(not enabled)
        if not self.assistant.submit("memory", enabled):
            self.memory_status.setText("Wait for the current operation to finish.")

    def change_cloud(self, enabled):
        if enabled:
            self.cloud.setChecked(False)
            if not self.assistant.submit("enable"):
                self.ai.result.setText("Wait for the current operation to finish.")
        else:
            self.disabling = True
            self.cloud.setChecked(False)
            self.cloud.setEnabled(False)
            self.assistant.interrupt(disable=True)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            listening = self.microphone.stop() if self.microphone else False
            speaking = self.assistant.voice and self.assistant.voice.occupied()
            if listening or speaking or self.assistant.occupied():
                self.assistant.interrupt()
                event.accept()
                return
        super().keyPressEvent(event)
