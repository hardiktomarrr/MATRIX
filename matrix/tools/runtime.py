"""Single-invocation runtime. Only this service admits and executes typed actions."""

import asyncio
import json
import platform
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, time
from uuid import UUID, uuid4

from matrix.config import write_config
from matrix.core.conversation import STORAGE_ERRORS, Conversation
from matrix.memory.store import Memory
from matrix.platform.metrics import sample
from matrix.providers.base import SECRET_PATTERN
from matrix.tools.contracts import (
    Confirmation,
    Impact,
    Manifest,
    Outcome,
    Parameter,
    Plan,
    Result,
    ToolError,
)
from matrix.tools.desktop import (
    Desktop,
    browser_target,
    installed,
    resolve_app,
    uncertain,
    verified,
)
from matrix.tools.files import Files
from matrix.tools.travel import REDBUS_HOME, bus_trip

LINUX = ("X11", "Wayland", "Unknown")
X11 = ("X11",)
CONFIRM_SECONDS = 45
HISTORY_LIMIT = 100
RETENTION = 30 * 24 * 60 * 60


def manifest(
    name,
    description,
    capability,
    impact,
    handler,
    *,
    params=(),
    platforms=LINUX,
    preconditions="Native adapter available",
    verification="Observed native state",
    timeout=12,
    undo=None,
):
    return Manifest(
        name,
        description,
        params,
        capability,
        impact,
        platforms,
        preconditions,
        timeout,
        verification,
        handler,
        undo,
    )


def registry():
    entries = [
        manifest(
            "policy.prohibited",
            "Prohibited action",
            "policy",
            Impact.PROHIBITED,
            "",
            preconditions="Never executable",
            verification="No side effect",
        ),
        manifest(
            "app.list", "List installed applications", "applications", Impact.READ, "app_list"
        ),
        manifest(
            "app.launch",
            "Launch application",
            "applications",
            Impact.LOCAL,
            "app_launch",
            params=(Parameter("application", maximum=160),),
            verification="New matching window or process; otherwise unverified",
            timeout=16,
        ),
        manifest(
            "window.list", "List windows", "windows", Impact.READ, "window_list", platforms=X11
        ),
        manifest(
            "file.list",
            "List directory contents",
            "files",
            Impact.READ,
            "file_list",
            params=(Parameter("path"),),
            preconditions="Allowed directory, no symbolic links",
        ),
        manifest(
            "file.open",
            "Open directory",
            "files",
            Impact.LOCAL,
            "file_open",
            params=(Parameter("path"),),
            preconditions="Allowed directory, no symbolic links",
            verification="Native open request; unverified without matching window observation",
        ),
        manifest(
            "file.trash",
            "Move item to Trash",
            "files",
            Impact.DESTRUCTIVE,
            "file_trash",
            params=(Parameter("path"),),
            preconditions="Allowed path and private same-filesystem Trash",
            verification="Original path absent and same item in Trash",
            undo="file.restore",
        ),
        manifest(
            "file.restore",
            "Restore last trashed item",
            "files",
            Impact.LOCAL,
            "file_restore",
            preconditions="Matching session Trash item and vacant original destination",
        ),
        manifest(
            "browser.open",
            "Open website",
            "browser",
            Impact.SENSITIVE,
            "browser_open",
            params=(Parameter("url"),),
            verification="Browser handoff; page loading unverified",
        ),
        manifest(
            "browser.search",
            "Search web",
            "browser",
            Impact.SENSITIVE,
            "browser_open",
            params=(Parameter("query"),),
            verification="Browser handoff; page loading unverified",
        ),
        manifest(
            "browser.youtube",
            "Open YouTube",
            "browser",
            Impact.SENSITIVE,
            "browser_open",
            verification="Browser handoff; page loading unverified",
        ),
        manifest(
            "browser.youtube_search",
            "Search YouTube",
            "browser",
            Impact.SENSITIVE,
            "browser_open",
            params=(Parameter("query", maximum=300),),
            verification="Browser handoff; page loading unverified",
        ),
        manifest(
            "browser.redbus",
            "Open redBus",
            "browser",
            Impact.SENSITIVE,
            "browser_open",
            verification="Browser handoff; page loading unverified",
        ),
        manifest(
            "browser.bus_search",
            "Find buses on redBus",
            "browser",
            Impact.SENSITIVE,
            "browser_open",
            params=(
                Parameter("origin", maximum=60),
                Parameter("destination", maximum=80),
                Parameter("when", maximum=40),
            ),
            verification="Browser handoff; page loading unverified",
        ),
        manifest(
            "system.info",
            "Read system information",
            "system",
            Impact.READ,
            "system_info",
        ),
        manifest(
            "memory.forget",
            "Forget saved memory",
            "memory",
            Impact.DESTRUCTIVE,
            "memory_forget",
            params=(Parameter("topic", maximum=100),),
        ),
        manifest(
            "conversation.clear",
            "Start a new conversation",
            "memory",
            Impact.DESTRUCTIVE,
            "conversation_clear",
        ),
        manifest(
            "system.lock",
            "Lock screen",
            "system",
            Impact.DESTRUCTIVE,
            "screen_lock",
            preconditions="Cinnamon native screen lock",
            verification="Cinnamon reports active screensaver",
        ),
        manifest(
            "brightness.set",
            "Set brightness",
            "system",
            Impact.LOCAL,
            "brightness",
            params=(Parameter("percent", "integer", maximum=100),),
        ),
        manifest(
            "history.list",
            "View action history",
            "history",
            Impact.READ,
            "history_list",
            verification="Local history records retrieved",
        ),
        manifest(
            "history.clear",
            "Clear action history",
            "history",
            Impact.DESTRUCTIVE,
            "history_clear",
            verification="History cleared from local storage",
        ),
    ]
    for action in ("focus", "minimize", "maximize", "restore", "snap_left", "snap_right", "close"):
        impact = Impact.SENSITIVE if action == "close" else Impact.LOCAL
        entries.append(
            manifest(
                f"window.{action}",
                f"{action.replace('_', ' ').capitalize()} window",
                "windows",
                impact,
                "window_action",
                params=(Parameter("window"),),
                platforms=X11,
                preconditions="Unambiguous matching window, excluding MATRIX",
            )
        )
    for action in ("play", "pause", "next", "previous", "status"):
        entries.append(
            manifest(
                f"media.{action}",
                f"Media {action}",
                "media",
                Impact.READ if action == "status" else Impact.LOCAL,
                "media",
                preconditions="Exactly one available MPRIS player",
            )
        )
    for action in ("set", "mute", "unmute"):
        entries.append(
            manifest(
                f"volume.{action}",
                f"Volume {action}",
                "audio",
                Impact.LOCAL,
                "volume",
                params=(Parameter("percent", "integer", maximum=100),) if action == "set" else (),
            )
        )
    return {entry.name: entry for entry in entries}


