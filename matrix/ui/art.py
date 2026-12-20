"""Original line icons and luminous geometry shared by both surfaces."""

from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient
from PyQt6.QtSvg import QSvgRenderer

CYAN = "#40f5ff"
ICE = "#e3f8ff"
MUTED = "#94bcd2"
BLUE = "#309cff"
GOLD = "#ffc960"
GREEN = "#58f3b4"

PATHS = {
    "home": "M2 11L12 3L22 11M5 10V21H10V15H14V21H19V10",
    "apps": "M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z",
    "files": "M2 6Q2 4 4 4H10L13 7H20Q22 7 22 9V19H2ZM2 10H22",
    "media": "M4 3H20Q22 3 22 5V19Q22 21 20 21H4Q2 21 2 19V5Q2 3 4 3M10 8L16 12L10 16Z",
    "automation": "M3 3H10V9H3ZM14 15H21V21H14ZM6 9V18H14M10 6H18V12M15 9L18 12L21 9",
    "settings": "M9 4L10 2H14L15 4L18 5L20 5L22 9L20 11V13L22 15L20 19L18 19L15 20L14 22H10L9 20"
    "L6 19L4 19L2 15L4 13V11L2 9L4 5L6 5ZM16 12A4 4 0 1 1 8 12A4 4 0 1 1 16 12",
    "cpu": "M5 5H19V19H5ZM9 9H15V15H9ZM8 2V5M12 2V5M16 2V5M8 19V22M12 19V22M16 19V22"
    "M2 8H5M2 12H5M2 16H5M19 8H22M19 12H22M19 16H22",
    "ram": "M2 6H22V17H2ZM6 10V13M10 10V13M14 10V13M18 10V13M6 17V20M12 17V20M18 17V20",
    "battery": "M2 6H20V18H2ZM22 10V14M6 10V14M10 10V14M14 10V14",
    "network": "M2 8Q12 0 22 8M5 12Q12 6 19 12M8 16Q12 12 16 16M12 19V20",
    "volume": "M3 9H7L13 4V20L7 15H3ZM16 9Q19 12 16 15M19 6Q25 12 19 18",
    "user": "M16 8A4 4 0 1 1 8 8A4 4 0 1 1 16 8M4 21Q4 15 12 15T20 21",
    "browser": "M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M2 12H22M12 2Q3 12 12 22Q21 12 12 2",
    "code": "M7 6L2 12L7 18M17 6L22 12L17 18M14 3L10 21",
    "terminal": "M2 4H22V20H2ZM6 9L9 12L6 15M12 15H17",
    "music": "M9 17V5L20 3V15M9 9L20 7M9 17A3 3 0 1 1 3 17A3 3 0 1 1 9 17"
    "M20 15A3 3 0 1 1 14 15A3 3 0 1 1 20 15",
    "video": "M2 5H16V19H2ZM16 10L22 6V18L16 14",
    "history": "M3 12A9 9 0 1 0 6 5L3 8M3 3V8H8M12 7V12L16 15",
    "weather": "M7 18H18A4 4 0 1 0 17 10A6 6 0 0 0 5 11A3.6 3.6 0 0 0 7 18Z",
    "location": "M12 22Q3 13 5 8A7 7 0 0 1 19 8Q21 13 12 22M15 9A3 3 0 1 1 9 9A3 3 0 1 1 15 9",
    "task": "M4 4H20V21H4ZM8 12L11 15L17 9",
    "mic": "M9 5A3 3 0 0 1 15 5V11A3 3 0 0 1 9 11ZM5 11A7 7 0 0 0 19 11M12 18V22M8 22H16",
    "lock": "M5 10H19V21H5ZM8 10V6A4 4 0 0 1 16 6V10M12 14V17",
    "orb": "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M16 12A4 4 0 1 1 8 12A4 4 0 1 1 16 12",
    "expand": "M3 9V3H9M15 3H21V9M21 15V21H15M9 21H3V15",
    "power": "M12 2V12M7 5A9 9 0 1 0 17 5",
    "stop": "M5 5H19V19H5Z",
    "close": "M5 5L19 19M19 5L5 19",
    "bolt": "M14 2L4 14H11L10 22L20 9H13Z",
    "pulse": "M2 12H6L9 5L13 19L16 9L18 12H22",
}


@lru_cache(maxsize=160)
def icon(name: str, color: str = CYAN) -> QIcon:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round" d="{PATHS[name]}"/></svg>'
    )
    target = QPixmap(96, 96)
    target.fill(Qt.GlobalColor.transparent)
    p = QPainter(target)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    return QIcon(target)


def font(size, bold=False, spacing=0):
    f = QFont("Ubuntu")
    f.setPixelSize(size)
    f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Medium)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def glow(p, x, y, r, color, intensity=150):
    gradient = QRadialGradient(x, y, r)
    c = QColor(color)
    for t, alpha in [(0, intensity), (0.35, intensity // 3), (1, 0)]:
        c.setAlpha(alpha)
        gradient.setColorAt(t, c)
    p.fillRect(QRectF(x - r, y - r, 2 * r, 2 * r), gradient)


def frame(p, x, y, w, h, cut=14, fill="#071827", stroke="#188da8"):
    points = [
        (cut, 0),
        (w - cut, 0),
        (w, cut),
        (w, h - cut),
        (w - cut, h),
        (cut, h),
        (0, h - cut),
        (0, cut),
    ]
    p.setPen(QPen(QColor(stroke), 1.3))
    p.setBrush(QColor(fill))
    p.drawPolygon(QPolygonF([QPointF(x + a, y + b) for a, b in points]))
    p.setBrush(Qt.BrushStyle.NoBrush)
