from collections.abc import Mapping
from enum import StrEnum


class DesktopSession(StrEnum):
    X11 = "X11"
    WAYLAND = "Wayland"
    UNKNOWN = "Unknown"


def detect_session(env: Mapping[str, str], qt_platform: str) -> DesktopSession:
    """XWayland can present xcb and DISPLAY within a Wayland session."""
    reported = env.get("XDG_SESSION_TYPE", "").lower()
    if reported == "wayland" or env.get("WAYLAND_DISPLAY") or qt_platform.startswith("wayland"):
        return DesktopSession.WAYLAND
    if reported in ("x11", "") and env.get("DISPLAY") and qt_platform == "xcb":
        return DesktopSession.X11
    return DesktopSession.UNKNOWN
