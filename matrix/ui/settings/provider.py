from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from matrix.core.events import AssistantChanged
from matrix.providers.base import Options, Provider

NAMES = {
    Provider.GEMINI: "Gemini",
    Provider.OPENAI_COMPAT: "OpenAI-compatible",
    Provider.OLLAMA: "Ollama · Local",
}


def note(text):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class ProviderPanel(QWidget):
    def __init__(self, assistant):
        super().__init__()
        self.assistant = assistant
        self.view = AssistantChanged()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.form = QFormLayout()
        self.form.setVerticalSpacing(9)
        layout.addLayout(self.form)
        self.provider = QComboBox()
        self.provider.addItems(list(NAMES.values()))
        self.form.addRow("Provider", self.provider)
        self.model = QLineEdit()
        self.model.setMaxLength(120)
        self.form.addRow("Model", self.model)
        self.endpoint = QLineEdit()
        self.endpoint.setMaxLength(260)
        self.endpoint.setPlaceholderText("https://…/v1")
        self.form.addRow("Base URL", self.endpoint)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setInputMethodHints(
            Qt.InputMethodHint.ImhSensitiveData | Qt.InputMethodHint.ImhNoPredictiveText
        )
        # The field is read directly once on submit. Never dispatch its text in Qt signals.
        self.key.blockSignals(True)
        self.key.setAccessibleName("Provider API key")
        self.key_row = QWidget()
        key_box = QHBoxLayout(self.key_row)
        key_box.setContentsMargins(0, 0, 0, 0)
        key_box.addWidget(self.key)
        self.show_key = QPushButton("Hold to show")
        self.show_key.pressed.connect(self._reveal)
        self.show_key.released.connect(self._hide)
        key_box.addWidget(self.show_key)
        self.form.addRow("API key", self.key_row)
        self.timeout = QSpinBox()
        self.timeout.setRange(3, 120)
        self.timeout.setSuffix(" seconds")
        self.form.addRow("Timeout", self.timeout)
        self.classes = QWidget()
        row = QHBoxLayout(self.classes)
        row.setContentsMargins(0, 0, 0, 0)
        self.text = QCheckBox("Text")
        row.addWidget(self.text)
        for name in ("Audio", "Camera", "Screen"):
            field = QCheckBox(name)
            field.setEnabled(False)
            field.setToolTip("Unavailable in this text-only release")
            row.addWidget(field)
        self.form.addRow("Cloud data", self.classes)
        self.disclosure = note("")
        layout.addWidget(self.disclosure)
        self.ack = QCheckBox("I understand what is sent to this provider")
        layout.addWidget(self.ack)
        self.summary = note("")
        self.summary.setObjectName("summary")
        layout.addWidget(self.summary)
        self.result = note("")
        self.result.setMinimumHeight(42)
        layout.addWidget(self.result)
        buttons = QHBoxLayout()
        self.remove = QPushButton("Remove key")
        self.remove.clicked.connect(lambda: self.perform("remove"))
        buttons.addWidget(self.remove)
        buttons.addStretch()
        self.save = QPushButton("Save")
        self.save.clicked.connect(lambda: self.perform("save"))
        buttons.addWidget(self.save)
        self.test = QPushButton("Test connection")
        self.test.setObjectName("primary")
        self.test.clicked.connect(lambda: self.perform("test"))
        buttons.addWidget(self.test)
        layout.addLayout(buttons)
        self.cancel = QPushButton("Stop test")
        self.cancel.clicked.connect(lambda: self.assistant.interrupt())
        layout.addWidget(self.cancel)
        self.provider.currentIndexChanged.connect(self.select)
        self.endpoint.textEdited.connect(lambda: self.ack.setChecked(False))
        self.select()

    @property
    def name(self):
        return list(NAMES)[self.provider.currentIndex()]

    def _reveal(self):
        self.key.setEchoMode(QLineEdit.EchoMode.Normal)
        QTimer.singleShot(5000, self._hide)

    def _hide(self):
        self.key.setEchoMode(QLineEdit.EchoMode.Password)

    def erase(self):
        self._hide()
        self.key.setText("")

    def hideEvent(self, event):
        self.erase()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.select()

    def select(self):
        self.erase()
        current = self.view.profile.get(self.name)
        opt = current.options
        self.model.setText(opt.model)
        self.model.setPlaceholderText(
            "Automatic · First installed local chat model" if opt.local else "Enter a model ID"
        )
        self.endpoint.setText(opt.base_url)
        self.timeout.setValue(opt.timeout)
        self.text.setChecked(opt.text)
        self.ack.setChecked(opt.acknowledged)
        self.form.setRowVisible(self.endpoint, self.name == Provider.OPENAI_COMPAT)
        self.form.setRowVisible(self.key_row, not opt.local)
        self.form.setRowVisible(self.classes, not opt.local)
        self.ack.setVisible(not opt.local)
        self.remove.setVisible(not opt.local)
        self.result.clear()
        if opt.local:
            self.disclosure.setText(
                "Uses Ollama on 127.0.0.1 only. No key required. "
                "Testing sends a short prompt and selects this model on success."
            )
        else:
            self.disclosure.setText(
                "The selected endpoint receives your message, relevant earlier turns and "
                "saved facts, and the assistant and owner names. Media stays local. "
                "Testing sends “Reply OK.” and may use quota. Success saves the connection. "
                "Save without testing stores an unverified key."
            )
        self.reflect(self.view, reset=True)
        if (
            current.stored
            and self.isVisible()
            and not self.view.busy
            and self.view.masked_provider != self.name
        ):
            self.assistant.submit("mask", opt)

    def reflect(self, view, *, reset=False):
        first = not self.view.operation
        self.view = view
        if first and view.operation == "ready":
            self.provider.setCurrentIndex(list(NAMES).index(view.profile.active))
            self.select()
            return
        conn = view.profile.get(self.name)
        for widget in (
            self.provider,
            self.key,
            self.show_key,
            self.save,
            self.test,
            self.timeout,
            self.model,
            self.text,
            self.ack,
        ):
            widget.setEnabled(not view.busy)
        self.endpoint.setEnabled(not conn.stored and not view.busy)
        self.endpoint.setToolTip(
            "Remove the saved key before changing endpoints."
            if conn.stored
            else "HTTPS base URL, including the API version"
        )
        self.remove.setEnabled(conn.stored and not view.busy)
        self.cancel.setVisible(view.busy and view.operation == "test")
        masked = view.mask if view.masked_provider == self.name else ""
        placeholder = masked or ("Saved in Secret Service" if conn.stored else "Paste key")
        self.key.setPlaceholderText(placeholder)
        active = "Selected" if view.profile.active == self.name else "Not selected"
        self.summary.setText(f"{active}   ·   {conn.status.value}")
        if reset:
            return
        if view.busy:
            if view.operation == "test":
                self.result.setText("Testing connection…")
            elif view.operation == "chat":
                self.result.setText("Message in progress. Stop it before editing the connection.")
        elif view.operation == "chat":
            self.result.setText(view.notice)
        else:
            self.result.setText(view.notice)
            if view.operation in ("save", "test", "remove") and (
                view.notice.startswith(("Connection successful", "Saved", "Key removed"))
            ):
                self.erase()
                self.ack.setChecked(conn.options.acknowledged)

    def perform(self, operation):
        opt = self.view.profile.get(self.name).options
        key = ""
        if operation != "remove":
            try:
                opt = Options(
                    self.name,
                    self.model.text().strip(),
                    self.endpoint.text().strip().rstrip("/"),
                    self.timeout.value(),
                    self.text.isChecked(),
                    self.ack.isChecked(),
                )
            except ValueError:
                self.result.setText(
                    "Check the model and HTTPS base URL. Do not include "
                    "credentials, query strings or fragments."
                )
                return
            if not opt.local:
                if not opt.acknowledged:
                    self.result.setText("Acknowledge the disclosure above before continuing.")
                    return
                if operation == "test" and not (self.view.profile.cloud and opt.text):
                    self.result.setText("Enable cloud access and Text to test this provider.")
                    return
                key = self.key.text().strip()
                if key and (key in opt.model or key in opt.base_url):
                    self.result.setText("Credentials belong only in the API key field.")
                    return
        if not self.assistant.submit(operation, opt, secret=key):
            self.result.setText("AI service busy or unavailable. Check settings and retry.")
