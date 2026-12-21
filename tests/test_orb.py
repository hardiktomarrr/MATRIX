import pytest
from PyQt6.QtCore import QPoint, QRect, QSize, Qt

from matrix.core.appearance import Appearance
from matrix.core.session import Session
from matrix.platform.capabilities import Capabilities, DesktopSession
from matrix.ui.actions import Actions
from matrix.ui.core import MOTION
from matrix.ui.orb.window import Orb, constrain


@pytest.fixture
def orb(qtbot):
    widget = Orb(Session(Capabilities(DesktopSession.X11)), Actions())
    qtbot.addWidget(widget)
    widget.apply(Appearance())
    widget.show()
    return widget


def test_snap_multiple_monitors():
    bounds = QRect(-1600, 20, 1600, 900)
    size = QSize(390, 205)
    assert constrain(bounds, size, QPoint(-1580, 28), 24) == QPoint(-1600, 20)
    assert constrain(bounds, size, QPoint(-400, 720), 24) == QPoint(-390, 715)
    assert constrain(bounds, size, QPoint(-920, 400), 24) == QPoint(-920, 400)


def test_click_drag_hover_menu(orb, qtbot):
    qtbot.mouseMove(orb, QPoint(75, 75))
    qtbot.mouseClick(orb, Qt.MouseButton.LeftButton, pos=QPoint(80, 80))
    assert orb.expanded and orb.toolbar.isVisible()
    assert "Voice unavailable" in orb.details.text()
    qtbot.mouseClick(orb, Qt.MouseButton.LeftButton, pos=QPoint(80, 80))
    assert not orb.expanded
    with qtbot.waitSignal(orb.positioned):
        qtbot.mousePress(orb, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))
        qtbot.mouseMove(orb, QPoint(115, 94))
        qtbot.mouseRelease(orb, Qt.MouseButton.LeftButton, pos=QPoint(115, 94))
    assert not orb.expanded
    qtbot.mouseClick(orb, Qt.MouseButton.RightButton)
    assert orb.menu.isVisible()
    assert [a.text().split(" ·")[0] for a in orb.menu.actions() if not a.isSeparator()] == [
        "Switch to Full Interface",
        "Mute microphone",
        "Privacy",
        "Settings",
        "Quit",
    ]
    orb.menu.hide()


def test_animation_lifetime(orb):
    assert len(set(MOTION.values())) == 7
    for state in MOTION:
        orb.session.interaction.state = state
        orb.refresh()
        assert orb.core.state == state and orb.core.timer.isActive()
        assert not orb.grab().isNull()
    orb.apply(Appearance(reduced_motion=True))
    assert not orb.core.timer.isActive()
    orb.hide()
    orb.apply(Appearance())
    assert not orb.core.timer.isActive()


def test_wayland_notice(qtbot):
    orb = Orb(Session(Capabilities(DesktopSession.WAYLAND)), Actions())
    qtbot.addWidget(orb)
    orb.apply(Appearance())
    orb.show()
    assert orb.notice.isVisible()
    assert "frameless" in orb.notice.text()
    assert not orb.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert not orb.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


def test_saved_offset_restores_on_same_screen(orb):
    from matrix.ui.orb.window import monitor_id

    screen = orb.screen()
    origin = screen.availableGeometry().topLeft()
    orb.apply(Appearance().moved(monitor_id(screen), 73, 86))
    orb.restore()
    assert orb.pos() == origin + QPoint(73, 86)
    orb.move(origin)
    orb.restore()
    assert orb.pos() == origin + QPoint(73, 86)


def test_level_trace_is_sampled_and_cleared(orb):
    from matrix.core.session import State

    turn = orb.session.interaction
    turn.audio_level = 0.6
    orb.refresh()
    assert not orb.waveform
    turn.state = State.LISTENING
    orb.refresh()
    turn.audio_level = 0.23
    orb.refresh()
    assert list(orb.waveform) == [0.6, 0.23]
    orb.apply(Appearance(reduced_motion=True))
    assert not orb.waveform
    assert not orb.core.timer.isActive()


def test_software_render_is_stable_with_reduced_motion(qtbot, monkeypatch):
    from matrix.core.session import State
    from matrix.ui import core

    monkeypatch.setattr(core, "supports_gl", lambda: False)
    widget = core.Core()
    qtbot.addWidget(widget)
    widget.resize(300, 300)
    widget.show()
    widget.display(State.IDLE, True)
    idle = widget.grab().toImage()
    widget.motion.advance(0.1)
    assert widget.grab().toImage() == idle
    widget.display(State.ERROR, True)
    assert widget.grab().toImage() != idle
    assert not widget.timer.isActive()
    widget.display(State.THINKING, False)
    before = widget.grab().toImage()
    widget.motion.advance(0.1)
    assert widget.grab().toImage() != before
