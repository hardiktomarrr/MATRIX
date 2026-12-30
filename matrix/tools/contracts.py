"""Immutable contracts shared by the intent router, policy, runtime and UI."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from matrix.providers.base import SECRET_PATTERN


class Impact(StrEnum):
    READ = "read_only"
    LOCAL = "reversible_local"
    SENSITIVE = "external_or_sensitive"
    DESTRUCTIVE = "destructive_or_privileged"
    PROHIBITED = "prohibited"


class Outcome(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNVERIFIED = "unverified"
    CANCELLED = "cancelled"
    BLOCKED = "blocked"


class ToolError(Exception):
    """A fixed, user-readable error from a trusted adapter."""


@dataclass(frozen=True, slots=True)
class Parameter:
    name: str
    kind: Literal["string", "integer"] = "string"
    choices: tuple[str, ...] = ()
    maximum: int = 512

    def schema(self):
        if self.kind == "integer":
            return {"type": "integer", "minimum": 0, "maximum": self.maximum}
        result = {"type": "string", "minLength": 1, "maxLength": self.maximum}
        if self.choices:
            result["enum"] = list(self.choices)
        return result

    def validate(self, value):
        if self.kind == "integer":
            return type(value) is int and 0 <= value <= self.maximum
        return (
            type(value) is str
            and 0 < len(value) <= self.maximum
            and value.isprintable()
            and value == value.strip()
            and not SECRET_PATTERN.search(value)
            and (not self.choices or value in self.choices)
        )


@dataclass(frozen=True, slots=True)
class Manifest:
    name: str
    description: str
    parameters: tuple[Parameter, ...]
    capability: str
    impact: Impact
    platforms: tuple[str, ...]
    preconditions: str
    timeout: float
    verification: str
    handler: str
    undo: str | None = None

    @property
    def schema(self):
        return {
            "type": "object",
            "properties": {p.name: p.schema() for p in self.parameters},
            "required": [p.name for p in self.parameters],
            "additionalProperties": False,
        }

    def validate(self, values):
        if type(values) is not dict or set(values) != {p.name for p in self.parameters}:
            raise ToolError("Invalid action parameters.")
        if not all(p.validate(values[p.name]) for p in self.parameters):
            raise ToolError("Invalid action parameters.")
        return tuple((p.name, values[p.name]) for p in self.parameters)


@dataclass(frozen=True, slots=True)
class Plan:
    manifest: Manifest
    parameters: tuple[tuple[str, str | int], ...] = field(repr=False)
    target: object = field(repr=False)
    summary: str
    classification: str = "local"
    id: UUID = field(default_factory=uuid4)
    proposed: bool = False

    @property
    def requires_confirmation(self):
        return self.proposed or self.manifest.impact in (Impact.SENSITIVE, Impact.DESTRUCTIVE)


@dataclass(frozen=True, slots=True)
class Confirmation:
    id: UUID
    summary: str
    consequence: str
    expires: float
    # "Edit search" puts edit_prefix + edit_text in the composer and selects edit_text.
    edit_prefix: str = field(default="", repr=False)
    edit_text: str = field(default="", repr=False)


@dataclass(frozen=True, slots=True)
class Result:
    status: Outcome
    summary: str
    evidence: str
    undo: object = field(default=None, repr=False)
