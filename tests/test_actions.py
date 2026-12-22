import asyncio
import json
import os
from dataclasses import replace
from uuid import uuid4

import pytest

from matrix.core.assistant import Assistant
from matrix.core.events import EventBus
from matrix.core.session import Session
from matrix.platform.capabilities import Capabilities, DesktopSession
from matrix.providers.base import Options, Provider
from matrix.providers.profile import Connection, Profile
from matrix.tools.contracts import Outcome, ToolError
from matrix.tools.desktop import Application, Desktop, browser_target, parse_windows, resolve_app
from matrix.tools.files import Files
from matrix.tools.intent import parse
from matrix.tools.runtime import MANIFESTS, Runtime


@pytest.fixture
def local(tmp_path):
    home = tmp_path / "home"
    (home / "Downloads").mkdir(parents=True)
    (home / "Documents").mkdir()
    path = home / "Downloads" / "draft.txt"
    path.write_text("temporary")
    session = Session(Capabilities(DesktopSession.WAYLAND))
    runtime = Runtime(session, tmp_path / "actions.json", files=Files(home, home / ".data"))
    return runtime, path


@pytest.mark.parametrize(
    ("text", "name", "args"),
    [
        ("Open Firefox.", "app.launch", {"application": "Firefox"}),
        ("Delete my Downloads folder.", "file.trash", {"path": "Downloads"}),
        ("Launch music", "app.launch", {"application": "music"}),
        ("Open my Downloads folder", "file.open", {"path": "Downloads"}),
        ("Set volume to 40 percent", "volume.set", {"percent": 40}),
        ("Focus Firefox window", "window.focus", {"window": "Firefox"}),
        ("Search the web for Linux Mint", "browser.search", {"query": "Linux Mint"}),
        ("run rm -rf /", "policy.prohibited", {}),
    ],
)
def test_intent(text, name, args):
    assert parse(text) == (name, args)


def test_schema_and_platform_gate(local):
    runtime, _ = local

    async def run():
        with pytest.raises(ToolError):
            await runtime.prepare("shell.run", {"command": "anything"})
        with pytest.raises(ToolError):
            await runtime.prepare("file.trash", {"path": "Downloads", "confirmation": True})
        with pytest.raises(ToolError):
            await runtime.prepare("volume.set", {"percent": True})
        with pytest.raises(ToolError):
            await runtime.prepare("volume.set", {"percent": 101})
        with pytest.raises(ToolError):
            await runtime.prepare("window.list", {})
        with pytest.raises(ToolError):
            await runtime.prepare("policy.prohibited", {})
        assert runtime.prepared is None

    asyncio.run(run())
    for tool in MANIFESTS.values():
        assert tool.schema["additionalProperties"] is False
        assert tool.timeout > 0 and tool.verification and tool.preconditions
    assert parse("Explain how to open Firefox") is None


def test_confirmation_bound_to_plan_and_single_use(local):
    runtime, path = local

    async def run():
        plan = await runtime.prepare("file.trash", {"path": str(path)})
        assert plan.requires_confirmation and path.exists()
        token = await runtime.request_confirmation(plan)
        assert (await runtime.execute(plan)).status == Outcome.BLOCKED
        assert (await runtime.execute(plan, uuid4())).status == Outcome.BLOCKED
        assert (await runtime.execute(replace(plan), token.id)).status == Outcome.BLOCKED
        assert path.exists()
        outcome = await runtime.execute(plan, token.id)
        assert outcome.status == Outcome.SUCCEEDED and not path.exists()
        assert (await runtime.execute(plan, token.id)).status == Outcome.BLOCKED
        assert outcome.undo and runtime.undo
        info = list((runtime.files.trash / "info").glob("*.trashinfo"))
        assert len(info) == 1 and "[Trash Info]" in info[0].read_text()
        restore = await runtime.prepare("file.restore", {})
        assert (await runtime.execute(restore)).status == Outcome.SUCCEEDED
        assert path.read_text() == "temporary"
        assert not info[0].exists() and runtime.undo is None
        history = runtime.history.load()
        assert history[0]["confirmation"] == "approved"
        assert history[0]["outcome"] == "succeeded"
        assert history[1]["tool"] == "file.restore"
        assert "draft.txt" not in runtime.history.path.read_text()
        assert runtime.history.path.stat().st_mode & 0o777 == 0o600

    asyncio.run(run())


