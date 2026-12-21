"""Quiet, cached surfaces behind the existing dashboard regions."""

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap

from matrix.ui.theme import ABYSS, BRIGHT, LINE, LOW, LOWEST

WIDTH, HEIGHT = 1500, 860
PANELS = [
    (32, 112, 366, 263),
    (32, 375, 366, 222),
    (32, 597, 366, 164),
    (1102, 112, 366, 226),
    (1102, 338, 366, 249),
    (1102, 587, 366, 174),
]


def backdrop(contrast):
    target = QPixmap(WIDTH * 2, HEIGHT * 2)
    target.setDevicePixelRatio(2)
    target.fill(QColor(ABYSS))
    p = QPainter(target)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(BRIGHT), 1) if contrast else Qt.PenStyle.NoPen)
    p.setBrush(QColor(LOW))
    p.drawRoundedRect(QRectF(32, 15, 1436, 72), 16, 16)
    p.setBrush(QColor(LOWEST))
    for x in (32, 1102):
        p.drawRoundedRect(QRectF(x, 112, 366, 649), 18, 18)
    p.setBrush(QColor(LOW))
    p.drawRoundedRect(QRectF(490, 783, 520, 60), 24, 24)
    p.setPen(QPen(QColor(BRIGHT if contrast else LINE), 1))
    for x, y, w, _ in PANELS:
        if y != 112:
            p.drawLine(x + 24, y, x + w - 24, y)
    p.end()
    return target