MANIFESTS = registry()
MODEL_TOOLS = frozenset(
    {
        "app.launch",
        "browser.search",
        "browser.open",
        "browser.youtube",
        "browser.youtube_search",
        "file.list",
        "file.open",
        "window.list",
    }
)


@dataclass(frozen=True, slots=True)
class Pending:
    token: Confirmation
    plan_id: UUID
    session_id: UUID


class History:
    """Persist bounded action metadata only. Targets, text and evidence payloads stay in session."""

    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        try:
            import os
            from stat import S_ISREG

            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, encoding="utf-8") as stream:
                if not S_ISREG(os.fstat(fd).st_mode):
                    raise ValueError
                raw = stream.read(65537)
            if len(raw) > 65536:
                raise ValueError
            rows = json.loads(raw)["events"]
            if not isinstance(rows, list):
                raise ValueError
            return [
                r
                for r in rows[-HISTORY_LIMIT:]
                if type(r) is dict
                and set(r)
                == {"time", "id", "tool", "impact", "decision", "confirmation", "outcome"}
                and type(r["time"]) is int
                and int(time()) - RETENTION <= r["time"] <= int(time())
                and r["tool"] in MANIFESTS
                and r["impact"] in Impact._value2member_map_
                and r["decision"] in ("allowed", "confirmation_required", "blocked")
                and r["confirmation"] in ("none", "pending", "approved", "cancelled", "expired")
                and r["outcome"] in ("pending", *(o.value for o in Outcome))
                and type(r["id"]) is str
                and str(UUID(r["id"])) == r["id"]
            ]
        except FileNotFoundError:
            return []
        except (ValueError, TypeError, KeyError, OSError):
            raise ToolError("Action history is unavailable. Check profile permissions.") from None

    def record(self, plan, decision, confirmation, outcome):
        rows = self.load()
        row = {
            "time": int(time()),
            "id": str(plan.id),
            "tool": plan.manifest.name,
            "impact": plan.manifest.impact.value,
            "decision": decision,
            "confirmation": confirmation,
            "outcome": outcome,
        }
        rows = [r for r in rows if r["id"] != row["id"]]
        write_config(self.path, {"events": [*rows, row][-HISTORY_LIMIT:]})

    def clear(self):
        write_config(self.path, {"events": []})


