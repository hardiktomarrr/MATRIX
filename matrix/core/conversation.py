"""Bounded conversation context with local, extractive summaries of older turns."""

import re
import sqlite3
from dataclasses import dataclass

from matrix.memory.database import database
from matrix.memory.topics import terms
from matrix.providers.base import SECRET_PATTERN

SCHEMA = """
CREATE TABLE IF NOT EXISTS exchange (
    id INTEGER PRIMARY KEY, scope TEXT NOT NULL, prompt TEXT NOT NULL,
    answer TEXT NOT NULL, compact INTEGER NOT NULL DEFAULT 0
)
"""
RECENT = 6
OLDER = 18
HISTORY_BUDGET = 6000
FOLLOW_UP = re.compile(
    r"^(?:and\b|then\b|why\??$|"
    r"(?:give|show) (?:me )?(?:an? |another )?example\b|"
    r"(?:tell me|explain) more\b|"
    r"(?:what|how|why) (?:about (?:it|that|those|them)|(?:is|does|do|can) (?:it|that|they))\b)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class Exchange:
    scope: str
    prompt: str
    answer: str
    compact: bool = False

    def summarize(self):
        return Exchange(
            self.scope,
            self.prompt[:320],
            self.answer[:480].rsplit(" ", 1)[0] + "…" if len(self.answer) > 480 else self.answer,
            True,
        )


def scope_for(options):
    return f"{options.provider} {options.base_url}"


def safe_exchange(scope, prompt, answer):
    if (
        not prompt.strip()
        or not answer.strip()
        or any(SECRET_PATTERN.search(value) for value in (prompt, answer))
    ):
        return None
    return Exchange(scope, prompt.strip()[:2500], answer.strip()[:2500])


class Conversation:
    def __init__(self, path):
        self.path = path
        self.enabled = False
        self.turns = []

    def restore(self):
        with database(self.path, SCHEMA) as db:
            if db is None:
                return
            rows = db.execute(
                "SELECT scope, prompt, answer, compact FROM exchange ORDER BY id DESC LIMIT ?",
                (RECENT + OLDER,),
            ).fetchall()
        self.turns = [
            Exchange(scope, prompt, answer, bool(compact))
            for scope, prompt, answer, compact in reversed(rows)
            if safe_exchange(scope, prompt, answer)
        ]

    def transcript(self):
        return "\n\n".join(
            f"You   {turn.prompt}\nMATRIX   {turn.answer}"
            for turn in self.turns
            if not turn.compact
        )

    def clear(self):
        try:
            self.path.lstat()
        except FileNotFoundError:
            pass
        else:
            with database(self.path, SCHEMA, write=True) as db:
                db.execute("DELETE FROM exchange")
        self.turns.clear()

    def append(self, scope, prompt, answer):
        turn = safe_exchange(scope, prompt, answer)
        if turn is None:
            return
        self.turns.append(turn)
        recent = [i for i, item in enumerate(self.turns) if not item.compact]
        for index in recent[:-RECENT]:
            self.turns[index] = self.turns[index].summarize()
        self.turns = self.turns[-(RECENT + OLDER) :]
        if not self.enabled:
            return
        with database(self.path, SCHEMA, write=True) as db:
            db.execute(
                "INSERT INTO exchange (scope, prompt, answer) VALUES (?, ?, ?)",
                (turn.scope, turn.prompt, turn.answer),
            )
            for row_id, dest, user, reply in db.execute(
                "SELECT id, scope, prompt, answer FROM exchange WHERE compact = 0 "
                "ORDER BY id DESC LIMIT -1 OFFSET ?",
                (RECENT,),
            ).fetchall():
                summary = Exchange(dest, user, reply).summarize()
                db.execute(
                    "UPDATE exchange SET compact = 1, prompt = ?, answer = ? WHERE id = ?",
                    (summary.prompt, summary.answer, row_id),
                )
            db.execute(
                "DELETE FROM exchange WHERE id IN "
                "(SELECT id FROM exchange ORDER BY id DESC LIMIT -1 OFFSET ?)",
                (RECENT + OLDER,),
            )

    def context(self, scope, prompt, *, follow=False, key=None):
        available = [
            turn
            for turn in self.turns
            if turn.scope == scope
            and (not key or key not in turn.prompt and key not in turn.answer)
        ]
        query = terms(prompt)
        anchor = None
        if follow and available:
            for index, turn in enumerate(reversed(available)):
                if index >= 3:
                    break
                anchor = index
                query |= terms(turn.prompt)
                if not FOLLOW_UP.match(turn.prompt):
                    break
        history, older = [], []
        budget = min(HISTORY_BUDGET, 10000 - len(prompt))
        for index, turn in enumerate(reversed(available)):
            if not (query & terms(turn.prompt) or (anchor is not None and index <= anchor)):
                continue
            pair = turn.prompt, turn.answer
            if turn.compact:
                if len(older) < 2:
                    older.append(pair)
            elif (size := len(turn.prompt) + len(turn.answer)) <= budget:
                history.append(pair)
                budget -= size
        return tuple(reversed(history)), tuple(reversed(older))


STORAGE_ERRORS = (OSError, sqlite3.Error, UnicodeError)
