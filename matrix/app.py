import os
import sys

from PyQt6.QtWidgets import QApplication

from matrix.audio.controller import VoiceController
from matrix.audio.input_controller import InputController
from matrix.config import profile_path
from matrix.core.orchestrator import Orchestrator
from matrix.core.session import Session
from matrix.platform.capabilities import Capabilities
from matrix.platform.session import detect_session
from matrix.security.redaction import Code, diagnostic_logger, install_exception_hooks
from matrix.tools.desktop import probe_windows
from matrix.ui.bridge import Bridge
from matrix.ui.desktop import DesktopWorker
from matrix.ui.modes import ModeManager
from matrix.ui.theme import install_theme


def main() -> int:
    app = QApplication(sys.argv)
    install_theme(app)
    app.setApplicationName("MATRIX")
    app.setQuitOnLastWindowClosed(False)
    desktop_session = detect_session(os.environ, app.platformName())
    session = Session(Capabilities(desktop_session, window_control=probe_windows(desktop_session)))
    logger = diagnostic_logger(session.id)
    install_exception_hooks(logger)
    bridge = Bridge()
    voice = VoiceController(bridge.events, profile_path().with_name("primary-voice.json"))
    runner = Orchestrator(session, bridge.events, profile_path(), logger, voice=voice)
    desktop = DesktopWorker(profile_path().with_name("primary-ui.json"))
    assistant = runner.assistant
    microphone = InputController(
        bridge.events,
        profile_path().with_name("primary-mic.json"),
        lambda text, follow: assistant.submit("chat", prompt=text, spoken=True, follow=follow),
        lambda: assistant.occupied() or voice.occupied(),
        assistant.interrupt,
        switch_mode=bridge.voice_mode_requested.emit,
    )
    manager = ModeManager(session, desktop, bridge, assistant, microphone=microphone)
    manager.actions.quit.connect(app.quit)
    manager.health.refresh_requested.connect(runner.refresh)
    app.aboutToQuit.connect(runner.stop)
    app.aboutToQuit.connect(manager.shutdown)
    app.aboutToQuit.connect(microphone.close)
    app.aboutToQuit.connect(voice.close)
    logger.info(Code.STARTED)
    voice.start()
    desktop.thread.start()
    runner.start()
    microphone.start()
    result = app.exec()
    desktop.thread.join(4)
    mic_stopped = microphone.join()
    voice_stopped = voice.join()
    if not runner.join() or desktop.thread.is_alive() or not voice_stopped or not mic_stopped:
        logger.error(Code.FAILED)
        return 1
    logger.info(Code.STOPPED)
    return result
