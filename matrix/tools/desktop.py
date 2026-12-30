"""Linux desktop adapters. Every effect uses a resolved target and fixed native argv."""

import asyncio
import configparser
import os
import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import psutil

from matrix.platform.metrics import ROLES
from matrix.platform.session import DesktopSession
from matrix.tools.commands import command
from matrix.tools.contracts import Outcome, Result, ToolError

APP_ROOTS = (
    Path("/usr/share/applications"),
    Path("/usr/local/share/applications"),
    Path("/var/lib/flatpak/exports/share/applications"),
)
APP_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,160}")
WINDOW_ID = re.compile(r"0x[0-9a-fA-F]{8}")
YOUTUBE_HOME = "https://www.youtube.com/"


def verified(summary, evidence):
    return Result(Outcome.SUCCEEDED, summary, evidence)


def uncertain(summary, evidence="No reliable observation of the requested effect."):
    return Result(Outcome.UNVERIFIED, summary + " Outcome unverified.", evidence)


@dataclass(frozen=True, slots=True)
class Application:
    name: str
    id: str
    path: Path
    executable: str
    wm_class: str
    identity: tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class Window:
    id: str
    pid: int
    desktop: int
    geometry: tuple[int, int, int, int]
    wm_class: str
    title: str

    @property
    def identity(self):
        return self.id, self.pid, self.wm_class


def installed(roots=APP_ROOTS):
    result = {}
    for root in roots:
        for path in sorted(root.glob("*.desktop"))[:3000]:
            entry = path.stem
            if entry in result or not APP_ID.fullmatch(entry):
                continue
            try:
                info = path.stat()
                real = path.resolve(strict=True)
                if info.st_size > 65536 or any(
                    p.stat().st_uid == os.getuid()
                    or p.stat().st_mode & 0o002
                    or (p.stat().st_mode & 0o020 and p.stat().st_gid != 0)
                    or os.access(p, os.W_OK)
                    for p in (real, *real.parents, path.parent, *path.parent.parents)
                ):
                    continue
                parser = configparser.ConfigParser(interpolation=None, strict=False)
                parser.read(path, encoding="utf-8")
                group = parser["Desktop Entry"]
                if (
                    group.get("Type") != "Application"
                    or group.getboolean("Hidden", False)
                    or group.getboolean("NoDisplay", False)
                ):
                    continue
                name = group["Name"].strip()
                if not name or not name.isprintable():
                    continue
                args = shlex.split(group.get("Exec", ""))
                executable = Path(args[0]).name if args else ""
                wm_class = group.get("StartupWMClass", "")
                result[entry] = Application(
                    name[:120],
                    entry,
                    path,
                    executable,
                    wm_class,
                    (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns),
                )
            except (OSError, ValueError, KeyError, configparser.Error):
                continue
    return result


def resolve_app(name, apps):
    if name.casefold() in {"chrome", "google chrome"}:
        for entry in ("google-chrome", "google-chrome-stable", "com.google.Chrome"):
            if entry in apps:
                return apps[entry]
    if name.casefold().endswith(".desktop"):
        match = next((a for a in apps.values() if a.id.casefold() == name[:-8].casefold()), None)
        if match:
            return match
        raise ToolError("The selected system desktop entry is unavailable.")
    for role, ids in ROLES.items():
        if name.casefold() == role:
            match = next((apps[i] for i in ids if i in apps), None)
            if match:
                return match
            raise ToolError("No installed launcher was found for that shortcut.")
    query = name.casefold().removesuffix(".desktop")
    exact = [
        a
        for a in apps.values()
        if query in (a.id.casefold(), a.name.casefold(), a.executable.casefold())
    ]
    if not exact:
        exact = [
            a
            for a in apps.values()
            if a.name.casefold().startswith(query + " ") or a.id.casefold().split(".")[-1] == query
        ]
    if len(exact) != 1:
        raise ToolError(
            "Application missing or ambiguous. Use 'list apps' and its exact desktop ID."
        )
    return exact[0]


