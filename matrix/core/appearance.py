"""Validated UI preferences for the signed-in user's primary profile."""

import re
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from pathlib import Path

from matrix.config import InvalidPreferences, read_config, write_config


class Mode(StrEnum):
    ORB = "orb"
    FULL = "full"


SHORTCUTS = ("Ctrl+Alt+M", "Ctrl+Shift+M", "Super+Shift+M", "Off")


@dataclass(frozen=True, slots=True)
class Appearance:
    mode: Mode = Mode.ORB
    hotkey: str = SHORTCUTS[0]
    reduced_motion: bool = False
    high_contrast: bool = False
    scale: int = 100
    positions: dict[str, list[int]] = field(default_factory=dict)
    monitor: str = ""

    def __post_init__(self):
        if not isinstance(self.mode, Mode) or self.hotkey not in SHORTCUTS:
            raise InvalidPreferences("Invalid mode or shortcut")
        if type(self.scale) is not int or self.scale not in (85, 100, 115, 130):
            raise InvalidPreferences("Invalid UI size")
        if any(type(flag) is not bool for flag in (self.reduced_motion, self.high_contrast)):
            raise InvalidPreferences("Invalid appearance")
        if not isinstance(self.positions, dict) or len(self.positions) > 16:
            raise InvalidPreferences("Invalid monitors")
        for name, point in self.positions.items():
            if not re.fullmatch("[0-9a-f]{16}", name) or type(point) is not list or len(point) != 2:
                raise InvalidPreferences("Invalid position")
            if any(type(n) is not int or not 0 <= n <= 100000 for n in point):
                raise InvalidPreferences("Invalid coordinates")
        if not isinstance(self.monitor, str) or (
            self.monitor and self.monitor not in self.positions
        ):
            raise InvalidPreferences("Unknown monitor")

    def moved(self, monitor: str, x: int, y: int):
        positions = self.positions.copy()
        positions.pop(monitor, None)
        if len(positions) == 16:
            del positions[next(iter(positions))]
        positions[monitor] = [x, y]
        return replace(self, monitor=monitor, positions=positions)

    @classmethod
    def load(cls, path: Path):
        data = read_config(path)
        try:
            data["mode"] = Mode(data.get("mode", Mode.ORB))
            return cls(**data)
        except (ValueError, TypeError):
            raise InvalidPreferences("Invalid UI preferences") from None

    def save(self, path: Path):
        # Revalidate the mutable coordinate lists before serialization.
        Appearance(**asdict(self))
        write_config(path, asdict(self))
