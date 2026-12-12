"""The pydantic-ai backend, on pydantic-ai's offline models."""

from __future__ import annotations

import os
import sys
from typing import Any

import pytest
from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.tools import Tool

from agent_commons import (
    BackendUnavailable,
    Capability,
    Message,
    SpecError,
    agent_from,
    backend,
    parse_spec,
)
from agent_commons.backends.pydantic_ai_backend import (
    CONVERSATION_NOTE,
    OPENING,
    PydanticAIBackend,
    actions_of,
    history,
    spec_dict,
)

SKEPTIC = parse_spec(
    {
        "name": "skeptic",
        "model": "test",
        "instructions": "Doubt everything.",
        "description": "d",
        "model_settings": {"max_tokens": 64},
    }
)
# With an MCP server, which pydantic-ai connects to on the first run; built here, never run.
WITH_MCP = parse_spec(
    {
        "name": "skeptic",
        "model": "test",
        "instructions": "Doubt everything.",
        "description": "d",
        "model_settings": {"max_tokens": 64},
        "capabilities": [{"MCP": {"url": "https://example.invalid/mcp", "id": "x"}}],
    }
)
CONVERSATION = [
    Message("host", "Begin."),
    Message("poet", "Hello, moss."),
    Message("skeptic", "Source?"),
    Message("poet", "The dew."),
]


class Seen:
    """A FunctionModel that records what it was sent and answers with a fixed text."""

    def __init__(self, reply: str = "Noted.") -> None:
        self.reply = reply
        self.messages: list[ModelMessage] = []
        self.info: AgentInfo | None = None

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        """Remember the request and reply."""
        self.messages = messages
        self.info = info
        return ModelResponse(parts=[TextPart(self.reply)])

    def model(self) -> FunctionModel:
        """This, as a pydantic-ai model."""
        return FunctionModel(self, model_name="seen")


def test_the_backend_is_installed_and_is_the_default() -> None:
    assert backend("pydantic-ai").name == "pydantic-ai"
    assert parse_spec({"name": "a", "instructions": "x"}).backend == "pydantic-ai"


def test_spec_dict_carries_the_spec_and_the_granted_tools() -> None:
    data = spec_dict(
        WITH_MCP, [Capability("MCP", {"url": "https://example.invalid/pod", "id": "pod"})]
    )
    assert data["name"] == "skeptic"
    assert data["model"] == "test"
    assert data["description"] == "d"
    assert data["instructions"] == [CONVERSATION_NOTE.format(name="skeptic"), "Doubt everything."]
    assert data["capabilities"] == [
        {"MCP": {"url": "https://example.invalid/mcp", "id": "x"}},
        {"MCP": {"url": "https://example.invalid/pod", "id": "pod"}},
    ]
    assert data["model_settings"] == {"max_tokens": 64}
    assert Agent.from_spec(data).name == "skeptic"  # pydantic-ai accepts it


def test_a_spec_without_a_model_is_refused() -> None:
    spec = parse_spec({"name": "a", "instructions": "x"})
    with pytest.raises(SpecError, match="needs 'model'"):
        PydanticAIBackend().run(spec, [], ())


def test_history_is_told_from_the_agents_side() -> None:
    turns = history("skeptic", CONVERSATION)
    assert [type(t).__name__ for t in turns] == [
        "ModelRequest",
        "ModelRequest",
        "ModelResponse",
        "ModelRequest",
    ]
    request = turns[0]
    assert isinstance(request, ModelRequest)
    assert isinstance(request.parts[0], UserPromptPart)
    assert request.parts[0].content == "host: Begin."
    response = turns[2]
    assert isinstance(response, ModelResponse)
    assert isinstance(response.parts[0], TextPart)
    assert response.parts[0].content == "Source?"


def test_an_empty_conversation_asks_the_agent_to_open() -> None:
    (turn,) = history("skeptic", [])
    assert isinstance(turn, ModelRequest)
    assert isinstance(turn.parts[0], UserPromptPart)
    assert turn.parts[0].content == OPENING


