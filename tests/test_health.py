import os
import subprocess

import pytest

from matrix.core import health
from matrix.platform.capabilities import Capabilities
from matrix.platform.session import DesktopSession
from matrix.security import keyring


def test_degraded_health(tmp_path, monkeypatch):
    path = tmp_path / "primary.json"
    path.write_text("invalid")
    for func in ("audio_installed", "sqlite_usable", "service_available"):
        monkeypatch.setattr(health, func, lambda: False)
    rows = dict(health.check_health(path, Capabilities(DesktopSession.WAYLAND)))
    assert "Defaults" in rows["Preferences"]
    for name in ("Microphone", "Camera", "Screen sharing", "Memory"):
        assert rows[name].startswith("Off")
    for name in ("Speakers", "Secret Service", "Screen capture", "Global input", "Window control"):
        assert rows[name].startswith("Unavailable")
    assert "Cloud off" in rows["AI provider"]


def test_profile_fifo_does_not_block_startup(tmp_path):
    path = tmp_path / "primary.json"
    os.mkfifo(path)
    assert "Defaults" in health.check_profile(path)[1]


@pytest.mark.parametrize("error", [OSError(), subprocess.TimeoutExpired("gdbus", 1.5)])
def test_dbus_unavailable(monkeypatch, error):
    def fail(*args, **kwargs):
        assert kwargs["timeout"] <= 1.5
        raise error

    monkeypatch.setattr(subprocess, "run", fail)
    assert not keyring.service_available()
