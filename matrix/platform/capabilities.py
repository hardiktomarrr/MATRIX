from dataclasses import dataclass

from matrix.platform.session import DesktopSession


@dataclass(frozen=True, slots=True)
class Capabilities:
    session: DesktopSession
    # External access defaults to unavailable until a native adapter is verified.
    screen_capture: bool = False
    global_input: bool = False
    window_control: bool = False

    @property
    def request_overlay(self) -> bool:
        return self.session == DesktopSession.X11

    @property
    def notice(self) -> str:
        if self.request_overlay:
            return "X11 overlay requested"
        return f"{self.session} session · Standard frameless window. Always-on-top unavailable."
