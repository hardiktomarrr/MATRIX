"""Grab just one explicit shortcut on a separate X connection. No key monitoring."""

from itertools import product
from select import select
from threading import Event, Thread
from time import monotonic

from matrix.core.appearance import SHORTCUTS


class GlobalShortcut:
    def __init__(self, shortcut, activated, report):
        self._stop = Event()
        self.thread = Thread(
            target=self._listen,
            args=(shortcut, activated, report),
            name="matrix-shortcut",
            daemon=True,
        )
        self.thread.start()

    def stop(self):
        self._stop.set()

    def _listen(self, shortcut, activated, report):
        try:
            from Xlib import XK, X, display

            connection = display.Display()
            try:
                root = connection.screen().root
                key = connection.keysym_to_keycode(XK.string_to_keysym("m"))
                if not key:
                    raise ValueError
                modifiers = dict(
                    zip(
                        SHORTCUTS[:3],
                        (
                            X.ControlMask | X.Mod1Mask,
                            X.ControlMask | X.ShiftMask,
                            X.Mod4Mask | X.ShiftMask,
                        ),
                        strict=True,
                    )
                )[shortcut]
                errors = []

                def failed(error, request):
                    errors.append(error)
                    return True

                for caps, num in product((0, X.LockMask), (0, X.Mod2Mask)):
                    root.grab_key(
                        key,
                        modifiers | caps | num,
                        False,
                        X.GrabModeAsync,
                        X.GrabModeAsync,
                        onerror=failed,
                    )
                connection.sync()
                if errors:
                    report("Shortcut in use · Choose another")
                    return
                report("Registered on X11")
                last = 0.0
                while not self._stop.is_set():
                    if (
                        not connection.pending_events()
                        and not select([connection], [], [], 0.15)[0]
                    ):
                        continue
                    event = connection.next_event()
                    if event.type == X.KeyPress and monotonic() - last > 0.45:
                        activated()
                        last = monotonic()
            finally:
                connection.close()
        except Exception:
            report("Global shortcut unavailable")
