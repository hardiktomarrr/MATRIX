import importlib
import pkgutil
import sys

from PyQt6.QtWidgets import QApplication

import matrix


def test_every_module_imports_without_starting_app_or_sensors():
    app = QApplication.instance()
    before = set(sys.modules)
    modules = list(pkgutil.walk_packages(matrix.__path__, prefix="matrix."))
    assert modules
    for module in modules:
        importlib.import_module(module.name)
    assert QApplication.instance() is app
    assert not (set(sys.modules) - before) & {
        "cv2",
        "sounddevice",
        "openwakeword",
        "faster_whisper",
        "piper",
        "ollama",
    }
