"""Non-interactive checks only. No sensor streams, networking or stored keys."""

import sqlite3
from contextlib import closing
from ctypes import CDLL
from importlib.util import find_spec
from pathlib import Path

from matrix.config import InvalidPreferences, Preferences, load_preferences
from matrix.platform.capabilities import Capabilities
from matrix.security.keyring import service_available
from matrix.tools.desktop import probe_windows


def audio_installed() -> bool:
    try:
        # Importing sounddevice itself initializes PortAudio and can enumerate devices.
        return find_spec("sounddevice") is not None and CDLL("libportaudio.so.2") is not None
    except (ImportError, OSError, ValueError):
        return False


def sqlite_usable() -> bool:
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            return db.execute("SELECT 1").fetchone() == (1,)
    except sqlite3.Error:
        return False


def check_profile(path: Path) -> tuple[Preferences, str]:
    try:
        preferences = load_preferences(path)
    except (InvalidPreferences, OSError):
        return Preferences(), "Defaults active · Check primary.json and retry"
    return preferences, "Primary profile" if path.is_file() else "Private defaults"


def check_health(path: Path, capabilities: Capabilities) -> tuple[tuple[str, str], ...]:
    prefs, profile = check_profile(path)
    sound = audio_installed()
    database = sqlite_usable()
    keyring = service_available()
    rows = [
        ("Preferences", profile),
        (
            "Secret Service",
            "Detected · Keys unchecked" if keyring else "Unavailable · Check keyring",
        ),
        ("Microphone", "Off" if not prefs.microphone else "Off · Voice unavailable"),
        ("Speakers", "Playback untested" if sound else "Unavailable · Check PortAudio"),
        ("Camera", "Off" if not prefs.camera else "Off · Camera adapter unavailable"),
        ("Screen sharing", "Off" if not capabilities.screen_capture else "Permission required"),
        ("AI provider", "Not configured · Cloud off"),
        (
            "Memory",
            ("Conversation storage enabled" if prefs.memory else "Explicit memories only")
            if database
            else "Off · Check SQLite installation",
        ),
    ]
    for label, verified in [
        ("Screen capture", capabilities.screen_capture),
        ("Global input", capabilities.global_input),
        ("Window control", probe_windows(capabilities.session)),
    ]:
        rows.append((label, "Verified" if verified else "Unavailable · No verified adapter"))
    return tuple(rows)
