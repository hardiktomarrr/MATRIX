"""Blocking operations. Call only from a worker, never a Qt slot."""

import subprocess
from enum import StrEnum


class Provider(StrEnum):
    GEMINI = "gemini"
    OPENAI_COMPAT = "openai_compat"


class SecretUnavailable(RuntimeError):
    pass


def service_available() -> bool:
    """Check the D-Bus service without opening or unlocking any collection."""
    try:
        result = subprocess.run(
            [
                "/usr/bin/gdbus",
                "call",
                "--session",
                "--dest",
                "org.freedesktop.DBus",
                "--object-path",
                "/org/freedesktop/DBus",
                "--method",
                "org.freedesktop.DBus.NameHasOwner",
                "org.freedesktop.secrets",
            ],
            timeout=1.5,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        return result.stdout.strip() == b"(true,)"
    except (OSError, subprocess.SubprocessError):
        return False


def _backend():
    # Never use automatic backend selection, which can include plaintext plugins.
    from keyring.backends.SecretService import Keyring

    return Keyring()


class SecretStore:
    _service = "matrix-mint-assistant.primary"

    def __init__(self, provider: Provider):
        self._account = Provider(provider).value

    def read(self) -> str | None:
        try:
            return _backend().get_password(self._service, self._account)
        except Exception:
            raise SecretUnavailable("Cannot read the desktop keyring") from None

    def save(self, value: str) -> None:
        if not value.strip() or len(value) <= 4:
            raise ValueError("Incomplete credential")
        try:
            _backend().set_password(self._service, self._account, value)
        except Exception:
            raise SecretUnavailable("Cannot write to the desktop keyring") from None

    def remove(self) -> None:
        try:
            _backend().delete_password(self._service, self._account)
        except Exception:
            raise SecretUnavailable("Cannot confirm key removal") from None

    def masked(self) -> str | None:
        value = self.read()
        return "••••" + value[-4:] if value and len(value) > 4 else None
