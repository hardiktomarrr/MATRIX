"""Route explicit local requests before consulting a text model."""

import json
import re
from dataclasses import dataclass
from enum import StrEnum

from matrix.core import personality
from matrix.core.conversation import FOLLOW_UP
from matrix.memory.topics import terms
from matrix.tools.contracts import ToolError
from matrix.tools.intent import parse
from matrix.tools.runtime import MANIFESTS, MODEL_TOOLS


class Intent(StrEnum):
    GREETING = "greeting"
    IDENTITY = "identity"
    PERSONALITY = "personality"
    GENERAL_CONVERSATION = "general_conversation"
    QUESTION = "question"
    KNOWLEDGE_REQUEST = "knowledge_request"
    WEB_SEARCH = "web_search"
    APPLICATION_LAUNCH = "application_launch"
    DESKTOP_COMMAND = "desktop_command"
    FILE_OPERATION = "file_operation"
    MEMORY_SAVE = "memory_save"
    MEMORY_RETRIEVAL = "memory_retrieval"
    FOLLOW_UP = "follow_up"
    SYSTEM_INFORMATION = "system_information"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Route:
    intent: Intent
    value: str = ""
    command: tuple[str, dict] | None = None


GREETING = re.compile(
    r"(?:hi|hey|hello|good (?:morning|afternoon|evening))(?:,?\s+m\.?a\.?t\.?r\.?i\.?x\.?)?",
    re.I,
)
SPOKEN_ADDRESS = re.compile(
    r"^(?:(?:hey|hi|hello|ok(?:ay)?|a)[\s,-]+)?matrix\b[\s,.!?;:-]+",
    re.I,
)
DEFINITION = re.compile(r"(?:(?:what|who) (?:is|are)|tell me about) (.+)", re.I)
MODEL_CANDIDATE = re.compile(
    r"^(?:(?:please|(?:can|could|would|will) you)\s+)?"
    r"(?:pull up|bring up|fire up|take me to|look up|find online|show me (?:the files|"
    r"my open windows)|would you mind)\b",
    re.I,
)
SELECT_TOOL = (
    "Classify the current user message for desktop execution. If it requests an action now "
    "and one listed tool fits, return only a JSON object with keys tool and arguments. "
    "Use targets stated by the user or unambiguously identified by the conversation. "
    'For questions, unclear targets, or other actions, return {"tool": null, "arguments": {}}. '
    "The user must confirm any proposal in the desktop app. Available tools: "
    + json.dumps({name: MANIFESTS[name].schema for name in sorted(MODEL_TOOLS)})
)


def model_command(text):
    try:
        choice = json.loads(text)
        if type(choice) is not dict or set(choice) != {"tool", "arguments"}:
            return None
        name, args = choice["tool"], choice["arguments"]
        if not isinstance(name, str) or name not in MODEL_TOOLS:
            return None
        MANIFESTS[name].validate(args)
    except (ValueError, ToolError, RecursionError):
        return None
    return name, args


def route(prompt, *, follow=False, spoken=False):
    text = prompt.strip().rstrip(".!?").strip()
    if GREETING.fullmatch(text):
        return Route(Intent.GREETING)
    # A manually started capture or wake follow-up can include the address again.
    # Keep the full recognition result in the transcript.
    if spoken:
        prompt = SPOKEN_ADDRESS.sub("", prompt.lstrip(), count=1)
        text = prompt.rstrip(".!?").strip()
    lower = text.casefold()
    if personality.command(text):
        return Route(Intent.PERSONALITY, text)
    if lower in {"who am i", "what is my name", "who is your owner", "who do you belong to"}:
        return Route(Intent.IDENTITY, "owner")
    if lower in {"who are you", "what are you", "what is your name", "introduce yourself"}:
        return Route(Intent.IDENTITY, "assistant")
    if match := re.fullmatch(r"(?:please )?remember (?:that )?(.+)", text, re.I):
        if not prompt.rstrip().endswith("?"):
            return Route(Intent.MEMORY_SAVE, match[1])
    if lower in {"what do you remember", "list memories", "what have you remembered"}:
        return Route(Intent.MEMORY_RETRIEVAL)
    if lower in {"what apps do i use most", "frequently used applications", "my most used apps"}:
        return Route(Intent.MEMORY_RETRIEVAL, "applications")
    if match := re.fullmatch(r"(?:what do you remember about|recall) (.+)", text, re.I):
        return Route(Intent.MEMORY_RETRIEVAL, match[1])
    if match := re.fullmatch(
        r"(?:please )?(?:forget|delete memory for) (?:that )?(.+)", text, re.I
    ):
        if not prompt.rstrip().endswith("?"):
            return Route(Intent.DESKTOP_COMMAND, command=("memory.forget", {"topic": match[1]}))
    if lower in {"new conversation", "start a new conversation", "clear conversation history"}:
        if not prompt.rstrip().endswith("?"):
            return Route(Intent.DESKTOP_COMMAND, command=("conversation.clear", {}))
    if lower in {"system info", "system information", "show system information", "system status"}:
        return Route(Intent.SYSTEM_INFORMATION, command=("system.info", {}))
    if command := parse(prompt):
        tool = command[0]
        intent = {
            "app.launch": Intent.APPLICATION_LAUNCH,
            "browser.search": Intent.WEB_SEARCH,
            "browser.youtube_search": Intent.WEB_SEARCH,
            "browser.bus_search": Intent.WEB_SEARCH,
        }.get(tool, Intent.FILE_OPERATION if tool.startswith("file.") else Intent.DESKTOP_COMMAND)
        return Route(intent, command=command)
    if FOLLOW_UP.match(text):
        return Route(Intent.FOLLOW_UP)
    if match := DEFINITION.fullmatch(text):
        return Route(Intent.KNOWLEDGE_REQUEST, match[1])
    if re.match(r"(?:explain|describe|define|teach me)\b", lower):
        return Route(Intent.KNOWLEDGE_REQUEST)
    if MODEL_CANDIDATE.match(text):
        return Route(Intent.UNKNOWN)
    if follow and len(terms(text)) <= 1:
        return Route(Intent.FOLLOW_UP)
    if prompt.rstrip().endswith("?") or re.match(r"(?:how|why|when|where|can|could)\b", lower):
        return Route(Intent.QUESTION)
    return Route(Intent.GENERAL_CONVERSATION)