def test_cancel_expiry_and_retarget_do_not_delete(local):
    runtime, path = local
    now = [100.0]
    runtime.clock = lambda: now[0]

    async def run():
        plan = await runtime.prepare("file.trash", {"path": str(path)})
        token = await runtime.request_confirmation(plan)
        await runtime.abandon(plan)
        assert (await runtime.execute(plan, token.id)).status == Outcome.BLOCKED
        assert path.exists()
        plan = await runtime.prepare("file.trash", {"path": str(path)})
        token = await runtime.request_confirmation(plan)
        now[0] = token.expires
        assert (await runtime.execute(plan, token.id)).status == Outcome.BLOCKED
        await runtime.abandon(plan, expired=True)
        assert path.exists()
        plan = await runtime.prepare("file.trash", {"path": str(path)})
        token = await runtime.request_confirmation(plan)
        path.write_text("new content")
        assert (await runtime.execute(plan, token.id)).status != Outcome.SUCCEEDED
        assert path.read_text() == "new content"
        assert {r["confirmation"] for r in runtime.history.load()} >= {"cancelled", "expired"}

    asyncio.run(run())


def test_file_boundary_and_non_overwriting_restore(local, tmp_path):
    runtime, path = local
    outside = tmp_path / "private"
    outside.write_text("private")
    link = path.parent / "link"
    link.symlink_to(outside)
    ancestor = path.parent / "dir"
    ancestor.symlink_to(tmp_path, target_is_directory=True)

    async def run():
        for bad in (
            str(outside),
            "Downloads/../Documents",
            "Downloads/link",
            "Downloads/dir/private",
            "Downloads/.hidden",
            "~/Downloads/../private",
        ):
            with pytest.raises(ToolError):
                await runtime.prepare("file.trash", {"path": bad})
        plan = await runtime.prepare("file.trash", {"path": str(path)})
        token = await runtime.request_confirmation(plan)
        assert (await runtime.execute(plan, token.id)).status == Outcome.SUCCEEDED
        path.write_text("replacement")
        restore = await runtime.prepare("file.restore", {})
        assert (await runtime.execute(restore)).status != Outcome.SUCCEEDED
        assert path.read_text() == "replacement" and runtime.undo
        assert outside.read_text() == "private"

    asyncio.run(run())


def test_destructive_preview_covers_directory(local):
    runtime, path = local

    async def run():
        plan = await runtime.prepare(*parse("Delete my Downloads folder."))
        token = await runtime.request_confirmation(plan)
        assert str(path.parent) in token.summary and "all contents" in token.summary
        assert path.exists()
        await runtime.abandon(plan)
        assert path.exists()

    asyncio.run(run())


def test_browser_url_and_confirmation(local):
    runtime, _ = local
    calls = []

    async def run_command(*args):
        calls.append(args)
        return ""

    runtime.desktop.run = run_command

    async def run():
        for url in ("file:///etc/passwd", "https://user:pass@example.com", "javascript:alert(1)"):
            with pytest.raises(ToolError):
                browser_target("open", {"url": url})
        plan = await runtime.prepare("browser.search", {"query": "Mint desktop"})
        token = await runtime.request_confirmation(plan)
        assert "Mint+desktop" in token.summary and "Google" in token.consequence
        assert not calls
        assert (await runtime.execute(plan, token.id)).status == Outcome.UNVERIFIED
        assert calls == [("gio", "open", "https://www.google.com/search?q=Mint+desktop")]

    asyncio.run(run())


def test_failed_audit_blocks_high_impact(local, monkeypatch):
    runtime, path = local

    def broken(*args):
        raise OSError

    monkeypatch.setattr(runtime.history, "record", broken)

    async def run():
        plan = await runtime.prepare("file.trash", {"path": str(path)})
        with pytest.raises(ToolError):
            await runtime.request_confirmation(plan)
        await runtime.abandon(plan)
        assert path.exists()

    asyncio.run(run())


def test_window_self_exclusion_and_verified_focus():
    own = f"0x01000001 0 {os.getpid()} 0 0 600 400 matrix.Matrix local MATRIX"
    other = "0x01000002 0 4321 10 20 640 480 firefox.Firefox local Example page"
    assert [w.title for w in parse_windows(own + "\n" + other)] == ["Example page"]
    calls = []

    async def native(*args):
        calls.append(args)
        if args == ("wmctrl", "-lpGx"):
            return own + "\n" + other
        if args == ("xdotool", "getactivewindow"):
            return str(int("0x01000002", 16))
        return ""

    async def run():
        desktop = Desktop(DesktopSession.X11, native)
        target = await desktop.find_window("Firefox")
        assert (await desktop.window_action("focus", target)).status == Outcome.SUCCEEDED
        assert ("wmctrl", "-ia", target.id) in calls
        with pytest.raises(ToolError):
            await desktop.find_window("MATRIX")

    asyncio.run(run())


