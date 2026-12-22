"""Microphone consent and activation settings."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from matrix.audio.input_events import InputMode, InputProfile, MicState


class MicrophonePanel(QWidget):
    def __init__(self, controller, actions):
        super().__init__()
        self.controller = controller
        self.reflecting = False
        layout = QVBoxLayout(self)
        info = QLabel(
            "Wake and recognition run offline. Audio is never saved or sent to the AI provider. "
            "Recognised requests go to your selected provider under its existing text permissions. "
            "Voice requests receive spoken replies."
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        form = QFormLayout()
        self.mode = QComboBox()
        for mode in InputMode:
            self.mode.addItem(mode.value, mode)
        form.addRow("Microphone activation", self.mode)
        layout.addLayout(form)
        self.follow = QCheckBox("Allow an 8-second spoken follow-up after each reply")
        self.follow.setToolTip(
            "Wake-word mode only. The previous voice question and answer may be sent as "
            "text context to the same selected provider for the follow-up."
        )
        layout.addWidget(self.follow)
        self.interrupt = QCheckBox("Listen for “MATRIX stop” during replies (headphones)")
        self.interrupt.setToolTip(
            "Only the local interrupt detector is active while speaking. "
            "Headphones are recommended to avoid false activation from speakers."
        )
        layout.addWidget(self.interrupt)
        context = QLabel(
            "Follow-ups may include the previous spoken exchange as text to the same "
            "provider. No conversation context is written to disk."
        )
        context.setWordWrap(True)
        layout.addWidget(context)
        hint = QLabel(
            "Wake phrase: Hey MATRIX. Wait for Listening or say your question with the phrase. "
            "In push-to-talk mode, hold Talk and release to send. "
            "By default the microphone closes during replies to avoid speaker echo. "
            "Use Stop, Escape or Talk to interrupt."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.status = QLabel("Microphone unavailable" if not controller else "Loading preferences…")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.talk = QPushButton("Talk")
        self.talk.setAutoDefault(False)
        self.talk.pressed.connect(actions.talk_pressed.emit)
        self.talk.released.connect(actions.talk_released.emit)
        layout.addWidget(self.talk)
        self.mute = QPushButton("Mute microphone")
        self.mute.clicked.connect(actions.mute.emit)
        layout.addWidget(self.mute)
        layout.addStretch()
        self.setEnabled(False)
        if controller:
            self.mode.currentIndexChanged.connect(self.change)
            self.follow.toggled.connect(self.change)
            self.interrupt.toggled.connect(self.change)

    def change(self):
        if not self.reflecting:
            self.controller.configure(
                InputProfile(
                    self.mode.currentData(), self.follow.isChecked(), self.interrupt.isChecked()
                )
            )

    def reflect(self, event):
        self.reflecting = True
        self.setEnabled(True)
        self.mode.setCurrentIndex(list(InputMode).index(event.profile.mode))
        self.follow.setChecked(event.profile.follow_up)
        self.follow.setEnabled(event.profile.mode == InputMode.WAKE)
        self.interrupt.setChecked(event.profile.spoken_interrupt)
        self.interrupt.setEnabled(event.profile.mode == InputMode.WAKE)
        enabled = event.profile.mode != InputMode.OFF
        self.mute.setEnabled(enabled)
        self.talk.setEnabled(enabled)
        if event.profile.mode == InputMode.PTT:
            self.talk.setText("Hold to talk")
        elif event.state == MicState.LISTENING:
            self.talk.setText("Finish speaking")
        else:
            self.talk.setText("Talk" if event.state != MicState.ERROR else "Retry Talk")
        text = event.state.value
        if event.active:
            text += " · Microphone active"
        if event.notice:
            text += " · " + event.notice
        self.status.setText(text)
        self.reflecting = False
