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
    confirmation = pyqtSignal(object, bool)
    edit_confirmation = pyqtSignal(object)
