"""Deep Teal palette and desktop controls. Font resources are loaded locally."""

from pathlib import Path

from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette

ABYSS = "#070D12"
LOWEST = "#0B131A"
LOW = "#0E1922"
SURFACE = "#12222E"
HIGH = "#162B3A"
HIGHEST = "#1F3B4D"
TEAL = "#2A6F82"
CONTAINER = "#003642"
BRIGHT = "#74B4C9"
GLOW = "#90D0E5"
SOFT = "#B2EBFF"
TEXT = "#DBF5FF"
SECONDARY = "#3D8093"
AMBER = "#FBB980"
MUTED = "#A4ADB0"
LINE = "#1F4A59"
EDGE = "#599AAE"
ERROR = "#FF897D"

DISPLAY = "Space Grotesk"
BODY = "Ubuntu"
MONO = "Space Mono"


def install_theme(app):
    for path in Path(__file__).with_name("fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(path))
    app.setFont(QFont(BODY, 10))
    # Cover native Qt controls, including menus, text selection and tooltips.
    palette = QPalette()
    roles = QPalette.ColorRole
    for role, value in (
        (roles.Window, ABYSS),
        (roles.WindowText, TEXT),
        (roles.Base, LOWEST),
        (roles.AlternateBase, LOW),
        (roles.Text, TEXT),
        (roles.PlaceholderText, MUTED),
        (roles.Button, SURFACE),
        (roles.ButtonText, TEXT),
        (roles.Accent, BRIGHT),
        (roles.Highlight, CONTAINER),
        (roles.HighlightedText, TEXT),
        (roles.Link, GLOW),
        (roles.ToolTipBase, HIGH),
        (roles.ToolTipText, TEXT),
    ):
        palette.setColor(role, QColor(value))
    app.setPalette(palette)


def color(value, alpha):
    result = QColor(value)
    result.setAlphaF(max(0.0, min(1.0, alpha)))
    return result


def panel_style(contrast=False):
    icons = Path(__file__).with_name("icons").as_posix()
    border = GLOW if contrast else LINE
    muted = TEXT if contrast else MUTED
    return f"""
    QWidget {{color:{TEXT}; font-family:{BODY}; font-size:14px;}}
    QDialog, QMenu {{background:{LOWEST}; border:1px solid {border};}}
    QLabel, QCheckBox {{background:transparent;}}
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background:{ABYSS}; border:1px solid {border}; border-radius:7px; padding:7px 9px;
        selection-background-color:{CONTAINER}; selection-color:{TEXT};}}
    QPushButton {{background:{SURFACE}; border:1px solid {border}; border-radius:8px;
                 padding:7px 12px;}}
    QPushButton:hover, QMenu::item:selected {{background:{HIGH}; color:{SOFT};}}
    QPushButton#primary, QPushButton#refresh {{
        background:{GLOW}; color:{ABYSS}; border-color:{GLOW}; font-weight:bold;}}
    QPushButton#primary:hover, QPushButton#refresh:hover {{background:{SOFT};}}
    QPushButton:disabled, QPushButton#primary:disabled, QPushButton#refresh:disabled,
    QComboBox:disabled, QCheckBox:disabled, QLineEdit:disabled {{
        color:{muted}; border-color:{border}; background:{LOW};}}
    QPushButton:focus, QPushButton#primary:focus, QPushButton#refresh:focus,
    QComboBox:focus, QLineEdit:focus, QSpinBox:focus,
    QDoubleSpinBox:focus {{border:1px solid {SOFT};}}
    QCheckBox {{spacing:7px;}}
    QCheckBox::indicator {{width:15px; height:15px; background:{ABYSS};
        border:1px solid {EDGE}; border-radius:4px;}}
    QCheckBox::indicator:checked {{background:{GLOW}; border-color:{GLOW};
        image:url("{icons}/check.svg");}}
    QCheckBox::indicator:disabled {{border-color:{LINE}; background:{LOW};}}
    QCheckBox::indicator:checked:disabled {{background:{BRIGHT};}}
    QCheckBox::indicator:focus, QCheckBox::indicator:hover {{border-color:{TEXT};}}
    QComboBox::drop-down {{width:28px; border:0;}}
    QComboBox::down-arrow, QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image:url("{icons}/down.svg"); width:12px; height:7px;}}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image:url("{icons}/up.svg"); width:12px; height:7px;}}
    QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button,
    QDoubleSpinBox::down-button {{width:26px; border:0;}}
    QMenu::item {{padding:8px 22px;}}
    QMenu::separator {{height:1px; background:{border}; margin:5px 10px;}}
    QMenu::item:disabled {{color:{muted};}}
    QComboBox QAbstractItemView {{background:{LOW}; selection-background-color:{CONTAINER};}}
    QLabel#summary, QLabel#notice {{background:{SURFACE}; color:{SOFT};
                                   padding:9px; border-radius:8px;}}
    QLabel#title, QLabel#brand {{font-family:'{DISPLAY}'; font-size:21px;
                               color:{GLOW}; font-weight:bold;}}
    QFrame#card, QFrame#panel {{background:{LOW}; border:1px solid {border}; border-radius:14px;}}
    QTabWidget::pane {{background:{LOW}; border:1px solid {border}; padding:10px;}}
    QTabBar::tab {{background:{LOWEST}; color:{muted}; padding:10px 12px;}}
    QTabBar::tab:selected {{background:{CONTAINER}; color:{SOFT};}}
    QScrollBar:vertical {{background:{LOWEST}; width:8px;}}
    QScrollBar::handle:vertical {{background:{EDGE}; border-radius:4px; min-height:20px;}}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{height:0px;}}
    """


STYLES = (
    panel_style()
    + f"""
QWidget#fallback, QScrollArea, QScrollArea QWidget {{background:{LOW};}}
QLabel#subtitle, QLabel#key {{color:{MUTED};}}
QLabel#state {{color:{SOFT}; padding:5px 10px; background:{CONTAINER};
              border-radius:10px; font-family:'{MONO}';}}
QLabel#heading {{color:{BRIGHT}; font-weight:bold; font-family:'{DISPLAY}'; letter-spacing:1px;}}
QFrame#rule {{background:{LINE};}}
"""
)
