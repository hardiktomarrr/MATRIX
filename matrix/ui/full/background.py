"""Static vector backdrop for the 1500 × 860 dashboard canvas."""

from random import Random

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF

from matrix.ui.art import CYAN, frame, glow

WIDTH, HEIGHT = 1500, 860
PANELS = [
    (24, 112, 390, 296),
    (24, 426, 390, 210),
    (24, 654, 390, 126),
    (1086, 112, 390, 283),
    (1086, 413, 390, 202),
    (1086, 633, 390, 147),
]


def backdrop(contrast):
    target = QPixmap(WIDTH * 2, HEIGHT * 2)
    target.setDevicePixelRatio(2)
    target.fill(QColor("#00060e" if contrast else "#020d1b"))
    p = QPainter(target)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if not contrast:
        glow(p, 750, 342, 575, "#0057a3", 115)
        glow(p, 750, 725, 330, "#015399", 70)
        rng = Random(42)
        p.setPen(QColor("#153760"))
        for x in range(420, 1086, 22):
            for y in range(95, 782, 22):
                p.drawPoint(x, y)
        for direction in [1, -1]:
            p.save()
            p.translate(750, 0)
            p.scale(direction, 1)
            for i in range(34):
                y = rng.randint(90, 775)
                start = rng.randint(40, 208)
                step = rng.randint(14, 94)
                end = start + step + 35
                height = step if i % 2 else -step
                p.setPen(QPen(QColor(rng.choice(["#0c4166", "#0b2d49", "#08304e", "#0b5375"])), 1))
                p.drawPolyline(
                    QPolygonF(
                        [
                            QPointF(start, y),
                            QPointF(start + 35, y),
                            QPointF(end, y + height),
                            QPointF(350, y + height),
                        ]
                    )
                )
                if i % 3 == 0:
                    glow(p, end, y + height, 8, CYAN, 210)
            p.restore()
        for y in [318, 319, 350, 601, 748]:
            p.setPen(QPen(QColor("#166092"), 1))
            p.drawLine(390, y, 1110, y)
        for x in [468, 1032]:
            glow(p, x, 319, 26, CYAN, 225)
    p.fillRect(0, 0, 1500, 86, QColor("#031120"))
    p.fillRect(0, 801, 1500, 59, QColor("#041425"))
    p.setPen(QPen(QColor("#1e7086"), 1))
    p.drawLine(0, 86, 1500, 86)
    p.drawLine(0, 801, 1500, 801)
    frame(p, 301, -40, 700, 119, 29, "#061627", "#176a8d")
    frame(p, 435, 791, 630, 102, 28, "#031627", "#197f9c")
    for x, y, w, h in PANELS:
        frame(
            p,
            x,
            y,
            w,
            h,
            15,
            "#020c16" if contrast else "#f9061728",
            "#67faff" if contrast else "#16859e",
        )
        p.setPen(QPen(QColor("#16506a"), 1))
        p.drawLine(x + 17, y + 46, x + w - 17, y + 46)
        for a, b, dx, dy in [(x, y, 1, 1), (x + w, y + h, -1, -1)]:
            p.setPen(QPen(QColor(CYAN), 2))
            p.drawPolyline(
                QPolygonF(
                    [
                        QPointF(a, b + dy * 42),
                        QPointF(a, b + dy * 15),
                        QPointF(a + dx * 15, b),
                        QPointF(a + dx * 90, b),
                    ]
                )
            )
            if not contrast:
                glow(p, a + dx * 15, b, 19, CYAN, 200)
    frame(p, 504, 577, 492, 91, 20, "#041a2e", CYAN)
    for x, y, w in [(504, 577, 492), (435, 791, 630), (301, 79, 700)]:
        gradient = QLinearGradient(x, y, x + w, y)
        for fraction, color in [(0, "#001b688d"), (0.5, CYAN), (1, "#001b688d")]:
            gradient.setColorAt(fraction, QColor(color))
        p.fillRect(x, y, w, 2, gradient)
        glow(p, x + w / 2, y, 21, CYAN, 200)
    p.end()
    return target