def probe_windows(session):
    if session != DesktopSession.X11:
        return False
    try:
        for args in (["-m"], ["-lpGx"]):
            if subprocess.run(
                ["/usr/bin/wmctrl", *args],
                timeout=0.5,
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode:
                return False
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def parse_windows(text):
    result = []
    for line in text.splitlines():
        parts = line.split(maxsplit=9)
        if len(parts) < 9 or not WINDOW_ID.fullmatch(parts[0]):
            continue
        try:
            desk, pid, x, y, w, h = map(int, parts[1:7])
            if pid <= 0 or pid == os.getpid():
                continue
            result.append(
                Window(
                    parts[0], pid, desk, (x, y, w, h), parts[7], parts[9] if len(parts) > 9 else ""
                )
            )
        except ValueError:
            continue
    return result


class Desktop:
    def __init__(self, session, run=command):
        self.session = session
        self.run = run

    async def windows(self):
        if self.session != DesktopSession.X11:
            raise ToolError("Window control is unavailable on this desktop session.")
        return parse_windows(await self.run("wmctrl", "-lpGx"))

    async def find_window(self, target):
        windows = await self.windows()
        query = target.casefold()
        matches = [
            w
            for w in windows
            if query
            in (
                w.id.casefold(),
                w.wm_class.casefold(),
                *w.wm_class.casefold().split("."),
                w.title.casefold(),
            )
        ]
        if not matches:
            matches = [w for w in windows if query in w.title.casefold()]
        if len(matches) != 1:
            raise ToolError(
                "Window missing or ambiguous. Use 'list windows' and its exact window ID."
            )
        return matches[0]

    async def list_windows(self):
        windows = await self.windows()
        rows = [f"{w.id}  {w.wm_class} — {w.title[:120]}" for w in windows[:50]]
        return verified(
            "\n".join(rows) or "No controllable windows.", "Window manager list observed."
        )

    async def launch(self, app):
        # Resolve a fresh installed desktop entry before sending it to GIO.
        if (await asyncio.to_thread(installed)).get(app.id) != app:
            raise ToolError("The application launcher changed. Request it again.")

        def processes():
            names = {app.executable}
            if app.id in {"google-chrome", "google-chrome-stable", "com.google.Chrome"}:
                names.add("chrome")
            matches = {
                proc.pid: proc.info
                for proc in psutil.process_iter(["name", "create_time", "ppid"])
                if proc.info["name"] and proc.info["name"] in names
            }
            return {
                (pid, info["create_time"])
                for pid, info in matches.items()
                if info["ppid"] not in matches
            }

        def matching(windows):
            expected = {t.casefold() for t in (app.id, app.executable, app.wm_class) if t}
            return {
                w.id
                for w in windows
                if expected.intersection(w.wm_class.casefold().split("."))
                or w.wm_class.casefold() in expected
            }

        async def observe_windows():
            try:
                return matching(await self.windows())
            except ToolError:
                return set()

        before = await asyncio.to_thread(processes)
        before_windows = await observe_windows()
        await self.run("gio", "launch", str(app.path))
        for _ in range(5):
            await asyncio.sleep(0.35)
            if await observe_windows() - before_windows:
                return verified(f"Opened {app.name}.", "New matching window observed.")
            if await asyncio.to_thread(processes) - before:
                return verified(f"Started {app.name}.", "New matching process observed.")
        return uncertain(f"Launch request sent for {app.name}.")

    async def frame_extents(self, ident):
        output = await self.run("xprop", "-id", ident, "_NET_FRAME_EXTENTS")
        match = re.search(r"=\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)", output)
        if not match:
            raise ToolError("Window frame geometry is unavailable.")
        return tuple(map(int, match.groups()))

    async def frame_geometry(self, ident):
        # wmctrl reports coordinates relative to reparenting frames on Cinnamon. The
        # absolute client position plus EWMH frame extents gives the visible frame.
        info = await self.run("xwininfo", "-id", ident)
        labels = ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height")
        dimensions = [
            re.search(r"^\s*" + label + r":\s*(-?\d+)\s*$", info, re.M) for label in labels
        ]
        if not all(dimensions):
            raise ToolError("Window frame geometry is unavailable.")
        x, y, width, height = (int(m[1]) for m in dimensions)
        left, right, top, bottom = await self.frame_extents(ident)
        return x - left, y - top, width + left + right, height + top + bottom

    async def window_action(self, action, target):
        current = next((w for w in await self.windows() if w.identity == target.identity), None)
        if not current or current.title != target.title:
            raise ToolError("The selected window changed. Request the action again.")
        ident = current.id
        goal = None
        if action in ("maximize", "restore"):
            mode = "add" if action == "maximize" else "remove"
            await self.run("wmctrl", "-ir", ident, "-b", mode + ",maximized_vert,maximized_horz")
            if action == "restore":
                await self.run("wmctrl", "-ia", ident)
        elif action == "focus":
            await self.run("wmctrl", "-ia", ident)
        elif action == "minimize":
            await self.run("xdotool", "windowminimize", ident)
        elif action == "close":
            await self.run("wmctrl", "-ic", ident)
        elif action in ("snap_left", "snap_right"):
            rows = (await self.run("wmctrl", "-d")).splitlines()
            row = next(
                (
                    r
                    for r in rows
                    if re.match(r"\d+\s+\*" if current.desktop < 0 else rf"{current.desktop}\s+", r)
                ),
                "",
            )
            work = re.search(r"WA:\s*(-?\d+),(-?\d+)\s+(\d+)x(\d+)", row)
            if not work:
                raise ToolError("Workspace geometry is unavailable.")
            x, y, width, height = map(int, work.groups())
            half = width // 2
            goal = (x if action == "snap_left" else x + half, y, half, height)
            await self.run("wmctrl", "-ir", ident, "-b", "remove,maximized_vert,maximized_horz")
            for _ in range(8):
                await asyncio.sleep(0.15)
                state = await self.run("xprop", "-id", ident, "_NET_WM_STATE")
                if "_NET_WM_STATE_MAXIMIZED_" not in state:
                    break
            else:
                return uncertain("Window could not be unmaximized for snapping.")
            left, right, top, bottom = await self.frame_extents(ident)
            client = (goal[0], goal[1], half - left - right, height - top - bottom)
            if min(client[2:]) <= 0:
                raise ToolError("The window cannot fit this workspace.")
            await self.run("wmctrl", "-ir", ident, "-e", "0," + ",".join(map(str, client)))
        for _ in range(8):
            await asyncio.sleep(0.15)
            after = next((w for w in await self.windows() if w.identity == target.identity), None)
            if action == "close" and after is None:
                return verified("Selected window closed.", "Window no longer listed.")
            if after is None:
                break
            if action == "focus":
                focused = await self.run("xdotool", "getactivewindow")
                if focused.isdecimal() and int(focused) == int(ident, 16):
                    return verified("Selected window focused.", "Active window ID matches.")
            if action in ("minimize", "maximize", "restore"):
                state = await self.run("xprop", "-id", ident, "_NET_WM_STATE")
                vert = "_NET_WM_STATE_MAXIMIZED_VERT" in state
                horiz = "_NET_WM_STATE_MAXIMIZED_HORZ" in state
                hidden = "_NET_WM_STATE_HIDDEN" in state
                matched = {
                    "minimize": hidden,
                    "maximize": vert and horiz,
                    "restore": not vert and not horiz and not hidden,
                }[action]
                if matched:
                    return verified(
                        f"Window action {action} verified.", "Window state property observed."
                    )
            if goal is not None and all(
                abs(a - b) <= 8 for a, b in zip(await self.frame_geometry(ident), goal, strict=True)
            ):
                return verified("Window snapped.", "Window frame matches work area.")
        return uncertain(f"Window action {action} requested.")

    async def media_target(self):
        names = await self.run(
            "gdbus",
            "call",
            "--session",
            "--dest",
            "org.freedesktop.DBus",
            "--object-path",
            "/org/freedesktop/DBus",
            "--method",
            "org.freedesktop.DBus.ListNames",
        )
        players = set(re.findall(r"'(org\.mpris\.MediaPlayer2\.[A-Za-z0-9_.-]+)'", names))
        if len(players) != 1:
            raise ToolError("Start one MPRIS-compatible media player, or close extra players.")
        name = players.pop()
        owner = await self.run(
            "gdbus",
            "call",
            "--session",
            "--dest",
            "org.freedesktop.DBus",
            "--object-path",
            "/org/freedesktop/DBus",
            "--method",
            "org.freedesktop.DBus.GetNameOwner",
            name,
        )
        result = re.fullmatch(r"\('(:[0-9.]+)',\)", owner)
        if not result:
            raise ToolError("Media player owner could not be verified.")
        return result[1]

    async def media(self, action, owner):
        def call(*args):
            return self.run(
                "gdbus",
                "call",
                "--session",
                "--dest",
                owner,
                "--object-path",
                "/org/mpris/MediaPlayer2",
                "--method",
                *args,
            )

        async def prop(name):
            return await call(
                "org.freedesktop.DBus.Properties.Get", "org.mpris.MediaPlayer2.Player", name
            )

        if action == "status":
            status = await prop("PlaybackStatus")
            return verified(status, "PlaybackStatus observed.")
        before = await prop("Metadata") if action in ("next", "previous") else ""
        await call("org.mpris.MediaPlayer2.Player." + action.title())
        await asyncio.sleep(0.25)
        if action in ("play", "pause"):
            status = await prop("PlaybackStatus")
            expected = "'Playing'" if action == "play" else "'Paused'"
            if expected in status:
                return verified(f"Media {action} verified.", "PlaybackStatus matches.")
        elif before != await prop("Metadata"):
            return verified(f"Media {action} verified.", "Track metadata changed.")
        return uncertain(f"Media {action} requested.")

    async def volume(self, action, value=None):
        if action == "set":
            await self.run("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{value}%")
            output = await self.run("pactl", "get-sink-volume", "@DEFAULT_SINK@")
            levels = [int(n) for n in re.findall(r"(\d+)%", output)]
            if levels and all(abs(n - value) <= 1 for n in levels):
                return verified(f"Volume set to {value}%.", "Sink channel levels observed.")
        else:
            muted = action == "mute"
            await self.run("pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if muted else "0")
            output = await self.run("pactl", "get-sink-mute", "@DEFAULT_SINK@")
            if output == ("Mute: yes" if muted else "Mute: no"):
                return verified(
                    "Volume muted." if muted else "Volume unmuted.", "Sink mute state observed."
                )
        return uncertain("Audio setting requested.")

    async def brightness(self, value):
        await self.run("brightnessctl", "set", f"{value}%")
        current, maximum = (
            await self.run("brightnessctl", "get"),
            await self.run("brightnessctl", "max"),
        )
        if (
            current.isdecimal()
            and maximum.isdecimal()
            and int(maximum)
            and abs(100 * int(current) / int(maximum) - value) <= 2
        ):
            return verified(f"Brightness set to {value}%.", "Observed backlight level matches.")
        return uncertain("Brightness change requested.")

    async def lock(self):
        await self.run("cinnamon-screensaver-command", "--lock")
        await asyncio.sleep(0.25)
        active = (
            "screensaver is active"
            in (await self.run("cinnamon-screensaver-command", "--query")).casefold()
        )
        try:
            locked = await self.run(
                "loginctl", "show-session", "self", "-p", "LockedHint", "--value"
            )
        except ToolError:
            locked = ""
        if active and locked == "yes":
            return verified("Screen locked.", "Cinnamon and login session report lock active.")
        return uncertain("Screen lock requested.")


def browser_target(action, values):
    if action == "search":
        return "https://www.google.com/search?" + urlencode({"q": values["query"]})
    if action == "youtube":
        return YOUTUBE_HOME
    if action == "youtube_search":
        return YOUTUBE_HOME + "results?" + urlencode({"search_query": values["query"]})
    url = values["url"]
    try:
        split = urlsplit(url)
        if (
            split.scheme not in ("https", "http")
            or not split.hostname
            or split.username is not None
            or split.password is not None
            or "\\" in url
            or any(c.isspace() for c in url)
            or split.port == 0
        ):
            raise ValueError
    except ValueError:
        raise ToolError(
            "Use a normal HTTP or HTTPS address without embedded credentials."
        ) from None
    return url
