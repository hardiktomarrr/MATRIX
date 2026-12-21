"""Native plasma and orbit painting, in centered 500-unit coordinates."""

from functools import cache
from math import cos, radians, sin, tau
from time import monotonic

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QConicalGradient,
    QGuiApplication,
    QOpenGLContext,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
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
    if abs(span) == 360:
        p.drawEllipse(QPointF(), r, r)
    else:
        p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), round(start * 16), round(span * 16))


def atmosphere(p, small):
    """Soft light and calibration ticks behind the moving contours."""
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


def orbit(p, small, index, radius):
    """A circular track, sweep and leading light, posed by the motion model."""
    weight = 1.48 if small else 1.0
    arc(p, radius, 0, 360, weight, color(BRIGHT, 0.36))
    span = (58, 84, 108)[index]
    ink = (BRIGHT, GLOW, SOFT)[index]
    for start, length in ((0, span), (178, span * 0.64)):
        arc(p, radius, start, length, weight * 6.5, color(TEAL, 0.25))
        arc(p, radius, start, length, weight * (1.65 + index * 0.42), ink)
    tip = span if index != 1 else 0
    x, y = radius * cos(radians(tip)), -radius * sin(radians(tip))
    glow(p, x, y, 20, GLOW, 206)
    p.setPen(QPen(QColor(TEXT), 4.5 * weight, cap=Qt.PenCapStyle.RoundCap))
    p.drawPoint(QPointF(x, y))
    arc(p, radius, span + 6, 3 + index, 2.4 * weight, AMBER if index == 1 else ink)
    if index == 1:
        arc(p, radius - 11, 113, 17, 2.2 * weight, AMBER)
    if index == 2:
        arc(p, radius - 9, 0, 360, weight, color(SECONDARY, 0.75))


def draw_layer(p, image, radius):
    p.drawPixmap(QRectF(-radius, -radius, radius * 2, radius * 2), image, QRectF(image.rect()))


def orbits(p, motion, tracks):
    radii = motion.radii
    for track, radius, angle in zip(tracks, radii, motion.angles, strict=True):
        p.save()
        p.setOpacity(0.72 + 0.28 * motion.light)
        p.rotate(-angle)
        # Each source track has a 12% transparent margin for the leading light.
        draw_layer(p, track, radius * 1.12)
        p.restore()
    for strength, tint in ((motion.blocked, AMBER), (motion.error, ERROR)):
        if strength > 0.002:
            arc(p, radii[-1], 0, 360, 3, color(tint, strength))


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


def corona(p, small, side):
    """Prepaint a family of plasma strands once, then deform it as a single layer."""
    ribbon = QConicalGradient(0, 0, side * 28)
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
    for index in range(-3, 4):
        path = filament(side * 2.5, index * 0.54 + side * 0.75, 0.95)
        if abs(index) == 1:
            p.setPen(QPen(color(GLOW, 0.18), 9.0))
            p.drawPath(path)
        p.setOpacity(0.96 - abs(index) * 0.17)
        p.setPen(QPen(ribbon, 2.0 if small else 1.55))
        p.drawPath(path)
        p.setOpacity(1.0)


def texture(pixels, radius, paint, *args):
    surface = QPixmap(pixels, pixels)
    surface.fill(Qt.GlobalColor.transparent)
    painter = QPainter(surface)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(pixels / 2, pixels / 2)
    painter.scale(pixels / (2 * radius), pixels / (2 * radius))
    paint(painter, *args)
    painter.end()
    return surface


def plasma(p, motion, small, layers):
    p.save()
    p.scale(motion.scale, motion.scale)
    light = motion.light
    flow = motion.flow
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
    # Opposing folds change their aspect and orientation continuously around the
    # same center. Only the corona deforms. The orbit paths remain circles.
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    for side, layer in zip((-1, 1), layers, strict=True):
        p.save()
        tilt = flow * (29 if side == 1 else -21) + 7 * sin(motion.phase + side)
        fold = (0.048 + 0.045 * light) * sin(1.8 * flow + side)
        p.rotate(tilt)
        p.scale(1.0 + fold, 1.0 - fold)
        p.shear(0.062 * sin(flow * 1.41 - side), 0.0)
        p.setOpacity(0.65 + 0.31 * light + 0.04 * sin(flow + side))
        draw_layer(p, layer, 125)
        p.restore()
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


@cache
def supports_gl():
    # Offscreen tests and desktops without a working GL context use the same
    # QPainter artwork on QWidget's raster paint engine.
    return QGuiApplication.platformName() in ("xcb", "wayland") and QOpenGLContext().create()


class _Surface(QOpenGLWidget):
    def __init__(self, core):
        super().__init__(core)
        fmt = self.format()
        fmt.setAlphaBufferSize(8)
        fmt.setSamples(4)
        self.setFormat(fmt)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintGL(self):
        self.parentWidget().draw(self)


class Core(QWidget):
    def __init__(self, parent=None, *, small=False, motion=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.small = small
        self.motion = motion or Motion()
        self.cache = None
        self.surface = _Surface(self) if supports_gl() else None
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
            self._refresh()

    def _refresh(self):
        if self.surface is not None and self.surface.isValid():
            self.surface.update()
        else:
            self.update()

    def _schedule(self):
        if not self.isVisible() or self.window().isMinimized() or self.motion.reduced:
            self.timer.stop()
            return
        idle, active = (50, 32) if self.surface is not None else (66, 40)
        interval = idle if self.state == State.IDLE else active
        if not self.timer.isActive():
            self.last = monotonic()
            self.timer.start(interval)
        elif self.timer.interval() != interval:
            self.timer.setInterval(interval)

    def _step(self):
        now = monotonic()
        self.motion.advance(now - self.last)
        self.last = now
        self._refresh()

    def showEvent(self, event):
        self._schedule()

    def hideEvent(self, event):
        self.timer.stop()

    def resizeEvent(self, event):
        if self.surface is not None:
            self.surface.setGeometry(self.rect())

    def paintEvent(self, event):
        if self.surface is None or not self.surface.isValid():
            self.draw(self)

    def draw(self, target):
        # Fixed texture sizes keep resize and zoom independent of artwork creation.
        if self.cache is None:
            pixels = 512 if self.small else 1024
            self.cache = texture(pixels, 250, atmosphere, self.small)
            self.layers = [texture(pixels // 2, 125, corona, self.small, side) for side in (-1, 1)]
            self.tracks = [
                texture(round(pixels * r / 220), r * 1.12, orbit, self.small, i, r)
                for i, r in enumerate((220, 185, 149))
            ]
        size = min(target.width(), target.height())
        p = QPainter(target)
        if not self.small or not self.window().testAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground
        ):
            p.fillRect(target.rect(), QColor(ABYSS))
        elif target is self.surface:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.fillRect(target.rect(), Qt.GlobalColor.transparent)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(target.width() / 2, target.height() / 2)
        p.scale(size / 500, size / 500)
        draw_layer(p, self.cache, 250)
        orbits(p, self.motion, self.tracks)
        plasma(p, self.motion, self.small, self.layers)
        p.end()
