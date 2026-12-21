"""Native plasma and orbit painting, in centered 500-unit coordinates."""

from math import cos, radians, sin, tau
from time import monotonic

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QConicalGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PyQt6.QtWidgets import QWidget

from matrix.core.session import State
from matrix.ui.art import glow
from matrix.ui.motion import MOTION as MOTION
from matrix.ui.motion import Motion
from matrix.ui.theme import (
    ABYSS,
    AMBER,
    BRIGHT,
    CONTAINER,
    ERROR,
    GLOW,
    LOWEST,
    SECONDARY,
    SOFT,
    TEAL,
    TEXT,
    color,
)


def arc(p, r, start, span, width, ink):
    pen = QPen(QColor(ink), width, cap=Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), round(start * 16), round(span * 16))


def atmosphere(p, small):
    """Static, soft light behind the moving contours. Cache at the display resolution."""
    p.setPen(Qt.PenStyle.NoPen)
    gradient = QRadialGradient(0, 0, 249)
    for stop, ink, alpha in (
        (0.0, ABYSS, 1.0),
        (0.33, CONTAINER, 1.0),
        (0.51, TEAL, 0.45),
        (0.65, CONTAINER, 0.46),
        (0.82, LOWEST, 0.97 if small else 0.23),
        (0.92, ABYSS, 0.75 if small else 0.06),
        (1.0, ABYSS, 0.0),
    ):
        gradient.setColorAt(stop, color(ink, alpha))
    p.setBrush(gradient)
    p.drawEllipse(QPointF(), 249, 249)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(color(BRIGHT, 0.45), 1.65 if small else 1))
    for i in range(72):
        if not small or i % 2 == 0:
            p.drawLine(0, -200, 0, -207 if i % 6 == 0 else -203)
        p.rotate(5)


def orbits(p, motion, small):
    light = motion.light
    weight = 1.48 if small else 1.0
    p.setBrush(Qt.BrushStyle.NoBrush)
    for i, (radius, angle) in enumerate(zip(motion.radii, motion.angles, strict=True)):
        arc(p, radius, 0, 360, weight, color(BRIGHT, 0.24 + 0.22 * light))
        span = (58, 84, 108)[i]
        ink = (BRIGHT, GLOW, SOFT)[i]
        for offset, length in ((0, span), (178, span * 0.64)):
            start = angle + offset
            arc(p, radius, start, length, weight * (5 + 3 * light), color(TEAL, 0.2))
            arc(
                p,
                radius,
                start,
                length,
                weight * (1.65 + i * 0.42),
                color(ink, 0.78 + 0.22 * light),
            )
        tip = angle + span if i != 1 else angle
        x, y = radius * cos(radians(tip)), -radius * sin(radians(tip))
        glow(p, x, y, 17 + 10 * light, GLOW, round(135 + 100 * light))
        p.setPen(QPen(QColor(TEXT), 4.5 * weight, cap=Qt.PenCapStyle.RoundCap))
        p.drawPoint(QPointF(x, y))
        arc(p, radius, angle + span + 6, 3 + i, 2.4 * weight, AMBER if i == 1 else ink)
        if i == 1:
            arc(p, radius - 11, angle + 113, 17, 2.2 * weight, AMBER)
        if i == 2:
            arc(p, radius - 9, -angle * 0.7, 360, weight, color(SECONDARY, 0.64))
            for strength, tint in ((motion.blocked, AMBER), (motion.error, ERROR)):
                if strength > 0.002:
                    arc(p, radius, 0, 360, 3 * weight, color(tint, strength))


# Closed radial harmonics avoid seams. There is no first harmonic (translation).
DIRECTIONS = tuple((t, cos(t), sin(t)) for t in (tau * i / 48 for i in range(48)))


def filament(flow, layer, warp):
    points = []
    for t, x, y in DIRECTIONS:
        offset = (
            sin(3 * t - flow + layer) * 8.5
            + sin(4 * t + flow * 1.21 - layer * 0.7) * 5.6
            + sin(7 * t - flow * 0.67 + layer * 1.8) * 2.7
        )
        r = 93 + layer * 3.6 + offset * warp
        points.append(QPointF(x * r, y * r))
    path = QPainterPath((points[-1] + points[0]) * 0.5)
    for i, control in enumerate(points):
        path.quadTo(control, (control + points[(i + 1) % len(points)]) * 0.5)
    path.closeSubpath()
    return path


