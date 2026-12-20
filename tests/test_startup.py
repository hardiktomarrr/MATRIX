import os
import subprocess
import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QLabel

from matrix.core.events import HealthChanged, SessionStateChanged
from matrix.core.session import Session, State
from matrix.platform.capabilities import Capabilities
from matrix.platform.session import DesktopSession
from matrix.ui.diagnostics import HealthOverlay


@pytest.mark.parametrize("desktop", list(DesktopSession))
def test_window_flags_and_controls(qapp, qtbot, desktop):
    window = HealthOverlay(Session(Capabilities(desktop)))
    qtbot.addWidget(window)
    window.show()
    assert QApplication.instance() is qapp
    assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
    x11 = desktop == DesktopSession.X11
    assert bool(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) == x11
    assert window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) == x11
    if not x11:
        assert window.notice.isVisible() and "frameless" in window.notice.text()
    assert not window.refresh_button.isEnabled()
    window.show_health(HealthChanged((("Camera", "Off"),)))
    window.show_state(SessionStateChanged(State.TIMED_OUT))
    assert not window.refresh_button.isEnabled()
    window.show_state(SessionStateChanged(State.ERROR))
    assert window.refresh_button.isEnabled()
    window.show_state(SessionStateChanged(State.IDLE))
    assert any(item.text() == "Off" for item in window.findChildren(QLabel))
    with qtbot.waitSignal(window.refresh_requested, timeout=500):
        qtbot.mouseClick(window.refresh_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(window.quit_button, Qt.MouseButton.LeftButton)
    assert not window.isVisible()


def test_application_lifecycle(tmp_path):
    """Start the real entry point in a fresh process with its own single QApplication."""
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("launch_check.py"))],
        timeout=12,
        env={**os.environ, "XDG_CONFIG_HOME": str(tmp_path), "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr.count('"event": "started"') == 1
    assert result.stderr.count('"event": "diagnostics_completed"') == 2
    assert result.stderr.count('"event": "stopped"') == 1
    assert "Traceback" not in result.stderr
    assert not (tmp_path / "matrix").exists()


def test_mode_survives_process_restart(tmp_path):
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path), "QT_QPA_PLATFORM": "offscreen"}
    for expected in ("orb", "full", "orb"):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("restart_check.py")), expected],
            env=env,
            timeout=10,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
