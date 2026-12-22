"""Bounded local work, independent of the turn and diagnostics lifecycles."""

from pathlib import Path
from threading import Condition, Thread

from PyQt6.QtCore import QObject, pyqtSignal

from matrix.core.appearance import Appearance
from matrix.platform.metrics import Metrics, sample
from matrix.tools.desktop import shortcut_apps


class DesktopWorker(QObject):
    loaded = pyqtSignal(Appearance, dict, bool)
    sampled = pyqtSignal(Metrics)
    save_failed = pyqtSignal()

    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.condition = Condition()
        self.pending = None
        self.requested = False
        self.closing = False
        self.thread = Thread(target=self._run, name="matrix-desktop")

    def save(self, options: Appearance):
        with self.condition:
            self.pending = options
            self.condition.notify()

    def request_sample(self):
        with self.condition:
            self.requested = True
            self.condition.notify()

    def stop(self):
        with self.condition:
            self.closing = True
            self.condition.notify()

    def _run(self):
        try:
            options = Appearance.load(self.path)
            writable = True
        except (OSError, ValueError):
            options = Appearance()
            writable = False
        self.loaded.emit(options, shortcut_apps(), writable)
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.pending or self.requested or self.closing)
                pending, self.pending = self.pending, None
                requested, self.requested = self.requested, False
                closing = self.closing
            if pending and writable:
                try:
                    pending.save(self.path)
                except (OSError, ValueError):
                    self.save_failed.emit()
            if closing:
                return
            if requested:
                try:
                    metrics = sample()
                except Exception:
                    metrics = Metrics()
                self.sampled.emit(metrics)
