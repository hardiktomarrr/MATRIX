import pytest

from matrix.platform.capabilities import Capabilities
from matrix.platform.session import DesktopSession, detect_session


@pytest.mark.parametrize(
    ("reported", "display", "wayland", "platform", "expected"),
    [
        ("x11", ":0", "", "xcb", DesktopSession.X11),
        ("", ":0", "", "xcb", DesktopSession.X11),
        ("wayland", ":0", "", "xcb", DesktopSession.WAYLAND),
        ("x11", ":0", "wayland-0", "xcb", DesktopSession.WAYLAND),
        ("", "", "", "wayland-egl", DesktopSession.WAYLAND),
        ("x11", ":0", "", "offscreen", DesktopSession.UNKNOWN),
        ("tty", ":0", "", "xcb", DesktopSession.UNKNOWN),
        ("", "", "", "xcb", DesktopSession.UNKNOWN),
    ],
)
def test_session_evidence(reported, display, wayland, platform, expected):
    env = {"XDG_SESSION_TYPE": reported, "DISPLAY": display, "WAYLAND_DISPLAY": wayland}
    capabilities = Capabilities(detect_session(env, platform))
    assert capabilities.session == expected
    assert capabilities.request_overlay == (expected == DesktopSession.X11)
    assert not any(
        [capabilities.global_input, capabilities.screen_capture, capabilities.window_control]
    )
    if not capabilities.request_overlay:
        assert "frameless" in capabilities.notice
