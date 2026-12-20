"""Bound interactive Secret Service calls without putting keys in process arguments."""

import asyncio
import sys
from typing import Literal

from matrix.providers.base import Options, Provider
from matrix.security.keyring import SecretStore, SecretUnavailable


async def access(
    options: Options, action: Literal["read", "save", "remove"], value: str = ""
) -> str | None:
    if options.local:
        raise ValueError
    process = None
    try:
        async with asyncio.timeout(20):
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-m",
                "matrix.security.vault",
                action,
                options.provider.value,
                options.base_url,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            output, _ = await process.communicate(value.encode("ascii"))
            if process.returncode == 0:
                return output.decode("ascii") or None
    except (TimeoutError, OSError, UnicodeError):
        pass
    finally:
        if process and process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
    raise SecretUnavailable("Check or unlock Secret Service")


def _worker():
    operation, provider, url = sys.argv[1:]
    store = SecretStore(Provider(provider), url)
    if operation == "save":
        data = sys.stdin.buffer.read(513).decode("ascii")
        store.save(data)
        if store.read() != data:
            return 1
    elif operation == "remove":
        if store.read() is not None:
            store.remove()
        if store.read() is not None:
            return 1
    elif operation == "read":
        value = store.read()
        if value:
            sys.stdout.buffer.write(value.encode("ascii"))
    else:
        return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(_worker())
    except Exception:
        raise SystemExit(1) from None
