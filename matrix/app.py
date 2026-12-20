import os
import sys

from PyQt6.QtWidgets import QApplication

from matrix.config import profile_path
from matrix.core.orchestrator import Orchestrator
from matrix.core.session import Session
from matrix.platform.capabilities import Capabilities
from matrix.platform.session import detect_session
from matrix.security.redaction import Code, diagnostic_logger, install_exception_hooks
from matrix.ui.bridge import Bridge
from matrix.ui.diagnostics import HealthOverlay


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("MATRIX")
    session = Session(Capabilities(detect_session(os.environ, app.platformName())))
    logger = diagnostic_logger(session.id)
    install_exception_hooks(logger)
    bridge = Bridge()
    runner = Orchestrator(session, bridge.events, profile_path(), logger)
    overlay = HealthOverlay(session)
    bridge.health_changed.connect(overlay.show_health)
    bridge.state_changed.connect(overlay.show_state)
    overlay.refresh_requested.connect(runner.refresh)
    app.aboutToQuit.connect(runner.stop)
    overlay.show()
    logger.info(Code.STARTED)
    runner.start()
    result = app.exec()
    if not runner.join():
        logger.error(Code.FAILED)
        return 1
    logger.info(Code.STOPPED)
    return result
