"""Passive local observations. A link does not establish internet access."""

import configparser
import ipaddress
import os
import re
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path

import psutil


@dataclass(frozen=True)
class Metrics:
    cpu: float | None = None
    ram: float | None = None
    battery: float | None = None
    network: bool | None = None
    volume: str = "Unavailable"


def network_up() -> bool:
    stats = psutil.net_if_stats()
    return any(
        name in stats
        and stats[name].isup
        and addr.family in (socket.AF_INET, socket.AF_INET6)
        and not ipaddress.ip_address(addr.address.split("%")[0]).is_loopback
        for name, addrs in psutil.net_if_addrs().items()
        for addr in addrs
    )


def volume() -> str:
    def query(command):
        return subprocess.run(
            ["/usr/bin/pactl", command, "@DEFAULT_SINK@"],
            capture_output=True,
            timeout=0.5,
            check=True,
            env={**os.environ, "LC_ALL": "C"},
        ).stdout

    if b"yes" in query("get-sink-mute"):
        return "Muted"
    match = re.search(rb"\d+%", query("get-sink-volume"))
    return match[0].decode() if match else "Unavailable"


def observe(func, fallback=None):
    try:
        return func()
    except (
        psutil.Error,
        OSError,
        ValueError,
        AttributeError,
        NotImplementedError,
        subprocess.SubprocessError,
    ):
        return fallback


def sample() -> Metrics:
    return Metrics(
        observe(lambda: psutil.cpu_percent(interval=0.12)),
        observe(lambda: psutil.virtual_memory().percent),
        observe(lambda: psutil.sensors_battery().percent),
        observe(network_up),
        observe(volume, "Unavailable"),
    )


# Only read the display name of recognized desktop entries. Never parse or run Exec.
ROLES = {
    "browser": ("firefox", "google-chrome", "chromium", "brave-browser"),
    "files": ("nemo", "org.gnome.Nautilus", "thunar"),
    "terminal": ("org.gnome.Terminal", "xfce4-terminal", "kitty", "Alacritty"),
    "code": ("code", "xed", "org.x.editor", "org.gnome.TextEditor"),
    "music": ("spotify", "org.gnome.Rhythmbox3"),
    "video": ("io.github.celluloid_player.Celluloid", "vlc", "org.gnome.Totem"),
}


def installed_apps(directory: Path = Path("/usr/share/applications")) -> dict[str, str]:
    apps = {}
    for role, entries in ROLES.items():
        for candidate in entries:
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read(directory / f"{candidate}.desktop", encoding="utf-8")
                group = parser["Desktop Entry"]
                if group.get("Type") != "Application" or group.getboolean("Hidden", False):
                    continue
                name = group["Name"].strip()
                if name and name.isprintable():
                    apps[role] = name[:40]
                    break
            except (configparser.Error, KeyError, ValueError):
                continue
    return apps
