from PyQt6.QtCore import QObject, pyqtSignal


class Actions(QObject):
    switch = pyqtSignal()
    settings = pyqtSignal(str)
    stop = pyqtSignal()
    quit = pyqtSignal()
    health = pyqtSignal()
