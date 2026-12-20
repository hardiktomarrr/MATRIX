"""Non-secret connection metadata. Keyring references are scoped to one endpoint."""

from dataclasses import asdict, dataclass, replace
from pathlib import Path

from matrix.config import read_config, write_config
from matrix.providers.base import Options, Provider, Status


@dataclass(frozen=True, slots=True)
class Connection:
    options: Options
    stored: bool = False
    last: Status = Status.MISSING
    checked: int = 0
    paused: bool = False

    def __post_init__(self):
        if any(type(flag) is not bool for flag in (self.stored, self.paused)):
            raise ValueError
        if type(self.checked) is not int or not 0 <= self.checked <= 99999999999:
            raise ValueError
        if self.options.local and self.stored:
            raise ValueError

    @property
    def status(self):
        if self.paused:
            return Status.REJECTED
        if (
            not self.stored
            and not self.options.local
            and self.last in (Status.CONNECTED, Status.UNVERIFIED)
        ):
            return Status.MISSING
        return self.last


@dataclass(frozen=True, slots=True)
class Profile:
    active: Provider = Provider.GEMINI
    cloud: bool = False
    connections: tuple[Connection, ...] = ()

    def get(self, provider=None):
        name = provider or self.active
        return next(
            (item for item in self.connections if item.options.provider == name),
            Connection(Options.default(name)),
        )

    def update(self, connection, *, select=True):
        provider = connection.options.provider
        others = tuple(c for c in self.connections if c.options.provider != provider)
        return replace(
            self, active=provider if select else self.active, connections=(*others, connection)
        )

    def save(self, path: Path):
        write_config(path, asdict(self))

    @classmethod
    def load(cls, path: Path):
        data = read_config(path)
        if not data:
            return cls()
        try:
            if set(data) != {"active", "cloud", "connections"} or type(data["cloud"]) is not bool:
                raise ValueError
            connections = []
            for item in data["connections"]:
                options = item.pop("options")
                options["provider"] = Provider(options["provider"])
                item["last"] = Status(item["last"])
                connections.append(Connection(Options(**options), **item))
            if len(set(c.options.provider for c in connections)) != len(connections):
                raise ValueError
            return cls(Provider(data["active"]), data["cloud"], tuple(connections))
        except (ValueError, TypeError, AttributeError, KeyError, IndexError):
            raise ValueError("Invalid AI preferences") from None
