from PyQt6.QtCore import QObject, pyqtSignal


class Actions(QObject):
    switch = pyqtSignal()
    settings = pyqtSignal(str)
    stop = pyqtSignal()
    talk_pressed = pyqtSignal()
    talk_released = pyqtSignal()
    mute = pyqtSignal()
    quit = pyqtSignal()
    health = pyqtSignal()
    command = pyqtSignal(str)
    confirmation = pyqtSignal(object, bool)
