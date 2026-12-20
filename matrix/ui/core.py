"""Cached dial artwork. Only the sweep and audio response change between frames."""

from math import cos, pi, sin
from time import monotonic

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QWidget

from matrix.core.session import State
from matrix.ui.art import BLUE, CYAN, GOLD, GREEN, font, glow

# Accent, revolutions per minute, pulse depth.
MOTION = {
    State.IDLE: (CYAN, 1.8, 0.04),
    State.LISTENING: (GREEN, 5, 0.30),
    State.THINKING: (BLUE, -12, 0.10),
    State.SPEAKING: ("#70caff", 8, 0.40),
    State.EXECUTING: (GOLD, 11, 0.14),
    State.BLOCKED: ("#ffac60", -2, 0.08),
    State.ERROR: ("#ff6a89", -4, 0.16),
}


def arc(p, r, start, span, width, color):
    p.setPen(QPen(QColor(color), width))
    p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), int(start * 16), int(span * 16))


def dial(p, accent, small):
    glow(p, 0, 0, 249, "#0071d6", 210)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#021326"))
    p.drawEllipse(QPointF(), 194, 194)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for radius, color, width in [
        (219, "#0d7692", 1),
        (205, "#145c8d", 3),
        (197, accent, 2),
        (184, "#004984", 12),
        (174, BLUE, 2),
        (155, "#042f52", 18),
        (141, accent, 1),
        (131, "#1268a3", 2),
        (111, "#14568b", 1),
    ]:
        arc(p, radius, 0, 360, width, color)
    for r in [191, 135]:
        for width, alpha in [(23, 22), (13, 45), (7, 80), (2, 250)]:
            c = QColor(accent)
            c.setAlpha(alpha)
            arc(p, r, 10, 87, width, c)
            arc(p, r, 190, 87, width, c)
    for i in range(120 if small else 240):
        angle = i * (3 if small else 1.5)
        arc(
            p,
            156,
            angle,
            1.65 if small else 0.8,
            13 if i % 5 == 0 else 7,
            accent if i % 5 == 0 else "#267eae",
        )
    for i in range(120):
        p.save()
        p.rotate(3 * i)
        p.setPen(QPen(QColor(accent if i % 5 == 0 else "#1a7ba4"), 2 if i % 5 == 0 else 1))
        p.drawLine(0, -207, 0, -227 if i % 5 == 0 else -215)
        p.restore()
    for i in range(48):
        arc(p, 184, i * 7.5, 6, 8, [BLUE, accent, "#0c5483", accent][i % 4])
    for i in range(12):
        arc(p, 119, i * 30, 22, 3, "#0a6c9a")
        arc(p, 101, i * 30, 26, 1, "#125276")
    for i in range(25):
        arc(p, 167, 122 + i * 3, 2.5, 5, GOLD)
    for x, y in ((0, -196), (0, 196), (-196, 0), (196, 0)):
        glow(p, x, y, 38, accent, 240)
        glow(p, x, y, 12, "#ffffff", 255)
    glow(p, 0, 0, 111, "#0797ec", 180)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(accent))
    mark = [
        (-39, 16),
        (-39, -34),
        (-27, -34),
        (0, -4),
        (27, -34),
        (39, -34),
        (39, 16),
        (26, 16),
        (26, -14),
        (0, 15),
        (-26, -14),
        (-26, 16),
    ]
    p.drawPolygon(QPolygonF([QPointF(x, y - 7) for x, y in mark]))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QColor("#a6fbff"))
    p.setFont(font(22, True, 3))
    p.drawText(QRectF(-110, 16, 220, 34), Qt.AlignmentFlag.AlignCenter, "MATRIX")


class Core(QWidget):
    def __init__(self, parent=None, *, small=False):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.small = small
        self.state = State.IDLE
        self.level = 0.0
        self.reduced = False
        self.cache = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)

    def display(self, state, reduced, level=0.0):
        if state != self.state:
            self.cache = None
        self.state, self.reduced, self.level = state, reduced, max(0, min(1, level))
        self._schedule()
        self.update()

    def _schedule(self):
        if not self.isVisible() or self.reduced:
            self.timer.stop()
        else:
            self.timer.start(160 if self.state == State.IDLE else 40)

    def showEvent(self, event):
        self._schedule()

    def hideEvent(self, event):
        self.timer.stop()

    def paintEvent(self, event):
        accent, speed, depth = MOTION.get(self.state, MOTION[State.IDLE])
        size = min(self.width(), self.height())
        pixels = round(size * self.devicePixelRatioF())
        if self.cache is None or self.cache.width() != pixels:
            self.cache = QPixmap(pixels, pixels)
            self.cache.fill(Qt.GlobalColor.transparent)
            painter = QPainter(self.cache)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(pixels / 2, pixels / 2)
            painter.scale(pixels / 500, pixels / 500)
            dial(painter, accent, self.small)
            painter.end()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(size / 500, size / 500)
        p.drawPixmap(QRectF(-250, -250, 500, 500), self.cache, QRectF(self.cache.rect()))
        t = 0 if self.reduced else monotonic()
        angle = t * speed * 6 % 360
        pulse = 0 if self.reduced else depth * (sin(t * 3) + 1) + self.level
        for offset in (0, 180):
            arc(p, 222, angle + offset, 48, 3, accent)
            arc(p, 222, angle + offset + 50, 7, 4, "#daffff")
            arc(p, 129, -angle * 2 + offset, 60, 4, BLUE)
            x = cos((angle + offset) * pi / 180) * 222
            y = -sin((angle + offset) * pi / 180) * 222
            glow(p, x, y, 27, accent, 245)
        arc(p, 97 + 9 * pulse, 0, 360, 1 + 3 * pulse, accent)
