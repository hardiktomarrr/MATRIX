import io
import json
import secrets
import sys
import threading
import traceback
from uuid import uuid4

import pytest

from matrix.config import Preferences, save_preferences
from matrix.security import keyring
from matrix.security.redaction import Code, diagnostic_logger, install_exception_hooks


class FakeBackend:
    def __init__(self):
        self.values = {}

    def set_password(self, service, account, value):
        self.values[service, account] = value

    def get_password(self, service, account):
        return self.values.get((service, account))

    def delete_password(self, service, account):
        del self.values[service, account]


def test_key_lifecycle(monkeypatch):
    backend = FakeBackend()
    monkeypatch.setattr(keyring, "_backend", lambda: backend)
    store = keyring.SecretStore(keyring.Provider.GEMINI)
    assert store.masked() is None
    with pytest.raises(ValueError):
        store.save(" ")
    for _ in range(2):
        value = secrets.token_urlsafe()
        store.save(value)
        assert store.read() == value
        assert store.masked() == "••••" + value[-4:]
        assert keyring.SecretStore(keyring.Provider.OPENAI_COMPAT).read() is None
    store.remove()
    assert store.read() is None
    assert not backend.values


def test_secret_scan_after_backend_failure(tmp_path, monkeypatch):
    # Generated per run. No provider credential is used or checked in.
    marker = secrets.token_urlsafe()

    def unavailable():
        raise RuntimeError(marker)

    monkeypatch.setattr(keyring, "_backend", unavailable)
    store = keyring.SecretStore(keyring.Provider.GEMINI)
    stream = io.StringIO()
    correlation = uuid4()
    logger = diagnostic_logger(correlation, stream)
    for module, name in [(sys, "excepthook"), (sys, "unraisablehook"), (threading, "excepthook")]:
        monkeypatch.setattr(module, name, getattr(module, name))
    install_exception_hooks(logger)
    for operation in (store.read, store.remove, lambda: store.save(marker)):
        with pytest.raises(keyring.SecretUnavailable) as error:
            operation()
        assert marker not in "".join(traceback.format_exception(error.value))
    try:
        unavailable()
    except RuntimeError:
        logger.exception("request %s", marker)
        logger.error(marker)
        sys.excepthook(*sys.exc_info())
        threading.excepthook(marker)
        sys.unraisablehook(marker)
    save_preferences(tmp_path / "primary.json", Preferences())
    output = stream.getvalue()
    records = [json.loads(line) for line in output.splitlines()]
    assert [record["event"] for record in records] == ["[redacted]"] * 2 + [Code.CRASH] * 3
    assert all(record["correlation_id"] == str(correlation) for record in records)
    assert marker not in output
    assert all(marker.encode() not in item.read_bytes() for item in tmp_path.iterdir())
