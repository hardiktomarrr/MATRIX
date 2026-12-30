import asyncio
from dataclasses import replace

import pytest

from matrix.config import write_config
from matrix.core.assistant import Assistant
from matrix.core.conversation import Conversation
from matrix.core.events import EventBus
from matrix.core.session import Session
from matrix.platform.capabilities import Capabilities, DesktopSession
from matrix.providers.base import Options, Provider
from matrix.providers.profile import Connection, Profile
from matrix.tools.contracts import Outcome, ToolError
from matrix.tools.desktop import Application, verified
from matrix.tools.runtime import Runtime


class LocalModel:
    def __init__(self, reply):
        self.reply = reply
        self.requests = []

    async def stream(self, request, key, *, cloud):
        self.requests.append(request)
        yield self.reply(request)


def make_assistant(path, *, model=None, tools=None):
    return Assistant(EventBus(lambda: None), path / "primary-ai.json", registry=model, tools=tools)


async def send(assistant, prompt, *, confirm=None, spoken=False):
    assert assistant.submit("chat", prompt=prompt, spoken=spoken)
    async with asyncio.timeout(3):
        while assistant.occupied():  # noqa: ASYNC110
            if confirm is not None and assistant.view.confirmation:
                assistant.resolve_confirmation(assistant.view.confirmation.id, confirm)
                confirm = None
            await asyncio.sleep(0.01)
    return assistant.view.answer


def test_local_identity_and_explicit_memory_survive_restart(tmp_path):
    def forbidden(_):
        pytest.fail("Identity and saved facts can be answered offline")

    async def run():
        ai = make_assistant(tmp_path, model=LocalModel(forbidden))
        await ai.open()
        assert (await send(ai, "Hello Matrix!")).startswith("Hey Hardik!")
        assert "Hardik Tomar, my owner" in await send(ai, "Who am I?")
        assert "M.A.T.R.I.X., Hardik Tomar's personal" in await send(ai, "Who are you?")
        assert "I’ll remember" in await send(
            ai, "Remember that DeTix is my blockchain ticket-booking project."
        )
        await ai.close()
        restarted = make_assistant(tmp_path, model=LocalModel(forbidden))
        await restarted.open()
        assert "Hardik Tomar" in await send(restarted, "Who am I?")
        assert "blockchain ticket-booking project" in await send(restarted, "What is DeTix?")
        assert not (tmp_path / "primary-conversation.sqlite3").exists()
        assert restarted.memory.path.stat().st_mode & 0o777 == 0o600
        await restarted.close()

    asyncio.run(run())


def test_context_restoration_and_destination_isolation(tmp_path):
    path = tmp_path / "primary-ai.json"
    opt = Options.default(Provider.OLLAMA)
    Profile().update(Connection(opt)).save(path)
    write_config(tmp_path / "primary-owner.json", {"full_name": "Hardik Tomar", "given_name": "HT"})

    def java(request):
        assert "Hardik Tomar" in request.system and "HT" in request.system
        if request.prompt == "Give me an example.":
            assert request.dialogue()[-3] == {"role": "user", "content": "Explain Java functions."}
            return "static int twice(int n) { return n * 2; }"
        return "Java methods have a name, a return type, and optionally parameters."

    model = LocalModel(java)

    async def run():
        ai = make_assistant(tmp_path, model=model)
        await ai.open()
        assert ai.submit("memory", True)
        async with asyncio.timeout(3):
            while ai.occupied():  # noqa: ASYNC110
                await asyncio.sleep(0.01)
        assert "Java methods" in await send(ai, "What is Java?")
        await send(ai, "Explain Java functions.")
        await send(ai, "What is a kelp forest?")
        assert not model.requests[-1].history
        await send(ai, "Explain Java functions.")
        await ai.close()
        restarted = make_assistant(tmp_path, model=model)
        await restarted.open()
        assert "Explain Java functions." in restarted.view.transcript
        assert "static int twice" in await send(restarted, "Give me an example.", spoken=True)
        assert not restarted.conversation.context("gemini ", "Java", follow=True)[0]
        await restarted.close()

    asyncio.run(run())