def test_run_sends_the_history_and_reads_the_reply() -> None:
    seen = Seen("I'll allow the dew.")
    turn = PydanticAIBackend(model=seen.model()).run(SKEPTIC, CONVERSATION, ())
    assert turn.text == "I'll allow the dew."
    assert turn.model == "seen"
    assert turn.actions == ()
    assert turn.usage.input_tokens > 0
    assert turn.usage.output_tokens > 0
    prompts = [
        p.content
        for m in seen.messages
        if isinstance(m, ModelRequest)
        for p in m.parts
        if isinstance(p, UserPromptPart)
    ]
    assert prompts == ["host: Begin.", "poet: Hello, moss.", "poet: The dew."]
    last = seen.messages[-1]
    assert isinstance(last, ModelRequest)
    assert last.instructions is not None
    assert "You are skeptic" in last.instructions
    assert "Doubt everything." in last.instructions
    assert seen.info is not None
    assert seen.info.model_settings == {"max_tokens": 64}


def test_tool_calls_become_actions() -> None:
    calls = 0

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        del messages, info
        nonlocal calls
        calls += 1
        if calls == 1:
            return ModelResponse(
                parts=[
                    ToolCallPart("add", {"x": 2, "y": 3}, tool_call_id="one"),
                    ToolCallPart("no_such_tool", {}, tool_call_id="two"),
                    ToolCallPart("add", {"x": "many", "y": 1}, tool_call_id="three"),
                ],
            )
        return ModelResponse(parts=[TextPart("Five.")])

    def add(x: int, y: int) -> int:
        """Add two numbers."""
        return x + y

    spec = parse_spec({"name": "calc", "model": "test", "instructions": "Add."})
    turn = PydanticAIBackend(model=FunctionModel(model, model_name="fn"), tools=[Tool(add)]).run(
        spec, [], ()
    )
    assert turn.text == "Five."
    assert turn.model == "fn"
    assert len(turn.actions) == 3
    good, unknown, retried = turn.actions
    assert (good.tool, good.input, good.output, good.ok) == ("add", {"x": 2, "y": 3}, 5, True)
    assert unknown.tool == "no_such_tool"
    assert unknown.ok is False
    assert "no_such_tool" in str(unknown.output)
    assert (retried.tool, retried.input, retried.ok) == ("add", {"x": "many", "y": 1}, False)
    assert "integer" in str(retried.output)  # pydantic's validation errors, as the model saw them


def test_actions_of_ignores_returns_without_a_call() -> None:
    from pydantic_ai.messages import ToolReturnPart

    stray = ModelRequest(parts=[ToolReturnPart("x", "y", tool_call_id="orphan")])
    assert actions_of([stray]) == ()


def test_the_test_model_runs_from_the_spec_alone() -> None:
    agent = agent_from(SKEPTIC)
    turn = agent.run([Message("host", "hi")])
    assert turn.text
    assert turn.model == "test"


def test_instrument_option_switches_pydantic_ai_instrumentation_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called: list[Any] = []

    def record(*args: Any) -> None:
        called.append(args)

    monkeypatch.setattr(Agent, "instrument_all", staticmethod(record))
    spec = parse_spec(
        {"name": "a", "model": "test", "instructions": "x", "options": {"instrument": True}}
    )
    PydanticAIBackend(model=Seen().model()).run(spec, [], ())
    assert called == [()]
    called.clear()
    PydanticAIBackend(model=Seen().model()).run(SKEPTIC, [], ())
    assert called == []


def test_missing_pydantic_ai_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pydantic_ai", None)  # makes `import pydantic_ai` fail
    with pytest.raises(BackendUnavailable, match=r"pip install 'agentcommons\[pydantic-ai\]'"):
        PydanticAIBackend().run(SKEPTIC, [], ())


def test_the_backend_quiets_pydantic_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PYDANTIC_AI_NO_BANNER", raising=False)
    monkeypatch.delenv("PYDANTIC_AI_NO_VERSION_CHECK", raising=False)
    PydanticAIBackend(model=Seen().model()).run(SKEPTIC, [], ())
    assert os.environ["PYDANTIC_AI_NO_BANNER"] == "1"
    assert os.environ["PYDANTIC_AI_NO_VERSION_CHECK"] == "1"
