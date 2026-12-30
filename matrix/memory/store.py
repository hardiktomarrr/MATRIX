"""Explicit facts and opt-in observations, independent of conversation history."""

import re
from dataclasses import dataclass
from time import time_ns

from matrix.memory.database import database
from matrix.memory.topics import key, terms
from matrix.providers.base import SECRET_PATTERN

SCHEMA = """
CREATE TABLE IF NOT EXISTS memory (
    key TEXT PRIMARY KEY, topic TEXT NOT NULL, value TEXT NOT NULL,
    kind TEXT NOT NULL, origin TEXT NOT NULL, uses INTEGER NOT NULL DEFAULT 1,
    revision INTEGER NOT NULL
)
"""
SENSITIVE = re.compile(
    r"\b(?:password|passphrase|private key|api key|access token|recovery code|"
    r"credit card|social security number|one.time (?:code|password))\b",
    re.I,
)
PREFERENCE = re.compile(r"^I prefer ([^.!?]+?)(?:\s+(?:over|instead of|because)\s+|$)", re.I)
DECISION = re.compile(r"^(?:we|I) decided (?:to|that) (.+)", re.I)


class InvalidMemory(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Fact:
    topic: str
    value: str
    kind: str
    origin: str = "explicit"
    uses: int = 1
    revision: int = 0

    @property
    def tag(self):
        topic = key(self.topic)
        return f"app:{topic}" if self.kind == "application" else topic


def draft(statement, *, automatic=False):
    value = " ".join(statement.strip().split()).rstrip(".")
    if not value or len(value) > 600 or SECRET_PATTERN.search(value) or SENSITIVE.search(value):
        if automatic:
            return None
        raise InvalidMemory(
            "Use a short, credential-free note such as ‘Remember project: details’."
        )
    subject = re.fullmatch(r"(.+?)\s*(?::\s+|\s+(?:is|are)\s+)(.+)", value, re.I)
    preference, decision = PREFERENCE.match(value), DECISION.match(value)
    if preference:
        topic, kind = preference[1], "preference"
    elif decision:
        topic, kind = decision[1][:100], "decision"
    elif subject:
        topic = re.sub(r"^(?:my|the)\s+", "", subject[1], flags=re.I)
        wording = terms(topic + " " + subject[2])
        if wording & {"preferred", "preference", "favorite", "favourite"}:
            kind = "preference"
        elif wording & {"project", "initiative", "repository"}:
            kind = "project"
        elif wording & {"configuration", "setting", "version", "environment", "stack"}:
            kind = "configuration"
        else:
            kind = "fact"
        if automatic and (kind == "fact" or not value.casefold().startswith("my ")):
            return None
    elif automatic:
        return None
    else:
        topic, kind = value[:100], "fact"
    return Fact(topic[:100], value, kind, "observed" if automatic else "explicit")


class Memory:
    def __init__(self, path):
        self.path = path

    def save(self, fact):
        tag = fact.tag
        if not tag:
            raise InvalidMemory("Give the memory a topic I can find again.")
        with database(self.path, SCHEMA, write=True) as db:
            current = db.execute("SELECT origin FROM memory WHERE key = ?", (tag,)).fetchone()
            if current and current[0] == "explicit" and fact.origin != "explicit":
                return
            if current is None and db.execute("SELECT count(*) FROM memory").fetchone()[0] >= 500:
                raise InvalidMemory("Memory is full. Forget a saved topic before adding another.")
            db.execute(
                "INSERT INTO memory VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET topic=excluded.topic, value=excluded.value, "
                "kind=excluded.kind, origin=excluded.origin, "
                "revision=max(excluded.revision, memory.revision + 1), "
                "uses=CASE WHEN excluded.kind = 'application' THEN memory.uses + 1 ELSE 1 END",
                (tag, fact.topic, fact.value, fact.kind, fact.origin, fact.uses, time_ns()),
            )

    def _read(self, query, args=()):
        with database(self.path, SCHEMA) as db:
            return tuple(Fact(*row) for row in db.execute(query, args)) if db else ()

    def exact(self, topic):
        tag = key(topic)
        matches = self._read(
            "SELECT topic, value, kind, origin, uses, revision FROM memory "
            "WHERE key IN (?, ?) ORDER BY kind = 'application' LIMIT 1",
            (tag, f"app:{tag}"),
        )
        return matches[0] if matches else None

    def relevant(self, prompt, *, limit=3):
        query = terms(prompt)
        if not query:
            return ()
        ranked = []
        for fact in self._read(
            "SELECT topic, value, kind, origin, uses, revision FROM memory "
            "ORDER BY revision DESC LIMIT 500"
        ):
            tags = terms(fact.topic)
            overlap = query & tags
            if overlap and (len(overlap) >= 2 or tags <= query):
                ranked.append((len(overlap), fact))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return tuple(fact for _, fact in ranked[:limit])

    def recent(self, *, applications=False):
        fields = "SELECT topic, value, kind, origin, uses, revision FROM memory "
        query = (
            "WHERE kind = 'application' ORDER BY uses DESC, revision DESC LIMIT 8"
            if applications
            else "ORDER BY revision DESC LIMIT 8"
        )
        return self._read(fields + query)

    def forget(self, fact):
        with database(self.path, SCHEMA, write=True) as db:
            return bool(
                db.execute(
                    "DELETE FROM memory WHERE key = ? AND revision = ?",
                    (fact.tag, fact.revision),
                ).rowcount
            )
