import asyncio

import httpx

from matrix.core.assistant import Assistant
from matrix.core.events import EventBus
from matrix.core.identity import system_prompt
from matrix.core.intent import Intent, route
from matrix.core.personality import MAX_NOTES, Personality, apply, command
from matrix.providers.registry import Registry


def test_only_explicit_requests_change_the_personality():
    assert command("Be a little funnier.") == ("more", "")
    assert command("Can you be less funny?") == ("less", "")
    assert command("That wasn't funny") == ("less", "")
    assert command("Add to your personality that you call me boss") == ("note", "you call me boss")
    spoken = route("Hey matrix, be serious.", spoken=True)
    assert spoken.intent == Intent.PERSONALITY
    for text in ("Tell me a funny joke", "Why is this so serious?", "Open YouTube"):
        assert command(text) is None


def test_changes_are_bounded_and_survive_a_restart(tmp_path):
    current = Personality()
    for _ in range(9):
        current, _ = apply(current, "more", "")
    assert current.wit == 3
    for n in range(MAX_NOTES + 2):
        current, _ = apply(current, "note", f"preference {n}")
    for n in range(4):
        current, _ = apply(current, "liked", "", f"joke {n} " + "हँसी " * 50)
    assert len(current.notes) == MAX_NOTES and len(current.liked) <= 2
    path = tmp_path / "primary-personality.json"
    current.save(path)
    assert Personality.load(path) == current
    assert apply(current, "reset", "")[0] == Personality()


def test_the_prompt_carries_the_current_tone():
    serious, _ = apply(Personality(), "serious", "")
    assert "do not joke" in system_prompt(style=serious.style)
    assert "quip" in system_prompt(style=Personality().style)


def test_assistant_changes_tone_without_asking_a_model(tmp_path):
    def unexpected(_):
        raise AssertionError("Personality commands must stay local")

    async def run(prompt):
        assistant = Assistant(
            EventBus(lambda: None),
            tmp_path / "primary-ai.json",
            registry=Registry(httpx.MockTransport(unexpected)),
        )
        await assistant.open()
        if prompt:
            assert assistant.submit("chat", prompt=prompt)
            await asyncio.sleep(0)
            await assistant._task
        await assistant.close()
        return assistant

    assert "3 of 3" in asyncio.run(run("Be funnier")).view.answer
    assert asyncio.run(run("")).personality.wit == 3
