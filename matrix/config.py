"""Non-secret preferences for the primary profile of this Linux account."""

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from stat import S_ISREG
from tempfile import NamedTemporaryFile


class InvalidPreferences(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Preferences:
    microphone: bool = False
    camera: bool = False
    screen: bool = False
    memory: bool = False
    cloud: bool = False

    def __post_init__(self) -> None:
        if any(type(getattr(self, f.name)) is not bool for f in fields(self)):
            raise InvalidPreferences("Expected boolean permissions")


def profile_path() -> Path:
    root = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not root.is_absolute():
        root = Path.home() / ".config"
    return root / "matrix" / "primary.json"


def load_preferences(path: Path) -> Preferences:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding="utf-8") as stream:
            if not S_ISREG(os.fstat(fd).st_mode):
                raise InvalidPreferences("Expected a regular file")
            raw = stream.read(4097)
            if len(raw) > 4096:
                raise InvalidPreferences("Oversized preferences")
            data = json.loads(raw)
    except FileNotFoundError:
        return Preferences()
    except (ValueError, RecursionError):
        raise InvalidPreferences("Unreadable preferences") from None
    if not isinstance(data, dict) or data.keys() - {f.name for f in fields(Preferences)}:
        raise InvalidPreferences("Unexpected preferences")
    return Preferences(**data)


def save_preferences(path: Path, preferences: Preferences) -> None:
    if type(preferences) is not Preferences:
        raise InvalidPreferences("Expected primary profile preferences")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(asdict(preferences), stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