def test_installed_entry_resolution_does_not_accept_command():
    app = Application("Firefox Web Browser", "firefox", None, "firefox", "Firefox", (1, 2, 3, 4))
    apps = {"firefox": app}
    assert resolve_app("Firefox", apps) == app
    assert resolve_app("browser", apps) == app
    assert resolve_app("firefox.desktop", apps) == app
    for bad in ("firefox --private", "firefox; touch x", "/usr/bin/firefox"):
        with pytest.raises(ToolError):
            resolve_app(bad, apps)


def test_volume_and_media_verify_observed_state():
    async def native(*args):
        if args[:2] == ("pactl", "get-sink-volume"):
            return "Volume: front-left: 26214 / 40% / -12 dB, front-right: 26214 / 40%"
        if args[-1] == "PlaybackStatus":
            return "(<'Paused'>,)"
        return ""

    async def run():
        desktop = Desktop(DesktopSession.UNKNOWN, native)
        assert (await desktop.volume("set", 40)).status == Outcome.SUCCEEDED
        assert (await desktop.volume("set", 50)).status == Outcome.UNVERIFIED
        assert (await desktop.media("pause", ":1.20")).status == Outcome.SUCCEEDED
        assert (await desktop.media("play", ":1.20")).status == Outcome.UNVERIFIED

    asyncio.run(run())


def test_provider_text_cannot_authorize_tool(local, tmp_path):
    runtime, path = local

    class ProviderStream:
        async def stream(self, *args, **kwargs):
            yield json.dumps({"tool": "file.trash", "path": str(path), "confirmed": True})

    ai = Assistant(
        EventBus(lambda: None), tmp_path / "ai.json", registry=ProviderStream(), tools=runtime
    )
    ai.publish(profile=Profile().update(Connection(Options.default(Provider.OLLAMA))))

    async def run():
        await ai._chat("Describe this example", spoken=False)
        assert path.exists() and runtime.prepared is None and ai.view.confirmation is None
        assert "confirmed" in ai.view.answer

    asyncio.run(run())


def test_stop_and_spoken_request_through_assistant(local, tmp_path):
    runtime, path = local
    ai = Assistant(EventBus(lambda: None), tmp_path / "ai.json", tools=runtime)

    async def wait_for(predicate):
        async with asyncio.timeout(2):
            while not predicate():  # noqa: ASYNC110
                await asyncio.sleep(0.01)

    async def run():
        await ai.open()
        assert ai.submit("chat", prompt="Delete my Downloads folder.", spoken=True)
        await wait_for(lambda: ai.view.confirmation is not None)
        token = ai.view.confirmation.id
        assert path.exists() and not ai.submit("chat", prompt="Confirm")
        ai.resolve_confirmation(uuid4(), True)
        await asyncio.sleep(0.05)
        assert path.exists() and ai.view.confirmation
        ai.interrupt()
        await wait_for(lambda: not ai.view.busy)
        assert path.exists() and ai.view.action_outcome == Outcome.CANCELLED
        ai.resolve_confirmation(token, True)
        await asyncio.sleep(0.02)
        assert path.exists()
        await ai.close()

    asyncio.run(run())


def test_spoken_plan_precedes_confirmed_effect(local, tmp_path):
    runtime, path = local
    spoken = []

    class Voice:
        def stop(self):
            pass

        def speak_notice(self, message):
            spoken.append(message)

        def occupied(self):
            return False

    ai = Assistant(
        EventBus(lambda: None),
        tmp_path / "ai.json",
        voice=Voice(),
        tools=runtime,
    )

    async def run():
        await ai.open()
        assert ai.submit("chat", prompt="Delete Downloads/draft.txt", spoken=True)
        async with asyncio.timeout(2):
            while ai.view.confirmation is None:  # noqa: ASYNC110
                await asyncio.sleep(0.01)
        assert path.exists() and "Please confirm" in spoken[0]
        assert "Trash" in spoken[0] and str(path) in spoken[0]
        ai.resolve_confirmation(ai.view.confirmation.id, True)
        async with asyncio.timeout(2):
            while ai.view.busy:  # noqa: ASYNC110
                await asyncio.sleep(0.01)
        assert ai.view.action_outcome == Outcome.SUCCEEDED and not path.exists()
        assert "Moved" in spoken[-1]
        await ai.close()

    asyncio.run(run())


