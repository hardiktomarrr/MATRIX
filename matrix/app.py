import os
import sys

from PyQt6.QtWidgets import QApplication

from matrix.audio.controller import VoiceController
from matrix.config import profile_path
from matrix.core.orchestrator import Orchestrator
from matrix.core.session import Session
from matrix.platform.capabilities import Capabilities
from matrix.platform.session import detect_session
from matrix.security.redaction import Code, diagnostic_logger, install_exception_hooks
from matrix.ui.bridge import Bridge
from matrix.ui.desktop import DesktopWorker
from matrix.ui.modes import ModeManager
from matrix.ui.theme import install_theme


def main() -> int:
    app = QApplication(sys.argv)
    install_theme(app)
    app.setApplicationName("MATRIX")
    app.setQuitOnLastWindowClosed(False)
    session = Session(Capabilities(detect_session(os.environ, app.platformName())))
    logger = diagnostic_logger(session.id)
    install_exception_hooks(logger)
    bridge = Bridge()
    voice = VoiceController(bridge.events, profile_path().with_name("primary-voice.json"))
    runner = Orchestrator(session, bridge.events, profile_path(), logger, voice=voice)
    desktop = DesktopWorker(profile_path().with_name("primary-ui.json"))
    manager = ModeManager(session, desktop, bridge, runner.assistant)
    manager.actions.quit.connect(app.quit)
    manager.health.refresh_requested.connect(runner.refresh)
    app.aboutToQuit.connect(runner.stop)
    app.aboutToQuit.connect(manager.shutdown)
    app.aboutToQuit.connect(voice.close)
    logger.info(Code.STARTED)
    voice.start()
    desktop.thread.start()
    runner.start()
    result = app.exec()
    desktop.thread.join(4)
    voice_stopped = voice.join()
    if not runner.join() or desktop.thread.is_alive() or not voice_stopped:
        logger.error(Code.FAILED)
        return 1
    logger.info(Code.STOPPED)
    return result
