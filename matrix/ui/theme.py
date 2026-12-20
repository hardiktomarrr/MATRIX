"""Shared desktop styles."""

STYLES = """
QWidget { background: transparent; color: #e6f6ff; font-size: 10pt; }
QFrame#panel { background: #061322; border: 1px solid #178698; border-radius: 16px; }
QLabel#brand { color: #5df5ff; font-size: 16pt; font-weight: bold; letter-spacing: 3px; }
QLabel#subtitle, QLabel#key { color: #a6bfd2; }
QLabel#state { color: #65f3e3; padding: 5px 10px; background: #083238;
               border: 1px solid #17646c; border-radius: 11px; font-weight: bold; }
QLabel#notice { color: #a4eaff; background: #0a2238; border-radius: 7px; padding: 9px; }
QLabel#heading { color: #54ddeb; font-weight: bold; font-size: 9pt; letter-spacing: 1px; }
QFrame#rule { background: #19364d; }
QPushButton { border: 1px solid #355771; border-radius: 7px; padding: 8px 14px;
              background: #102339; font-weight: bold; }
QPushButton#refresh { color: #051e2a; background: #59e6f4; border-color: #59e6f4; }
QPushButton:hover, QPushButton#refresh:hover { background: #174360; color: white; }
QPushButton:focus, QPushButton#refresh:focus { border: 2px solid white; padding: 7px 13px; }
QPushButton#refresh:disabled { background: #17364a; color: #aec9d9; border-color: #17364a; }
QScrollBar:vertical { width: 7px; }
QScrollBar::handle:vertical { background: #347a93; border-radius: 3px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
"""

PANEL_STYLE = """
QWidget {color:#dcf6ff; font-family:Ubuntu; font-size:14px;}
QDialog, QMenu {background:#061426; border:1px solid #1d889e;}
QLabel {background:transparent;}
QLineEdit, QSpinBox {background:#031120; color:#e8faff; border:1px solid #235775;
                    border-radius:6px; padding:7px 9px; selection-background-color:#17546b;}
QLineEdit:focus, QSpinBox:focus {border-color:#4beaff;}
QLabel#summary {background:#0b2940; color:#82f5f8; padding:8px; border-radius:6px;}
QPushButton#primary {background:#58e7f5; color:#021627; font-weight:bold;}
QPushButton, QComboBox, QDoubleSpinBox {
 background:#0a2238; border:1px solid #197289; border-radius:7px; padding:6px 10px;
}
QPushButton:disabled {color:#90acba; border-color:#20485c;}
QPushButton:hover, QMenu::item:selected {background:#0b3e57; color:#63ffff;}
QPushButton:focus, QComboBox:focus, QCheckBox:focus {border:2px solid white;}
QMenu::item {padding:8px 22px;}
QComboBox QAbstractItemView {background:#0a2238; color:white; selection-background-color:#14667f;}
QLabel#title {font-size:19px; color:#66f8ff; font-weight:bold;}
QFrame#card {background:#061426; border:1px solid #24d8ee; border-radius:14px;}
QTabWidget::pane {border:1px solid #215072; padding:10px;}
QTabBar::tab {background:#0a2238; padding:9px;}
QTabBar::tab:selected {background:#135071; color:#93ffff;}
"""


def panel_style(contrast=False):
    if not contrast:
        return PANEL_STYLE
    return (
        PANEL_STYLE.replace("#061426", "#000000")
        .replace("#dcf6ff", "#ffffff")
        .replace("#197289", "#ffffff")
        .replace("#90acba", "#ffffff")
    )
