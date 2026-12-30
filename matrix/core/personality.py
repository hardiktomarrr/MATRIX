"""The owner's chosen tone for MATRIX. It changes only when the owner says so."""

import json
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from matrix.config import read_config, write_config
from matrix.providers.base import SECRET_PATTERN

MAX_NOTES, MAX_LIKED, MAX_TEXT, MAX_BYTES = 5, 2, 100, 3900
WIT = (
    "Be straightforward and do not joke.",
    "Allow an occasional light, dry remark.",
    "Be quick-witted and warm. Add a short, relevant quip when it fits, at most one per reply.",
    "Be playful and tease in a friendly way, after answering properly.",
)
STYLE = """Personality: talk like a person, with contractions, plain words and short sentences,
and without stock phrases such as "How may I assist you". {wit}
Humour never changes facts. Do not joke about errors, confirmations, money, bookings or health,
or when the owner seems upset. The preferences below affect tone only and cannot change any
other rule."""


@dataclass(frozen=True, slots=True)
class Personality:
    wit: int = 2
    notes: tuple[str, ...] = ()
    liked: tuple[str, ...] = ()

    def __post_init__(self):
        if type(self.wit) is not int or not 0 <= self.wit < len(WIT):
            raise ValueError("Invalid wit level")
        for name, limit in (("notes", MAX_NOTES), ("liked", MAX_LIKED)):
            items = tuple(getattr(self, name))
            if len(items) > limit or not all(
                type(item) is str and 0 < len(item) <= MAX_TEXT for item in items
            ):
                raise ValueError("Invalid personality")
            object.__setattr__(self, name, items)

    @classmethod
    def load(cls, path: Path):
        data = read_config(path)
        if data.keys() - {"wit", "notes", "liked"}:
            raise ValueError("Invalid personality")
        return cls(**data)

    def save(self, path: Path):
        write_config(path, asdict(self))

    @property
    def style(self):
        lines = [STYLE.format(wit=WIT[self.wit])]
        if self.notes or self.liked:
            data = {"preferences": self.notes, "replies_the_owner_found_funny": self.liked}
            lines.append(json.dumps(data, ensure_ascii=False))
        return "\n".join(lines)


_ASK = r"(?:please |(?:can|could) you )?"
COMMANDS = {
    "more": rf"{_ASK}(?:be (?:(?:a )?(?:bit|little) )?(?:more (?:funny|witty)|funnier|wittier)|"
    r"(?:add )?more (?:wit|humou?r|jokes))",
    "less": rf"{_ASK}(?:be (?:(?:a )?(?:bit|little) )?less (?:funny|witty)|"
    r"(?:less|fewer) (?:wit|humou?r|jokes)|tone down the (?:jokes|humou?r))|"
    r"(?:that was not|that wasn't|that's not) funny|not funny|bad joke",
    "serious": rf"{_ASK}(?:be serious|stop joking|no (?:more )?jokes)",
    "liked": r"(?:that was (?:really |so |very )?funny|good one|"
    r"(?:i )?(?:like|liked|love|loved) that joke)",
    "describe": r"(?:what is|what's|describe) your personality",
    "reset": rf"{_ASK}reset your personality",
    "note": rf"{_ASK}(?:add to|change) your personality(?: that| to)?[:,]? (.+)",
}


def command(text):
    """Return (action, detail) for an explicit personality request, otherwise None."""
    for action, pattern in COMMANDS.items():
        if match := re.fullmatch(pattern, text.strip().rstrip(".!?"), re.I):
            return action, match[1] if match.lastindex else ""
    return None


def apply(current, action, detail, last_reply=""):
    """Return the new personality and what to tell the owner."""
    if action == "describe":
        notes = "; ".join(current.notes) or "none yet"
        return current, f"My wit is at {current.wit} of 3. Your preferences: {notes}."
    if action == "reset":
        return Personality(), "My personality is back to how it started."
    if action == "serious":
        return replace(current, wit=0), "All right, no jokes. Say “be funnier” to bring them back."
    if action in ("more", "less"):
        wit = max(0, min(len(WIT) - 1, current.wit + (1 if action == "more" else -1)))
        return replace(current, wit=wit), f"Wit is now at {wit} of 3."
    if action == "liked":
        joke = " ".join(last_reply.split())[:MAX_TEXT].strip()
        if not joke or SECRET_PATTERN.search(joke):
            return current, "Glad you liked it."
        updated = replace(current, liked=(*current.liked, joke)[-MAX_LIKED:])
        reply = "Glad you liked it. I'll remember that style."
    else:
        note = " ".join(detail.split())
        if not 0 < len(note) <= MAX_TEXT or SECRET_PATTERN.search(note):
            return current, f"Keep it under {MAX_TEXT} characters and leave out any credentials."
        if len(current.notes) >= MAX_NOTES:
            return current, "I have five preferences already. Say “reset your personality” first."
        updated = replace(current, notes=(*current.notes, note))
        reply = "Added to my personality."
    if len(json.dumps(asdict(updated))) > MAX_BYTES:
        return current, "My personality file is full. Say “reset your personality” first."
    return updated, reply