class Runtime:
    def __init__(self, session, path, *, desktop=None, files=None, clock=monotonic):
        self.session = session
        self.desktop = desktop or Desktop(session.capabilities.session)
        self.files = files or Files()
        self.history = History(path)
        self.memory = Memory(path.with_name("primary-memory.sqlite3"))
        self.conversation = Conversation(path.with_name("primary-conversation.sqlite3"))
        self.clock = clock
        self.prepared = None
        self.pending = None
        self.undo = None

    async def prepare(self, name, values, *, proposed=False):
        if self.prepared is not None:
            raise ToolError("Another action is pending.")
        tool = MANIFESTS.get(name)
        if not tool or tool.impact == Impact.PROHIBITED or (proposed and name not in MODEL_TOOLS):
            raise ToolError(
                "That action is prohibited or unavailable. Use a supported desktop command."
            )
        params = tool.validate(values)
        if self.session.capabilities.session.value not in tool.platforms:
            raise ToolError("This action is unavailable on the current desktop session.")
        summary = tool.description
        action = name.partition(".")[2]
        target = None
        if name == "app.launch":
            target = resolve_app(values["application"], await asyncio.to_thread(installed))
            summary += f" — {target.name} ({target.id})"
        elif tool.handler == "window_action":
            target = await self.desktop.find_window(values["window"])
            summary += f" — {target.title or target.wm_class} ({target.id})"
        elif name in ("file.list", "file.open", "file.trash"):
            target = await asyncio.to_thread(
                self.files.prepare, values["path"], directory=name != "file.trash"
            )
            summary += f" — {target.path}"
            if name == "file.trash":
                summary += " (including all contents)" if target.directory else " (file)"
        elif name == "file.restore":
            if self.undo is None:
                raise ToolError("There is no verified deletion to undo in this session.")
            target = self.undo
            summary += f" — {target.original.path}"
        elif name == "browser.bus_search":
            target = bus_trip(**values)
            summary += f" — {target.label}"
        elif name == "browser.redbus":
            target = REDBUS_HOME
            summary += f" — {target}"
        elif tool.capability == "browser":
            target = browser_target(action, values)
            if action == "youtube_search":
                summary += f" for “{values['query']}”"
            else:
                summary += f" — {target}"
        elif tool.capability == "media":
            target = await self.desktop.media_target()
        elif name == "memory.forget":
            try:
                target = await asyncio.to_thread(self.memory.exact, values["topic"])
            except STORAGE_ERRORS:
                raise ToolError("Saved memory could not be read.") from None
            if target is None:
                raise ToolError("No saved memory matches that topic.")
            summary += f" — {target.topic}"
        elif "percent" in values:
            target = values["percent"]
            summary += f" — {target}%"
        if SECRET_PATTERN.search(summary) or not summary.isprintable():
            raise ToolError("The action target contains an unsafe display value.")
        plan = Plan(
            tool,
            params,
            target,
            summary,
            "external" if tool.capability == "browser" else "local",
            proposed=proposed,
        )
        self.prepared = plan
        return plan

    async def request_confirmation(self, plan):
        if self.prepared is not plan or not plan.requires_confirmation or self.pending:
            raise ToolError("No matching confirmation is available.")
        consequence = {
            "file.trash": (
                "The selected item and its contents will be moved to the desktop Trash. "
                "Restore is available if the original location remains free."
            ),
            "window.close": "The application may prompt to save changes or close unsaved work.",
            "system.lock": (
                "The desktop will lock and require your normal Linux credentials to unlock."
            ),
            "browser.open": (
                "The default browser will contact this website; it may use the network."
            ),
            "browser.search": "The default browser will send the search terms to Google.",
            "browser.youtube": "Your default browser will contact YouTube.",
            "browser.youtube_search": "Your default browser will send the search terms to YouTube.",
            "browser.redbus": "Your default browser will contact redBus.",
            "history.clear": "The stored action history will be cleared.",
            "memory.forget": "This saved memory will be deleted.",
            "conversation.clear": "The current transcript and saved conversation will be cleared.",
        }.get(plan.manifest.name, "Review the selected target before allowing this action.")
        edit = ("", "")
        if plan.manifest.name == "browser.youtube_search":
            edit = ("Search YouTube for ", dict(plan.parameters)["query"])
        elif plan.manifest.name == "browser.bus_search":
            edit = ("Find buses from ", plan.target.request)
            consequence = "Your default browser will open the redBus page for this route. "
            if plan.target.day:
                consequence += f"Choose {plan.target.day} on that page. "
            consequence += "MATRIX does not read fares, book or pay."
        token = Confirmation(
            uuid4(), plan.summary, consequence, self.clock() + CONFIRM_SECONDS, *edit
        )
        self.pending = Pending(token, plan.id, self.session.id)
        await self._record(
            plan,
            "confirmation_required",
            "pending",
            "pending",
            required=plan.manifest.name != "history.clear",
        )
        return token

    async def _record(self, plan, decision, confirmation, outcome, *, required=False):
        try:
            work = asyncio.create_task(
                asyncio.to_thread(self.history.record, plan, decision, confirmation, outcome)
            )
            try:
                await asyncio.shield(work)
            except asyncio.CancelledError:
                await work
                raise
        except (ToolError, OSError):
            if required:
                raise ToolError(
                    "Action history could not be saved. The high-impact action was blocked."
                ) from None
            return False
        return True

    async def reject(self, name):
        tool = MANIFESTS.get(name, MANIFESTS["policy.prohibited"])
        plan = Plan(tool, (), None, tool.description)
        await self._record(plan, "blocked", "none", Outcome.BLOCKED.value)
        return plan.id

    async def abandon(self, plan, *, expired=False):
        if self.prepared is plan:
            self.prepared = self.pending = None
            await self._record(
                plan,
                "confirmation_required" if plan.requires_confirmation else "allowed",
                "expired" if expired else "cancelled",
                Outcome.CANCELLED.value,
            )

    async def execute(self, plan, token=None):
        # The identity check prevents forged plans and replay, even with a valid-looking token.
        if self.prepared is not plan:
            return Result(Outcome.BLOCKED, "No matching prepared action.", "Policy blocked.")
        pending = self.pending
        if plan.requires_confirmation and (
            not pending
            or pending.plan_id != plan.id
            or pending.session_id != self.session.id
            or pending.token.id != token
            or self.clock() >= pending.token.expires
        ):
            return Result(
                Outcome.BLOCKED, "A current trusted confirmation is required.", "Policy blocked."
            )
        self.prepared = self.pending = None
        decision = "confirmation_required" if plan.requires_confirmation else "allowed"
        confirmation = "approved" if plan.requires_confirmation else "none"
        try:
            if plan.requires_confirmation:
                await self._record(
                    plan,
                    decision,
                    confirmation,
                    "pending",
                    required=plan.manifest.name != "history.clear",
                )
                if self.clock() >= pending.token.expires:
                    result = Result(
                        Outcome.CANCELLED, "Confirmation expired.", "No action dispatched."
                    )
                    await self._record(plan, decision, "expired", result.status.value)
                    return result
            async with asyncio.timeout(plan.manifest.timeout):
                result = await self._dispatch(plan)
        except asyncio.CancelledError:
            result = Result(
                Outcome.CANCELLED,
                "Action interrupted. A dispatched native request may already have taken effect.",
                "Cancelled; verify any partial effect.",
            )
        except TimeoutError:
            result = uncertain("Action deadline expired.")
        except ToolError as exc:
            result = Result(
                Outcome.UNVERIFIED if "unverified" in str(exc) else Outcome.FAILED,
                str(exc),
                "Adapter reported an error.",
            )
        except OSError:
            result = Result(
                Outcome.UNVERIFIED,
                "Local operation could not be verified. Inspect its target.",
                "Native I/O error.",
            )
        except Exception:
            result = Result(Outcome.UNVERIFIED, "Action could not be verified.", "Adapter failure.")
        if result.undo is not None:
            self.undo = result.undo
        elif plan.manifest.name == "file.restore" and result.status == Outcome.SUCCEEDED:
            self.undo = None
        if plan.manifest.name != "history.clear" or result.status != Outcome.SUCCEEDED:
            try:
                recorded = await self._record(plan, decision, confirmation, result.status.value)
            except asyncio.CancelledError:
                # The shielded record has completed. The native result remains authoritative.
                recorded = True
            if not recorded:
                result = Result(
                    result.status,
                    result.summary + " Action history could not be updated.",
                    result.evidence,
                )
        return result

    async def _atomic_file(self, function, *args):
        # Rename/restore are atomic native operations. Once dispatched, wait for the actual
        # outcome rather than abandoning a worker and reporting a false cancellation.
        work = asyncio.create_task(asyncio.to_thread(function, *args))
        while True:
            try:
                return await asyncio.shield(work)
            except asyncio.CancelledError:
                if work.done():
                    return work.result()

    async def _dispatch(self, plan):
        handler, target = plan.manifest.handler, plan.target
        action = plan.manifest.name.partition(".")[2]
        if handler == "app_list":
            apps = await asyncio.to_thread(installed)
            rows = [
                f"{a.name} ({a.id})"
                for a in sorted(apps.values(), key=lambda a: a.name.casefold())[:100]
            ]
            return verified(
                "\n".join(rows) or "No installed applications found.",
                "Installed desktop entries observed.",
            )
        if handler == "app_launch":
            return await self.desktop.launch(target)
        if handler == "window_list":
            return await self.desktop.list_windows()
        if handler == "window_action":
            return await self.desktop.window_action(action, target)
        if handler == "file_list":
            return await asyncio.to_thread(self.files.listing, target)
        if handler == "file_open":
            await asyncio.to_thread(self.files.check, target)
            await self.desktop.run("gio", "open", str(target.path))
            return uncertain(f"Opened-directory request sent for {target.path}.")
        if handler == "file_trash":
            return await self._atomic_file(self.files.move_to_trash, target)
        if handler == "file_restore":
            return await self._atomic_file(self.files.restore, target)
        if handler == "browser_open":
            url = target.url if action == "bus_search" else target
            await self.desktop.run("gio", "open", url)
            if action == "bus_search":
                summary = "Sent the redBus route to your browser."
                if target.day:
                    summary += f" Choose {target.day} on the page."
                return Result(
                    Outcome.UNVERIFIED,
                    summary,
                    "Browser handoff accepted. Page loading unverified.",
                )
            if action in ("youtube", "youtube_search"):
                summary = "Sent YouTube to your browser."
                if action == "youtube_search":
                    summary = "Sent the YouTube search to your browser. Choose a result to play."
                return Result(
                    Outcome.UNVERIFIED,
                    summary,
                    "Browser handoff accepted. Page loading unverified.",
                )
            return uncertain("Browser request sent.")
        if handler == "media":
            return await self.desktop.media(action, target)
        if handler == "volume":
            return await self.desktop.volume(action, target)
        if handler == "brightness":
            return await self.desktop.brightness(target)
        if handler == "screen_lock":
            return await self.desktop.lock()
        if handler == "system_info":
            metrics = await asyncio.to_thread(sample)
            info = [
                f"{platform.system()} {platform.release()} · {self.session.capabilities.session}"
            ]
            for label, reading in (
                ("CPU", metrics.cpu),
                ("Memory", metrics.ram),
                ("Battery", metrics.battery),
            ):
                if reading is not None:
                    info.append(f"{label} {reading:.0f}%")
            return verified("\n".join(info), "Local system readings observed.")
        if handler == "memory_forget":
            try:
                if await self._atomic_file(self.memory.forget, target):
                    return verified(f"Forgot {target.topic}.", "Saved record deleted.")
            except STORAGE_ERRORS:
                raise ToolError("Saved memory could not be deleted.") from None
            raise ToolError("That memory changed. Ask me to forget it again.")
        if handler == "conversation_clear":
            try:
                await self._atomic_file(self.conversation.clear)
            except STORAGE_ERRORS:
                raise ToolError("Saved conversation could not be cleared.") from None
            return verified("Started a new conversation.", "Saved conversation cleared.")
        if handler == "history_list":
            rows = await asyncio.to_thread(self.history.load)
            from datetime import datetime

            lines = [
                f"{datetime.fromtimestamp(r['time']):%Y-%m-%d %H:%M} · {r['tool']} · "
                f"{r['decision']} / {r['confirmation']} · {r['outcome']} ({r['id'][:8]})"
                for r in reversed(rows)
            ]
            return verified("\n".join(lines) or "No action history.", "Local action history read.")
        if handler == "history_clear":
            await self._atomic_file(self.history.clear)
            return verified("Action history cleared.", "Empty history saved.")
        raise ToolError("Unknown action handler.")
