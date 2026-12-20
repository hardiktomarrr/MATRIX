"""The Phase 0 overlay is static and uses native font scaling."""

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