def plasma(p, motion, small):
    p.save()
    p.scale(motion.scale, motion.scale)
    light = motion.light
    flow = motion.flow
    warp = 0.8 + light * 0.35
    # A dark well behind the mark, a luminous limb and a translucent outer corona.
    body = QRadialGradient(0, 0, 138)
    for stop, ink, alpha in (
        (0.0, LOWEST, 1.0),
        (0.30, ABYSS, 1.0),
        (0.48, CONTAINER, 1.0),
        (0.62, SECONDARY, 0.82),
        (0.69, GLOW, 0.55 + 0.39 * light),
        (0.79, TEAL, 0.5),
        (1.0, TEAL, 0.0),
    ):
        body.setColorAt(stop, color(ink, alpha))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(body)
    p.drawEllipse(QPointF(), 138, 138)
    p.setBrush(Qt.BrushStyle.NoBrush)
    # Each family sweeps through different folds. Finer strokes share the same flow.
    for side in (-1, 1):
        ribbon = QConicalGradient(0, 0, side * flow * 22)
        for stop, ink, alpha in (
            (0.0, SOFT, 0.98),
            (0.21, BRIGHT, 0.15),
            (0.34, TEAL, 0.24),
            (0.54, TEXT, 1.0),
            (0.71, GLOW, 0.2),
            (0.86, BRIGHT, 0.5),
            (1.0, SOFT, 0.98),
        ):
            ribbon.setColorAt(stop, color(ink, alpha))
        for index in range(-3, 4, 2 if small else 1):
            layer = index * 0.54 + side * 0.75
            path = filament(side * flow + side * 1.5, layer, warp)
            if abs(index) == 1:
                p.setPen(QPen(color(GLOW, 0.12 + light * 0.085), 9.0))
                p.drawPath(path)
            p.setOpacity((0.86 - abs(index) * 0.16) * (0.78 + 0.22 * light))
            p.setPen(QPen(ribbon, (2.5 if small else 1.45) + light * 0.4))
            p.drawPath(path)
            p.setOpacity(1.0)
    p.restore()
    # The mark stays anchored while the plasma expands around it.
    p.setPen(
        QPen(
            QColor(SOFT),
            6.5 if small else 5.5,
            cap=Qt.PenCapStyle.RoundCap,
            join=Qt.PenJoinStyle.RoundJoin,
        )
    )
    p.drawPolyline(
        QPolygonF([QPointF(x, y) for x, y in ((-26, 21), (-26, -21), (0, 7), (26, -21), (26, 21))])
    )


class Core(QWidget):
    def __init__(self, parent=None, *, small=False, motion=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.small = small
        self.motion = motion or Motion()
        self.cache = None
        self.active = True
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._step)

    @property
    def state(self):
        return self.motion.state

    def display(self, state, reduced, level=0.0):
        self.motion.target(state, reduced, level)
        self._schedule()
        if reduced:
            self.update()

    def set_active(self, active):
        # A proxy widget remains visible in its scene when the outer view is hidden.
        self.active = active
        self._schedule()

    def _schedule(self):
        if not self.active or not self.isVisible() or self.motion.reduced:
            self.timer.stop()
            return
        interval = 50 if self.state == State.IDLE else 32
        if not self.timer.isActive():
            self.last = monotonic()
            self.timer.start(interval)
        elif self.timer.interval() != interval:
            self.timer.setInterval(interval)

    def _step(self):
        now = monotonic()
        self.motion.advance(now - self.last)
        self.last = now
        self.update()

    def showEvent(self, event):
        self._schedule()

    def hideEvent(self, event):
        self.timer.stop()

    def paintEvent(self, event):
        size = min(self.width(), self.height())
        pixels = round(size * self.devicePixelRatioF())
        if self.cache is None or self.cache.width() != pixels:
            self.cache = QPixmap(pixels, pixels)
            self.cache.fill(Qt.GlobalColor.transparent)
            painter = QPainter(self.cache)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(pixels / 2, pixels / 2)
            painter.scale(pixels / 500, pixels / 500)
            atmosphere(painter, self.small)
            painter.end()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(size / 500, size / 500)
        p.drawPixmap(QRectF(-250, -250, 500, 500), self.cache, QRectF(self.cache.rect()))
        orbits(p, self.motion, self.small)
        plasma(p, self.motion, self.small)