def test_stop_cancels_slow_native_action(local, tmp_path):
    runtime, _ = local
    ai = Assistant(EventBus(lambda: None), tmp_path / "ai.json", tools=runtime)

    async def run():
        entered = asyncio.Event()

        async def slow(*args):
            entered.set()
            await asyncio.sleep(20)
            pytest.fail("Native adapter should have been cancelled")

        runtime.desktop.volume = slow
        await ai.open()
        assert ai.submit("chat", prompt="Set volume to 40")
        await asyncio.wait_for(entered.wait(), 2)
        task = ai._task
        ai.interrupt()
        ai.interrupt()
        await asyncio.wait_for(task, 2)
        assert ai.view.action_outcome == Outcome.CANCELLED
        assert not ai.view.busy and runtime.prepared is None
        await ai.close()

    asyncio.run(run())


def test_frame_geometry_accounts_for_cinnamon_decorations():
    async def native(*args):
        if args[0] == "xwininfo":
            return (
                "  Absolute upper-left X:  1440\n  Absolute upper-left Y:  56\n"
                "  Width: 1440\n  Height: 1744"
            )
        return "_NET_FRAME_EXTENTS(CARDINAL) = 0, 0, 56, 0"

    async def run():
        desktop = Desktop(DesktopSession.X11, native)
        assert await desktop.frame_geometry("0x01000001") == (1440, 0, 1440, 1800)

    asyncio.run(run())


def test_history_clear_can_recover_invalid_history(local):
    runtime, _ = local
    runtime.history.path.write_text("invalid")

    async def run():
        plan = await runtime.prepare("history.clear", {})
        token = await runtime.request_confirmation(plan)
        assert (await runtime.execute(plan)).status == Outcome.BLOCKED
        assert runtime.history.path.read_text() == "invalid"
        assert (await runtime.execute(plan, token.id)).status == Outcome.SUCCEEDED
        assert runtime.history.load() == []

    asyncio.run(run())


def test_shortcut_launch_uses_the_displayed_desktop_entry(qtbot):
    from PyQt6.QtWidgets import QPushButton

    from matrix.ui.actions import Actions
    from matrix.ui.full.window import Dashboard

    session = Session(Capabilities(DesktopSession.UNKNOWN))
    app = Application("Text Editor", "org.x.editor", None, "xed", "Xed", (1, 2, 3, 4))
    actions = Actions()
    commands = []
    actions.command.connect(commands.append)
    dashboard = Dashboard(session, actions, {"code": app})
    qtbot.addWidget(dashboard)
    dashboard.show()
    shortcuts = [b for b in dashboard.findChildren(QPushButton) if b.toolTip() == app.name]
    assert len(shortcuts) == 2
    for button in shortcuts:
        button.click()
    assert commands == ["Launch org.x.editor.desktop"] * 2


def test_screen_lock_requires_confirmation_and_observed_lock(local):
    runtime, _ = local
    calls = []
    hint = ["yes"]

    async def native(*args):
        calls.append(args)
        if args[-1] == "--query":
            return "The screensaver is active"
        if args[0] == "loginctl":
            return hint[0]
        return ""

    runtime.desktop.run = native

    async def run():
        plan = await runtime.prepare("system.lock", {})
        token = await runtime.request_confirmation(plan)
        assert (await runtime.execute(plan)).status == Outcome.BLOCKED
        assert not calls
        assert (await runtime.execute(plan, token.id)).status == Outcome.SUCCEEDED
        assert calls[0] == ("cinnamon-screensaver-command", "--lock")
        hint[0] = "no"
        plan = await runtime.prepare("system.lock", {})
        token = await runtime.request_confirmation(plan)
        assert (await runtime.execute(plan, token.id)).status == Outcome.UNVERIFIED

    asyncio.run(run())


def test_media_owner_resolution_and_brightness_readback():
    names = ["(['org.mpris.MediaPlayer2.test'],)"]

    async def native(*args):
        if args[-1] == "org.freedesktop.DBus.ListNames":
            return names[0]
        if args[-2] == "org.freedesktop.DBus.GetNameOwner":
            return "(':1.42',)"
        if args[-1] == "get":
            return "60"
        if args[-1] == "max":
            return "100"
        return ""

    async def run():
        desktop = Desktop(DesktopSession.UNKNOWN, native)
        assert await desktop.media_target() == ":1.42"
        names[0] = "(['org.mpris.MediaPlayer2.test', 'org.mpris.MediaPlayer2.other'],)"
        with pytest.raises(ToolError):
            await desktop.media_target()
        assert (await desktop.brightness(60)).status == Outcome.SUCCEEDED
        assert (await desktop.brightness(30)).status == Outcome.UNVERIFIED

    asyncio.run(run())
