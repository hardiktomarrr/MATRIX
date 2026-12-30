"""Explicit, single-action user commands. Provider text never enters this router."""

import re

from matrix.tools.travel import REDBUS_OPEN, parse_bus

YOUTUBE = r"you\s*tube(?:\.com| dot com)?"
YOUTUBE_OPEN = rf"(?:open|visit|launch|start|go to|pull up|bring up) (?:www\.)?{YOUTUBE}"
YOUTUBE_QUERY = re.compile(
    rf"(?:search(?: on)? {YOUTUBE} for|{YOUTUBE_OPEN},? (?:and |and then |then )"
    rf"(?:play|search for|find)) (.+?)"
    rf"(?: on (?:it|{YOUTUBE}))?$|"
    rf"(?:play|find|look up|search for) (.+?) on {YOUTUBE}$",
    re.I,
)


def parse(prompt: str):
    text = prompt.strip()
    polite = re.match(r"^(?:can|could|would|will) you\s+", text, flags=re.I)
    if text.endswith("?"):
        if not polite:
            return None
        text = text[:-1]
    if text.endswith((".", "!")) and not re.search(r"(?:https?://|/|~)", text):
        text = text[:-1]
    if polite:
        text = text[polite.end() :]
    text = re.sub(r"^please,?\s+", "", text, flags=re.I)
    text = re.sub(r",?\s+please$", "", text, flags=re.I)
    lower = text.casefold()
    if re.fullmatch(YOUTUBE_OPEN, text, re.I):
        return "browser.youtube", {}
    if match := YOUTUBE_QUERY.fullmatch(text):
        query = match[1] or match[2]
        if query.casefold() in {"a song", "some music", "something"}:
            return "browser.youtube", {}
        return "browser.youtube_search", {"query": query}
    if REDBUS_OPEN.fullmatch(text):
        return "browser.redbus", {}
    if trip := parse_bus(text):
        return "browser.bus_search", trip
    exact = {
        "list windows": ("window.list", {}),
        "list open windows": ("window.list", {}),
        "list apps": ("app.list", {}),
        "list applications": ("app.list", {}),
        "pause media": ("media.pause", {}),
        "play media": ("media.play", {}),
        "resume media": ("media.play", {}),
        "next track": ("media.next", {}),
        "previous track": ("media.previous", {}),
        "media status": ("media.status", {}),
        "mute volume": ("volume.mute", {}),
        "unmute volume": ("volume.unmute", {}),
        "lock screen": ("system.lock", {}),
        "lock the screen": ("system.lock", {}),
        "lock my screen": ("system.lock", {}),
        "undo last deletion": ("file.restore", {}),
        "restore last trashed item": ("file.restore", {}),
        "action history": ("history.list", {}),
        "clear action history": ("history.clear", {}),
    }
    if lower in exact:
        return exact[lower]
    if re.match(
        r"^(?:execute|run|sudo|install|uninstall|upload|download|send|pay|reboot|shutdown|"
        r"shut down|log out|disable firewall|"
        r"reveal (?:my |the )?(?:api keys?|secrets?|passwords?))\b",
        lower,
    ):
        return "policy.prohibited", {}
    match = re.fullmatch(r"(?:set )?volume(?: to)? (\d{1,3})(?:\s*(?:%|percent))?", text, re.I)
    if match:
        return "volume.set", {"percent": int(match[1])}
    match = re.fullmatch(r"(?:set )?brightness(?: to)? (\d{1,3})(?:\s*(?:%|percent))?", text, re.I)
    if match:
        return "brightness.set", {"percent": int(match[1])}
    match = re.fullmatch(
        r"(focus|switch to|minimize|maximize|restore|close|snap left|snap right) "
        r"(?:the )?(.+?)(?: window)?",
        text,
        re.I,
    )
    if match:
        action = {"switch to": "focus", "snap left": "snap_left", "snap right": "snap_right"}.get(
            match[1].lower(), match[1].lower()
        )
        return f"window.{action}", {"window": match[2]}
    match = re.fullmatch(
        r"(?:delete|trash|move to trash) (?:my |the )?(.+?)(?: folder)?", text, re.I
    )
    if match:
        return "file.trash", {"path": match[1]}
    match = re.fullmatch(
        r"(?:list files in|list folder|open folder|open directory) (?:my |the )?(.+?)(?: folder)?",
        text,
        re.I,
    )
    if match:
        return ("file.list" if lower.startswith("list") else "file.open"), {"path": match[1]}
    match = re.fullmatch(r"(?:open|visit) (https?://\S+)", text, re.I)
    if match:
        return "browser.open", {"url": match[1]}
    match = re.fullmatch(r"(?:search (?:the web|online) for|web search) (.+)", text, re.I)
    if match:
        return "browser.search", {"query": match[1]}
    match = re.fullmatch(r"open (?:my |the )?(.+) folder", text, re.I)
    if match:
        return "file.open", {"path": match[1]}
    match = re.fullmatch(r"(open|launch|start) (?:the )?(.+?)(?: app| application)?", text, re.I)
    if match:
        target = match[2]
        if (
            match[1].casefold() == "open"
            and not lower.endswith((" app", " application"))
            and (
                target.startswith(("/", "~/"))
                or target.casefold()
                in (
                    "downloads",
                    "documents",
                    "desktop",
                    "pictures",
                    "music",
                    "videos",
                )
            )
        ):
            return "file.open", {"path": target}
        return "app.launch", {"application": target}
    return None