def test_context_compacts_old_turns_and_stays_within_budget(tmp_path):
    chat = Conversation(tmp_path / "conversation.sqlite3")
    chat.enabled = True
    chat.append("local", "Original Java interfaces question", "An interface defines a contract.")
    for index in range(9):
        chat.append("local", f"Java topic {index}", "Example " * 400)
    restored = Conversation(chat.path)
    restored.restore()
    messages, summaries = restored.context("local", "Original Java interfaces")
    assert sum(len(part) for pair in messages for part in pair) <= 6000
    _, original = restored.context("local", "Original interfaces")
    assert original == (("Original Java interfaces question", "An interface defines a contract."),)
    assert all(len(reply) <= 481 for _, reply in summaries)
    assert restored.context("local", "Where are glaciers?") == ((), ())


def desktop(tmp_path):
    session = Session(Capabilities(DesktopSession.X11, window_control=True))
    return Runtime(session, tmp_path / "primary-actions.json")


@pytest.mark.parametrize("succeeds", [True, False])
def test_chrome_routes_through_desktop_and_reports_observed_result(tmp_path, monkeypatch, succeeds):
    runtime = desktop(tmp_path)
    chrome = Application(
        "Google Chrome",
        "google-chrome",
        tmp_path / "chrome.desktop",
        "chrome",
        "google-chrome",
        (0, 0, 0, 0),
    )
    monkeypatch.setattr("matrix.tools.runtime.installed", lambda: {chrome.id: chrome})
    launches = []

    async def launch(app):
        launches.append(app)
        if not succeeds:
            raise ToolError("gio could not complete the request.")
        return verified(f"Opened {app.name}.", "New matching window observed.")

    monkeypatch.setattr(runtime.desktop, "launch", launch)
    model = LocalModel(lambda request: "Use the applications menu to open Chrome.")

    async def run():
        ai = make_assistant(tmp_path, model=model, tools=runtime)
        ai.publish(profile=Profile().update(Connection(Options.default(Provider.OLLAMA))))
        ai.view.profile.save(ai.path)
        await ai.open()
        assert "applications menu" in await send(ai, "How do I open Chrome?")
        assert not launches
        assert await send(ai, "Open Chrome.") == (
            "Opened Google Chrome." if succeeds else "gio could not complete the request."
        )
        assert ai.view.action_outcome == (Outcome.SUCCEEDED if succeeds else Outcome.FAILED)
        assert launches == [chrome]
        assert len(model.requests) == 1
        await ai.close()

    asyncio.run(run())


def test_model_proposal_requires_confirmation_and_unregistered_tool_is_ignored(tmp_path):
    runtime = desktop(tmp_path)
    replies = iter(
        (
            '{"tool":"browser.search","arguments":{"query":"Java docs"}}',
            '{"tool":"file.trash","arguments":{"path":"Downloads"}}',
            "Which document should I show?",
        )
    )
    model = LocalModel(lambda _: next(replies))
    ai = make_assistant(tmp_path, model=model, tools=runtime)
    Profile().update(Connection(Options.default(Provider.OLLAMA))).save(ai.path)

    async def run():
        await ai.open()
        assert "cancelled" in await send(ai, "Look up Java docs.", confirm=False)
        assert ai.view.action_outcome == Outcome.CANCELLED
        assert "Which document" in await send(ai, "Pull up my document.")
        assert "Classify the current user message" in model.requests[0].system
        assert runtime.prepared is None
        await ai.close()

    asyncio.run(run())


def test_memory_updates_and_deletes_only_after_exact_confirmation(tmp_path):
    runtime = desktop(tmp_path)

    async def run():
        ai = make_assistant(tmp_path, tools=runtime)
        await ai.open()
        await send(ai, "Remember editor: Vim.")
        await send(ai, "Remember editor: VS Code.")
        before = ai.memory.exact("EDITOR")
        assert before.value == "editor: VS Code"
        assert len(ai.memory.recent()) == 1
        assert "cancelled" in await send(ai, "Forget editor", confirm=False)
        assert ai.memory.exact("editor") == before
        ai.memory.save(replace(before, value="editor: Zed"))
        assert not ai.memory.forget(before)
        assert "Forgot editor" in await send(ai, "Forget editor", confirm=True)
        assert ai.memory.exact("editor") is None
        assert "Started a new conversation" in await send(ai, "New conversation", confirm=True)
        assert not ai.view.transcript
        await ai.close()

    asyncio.run(run())
