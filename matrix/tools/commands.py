"""Bounded native program invocation. Callers supply only fixed executables and argv."""

import asyncio
import os
from pathlib import Path

from matrix.tools.contracts import ToolError

PROGRAMS = frozenset(
    {
        "gio",
        "wmctrl",
        "xdotool",
        "xprop",
        "xwininfo",
        "gdbus",
        "pactl",
        "brightnessctl",
        "cinnamon-screensaver-command",
        "loginctl",
    }
)


async def command(program, *args, deadline=3):
    if program not in PROGRAMS:
        raise ToolError("Native command is not registered.")
    executable = Path("/usr/bin") / program
    if not executable.is_file():
        raise ToolError(f"{program} is unavailable. Check the desktop dependencies.")
    proc = None
    try:
        async with asyncio.timeout(deadline):
            detached = program == "gio" and args[0] in ("open", "launch")
            proc = await asyncio.create_subprocess_exec(
                str(executable),
                *args,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL if detached else asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env={**os.environ, "LC_ALL": "C.UTF-8"},
            )
            data = bytearray()
            while proc.stdout and (chunk := await proc.stdout.read(8192)):
                data.extend(chunk)
                if len(data) > 131072:
                    raise ToolError("Desktop response exceeded its size limit.")
            if await proc.wait() != 0:
                raise ToolError(f"{program} could not complete the request.")
            return data.decode("utf-8", errors="replace").strip()
    except TimeoutError:
        raise ToolError(f"{program} timed out. Outcome unverified.") from None
    except OSError:
        raise ToolError(f"{program} could not start.") from None
    finally:
        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
