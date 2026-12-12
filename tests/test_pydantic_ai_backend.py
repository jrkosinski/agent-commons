"""The pydantic-ai backend, on pydantic-ai's offline models."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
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
from agent_commons.plugins.pydantic_ai_backend import (
    AGAIN,
    CONVERSATION_NOTE,
    OPENING,
    PydanticAIBackend,
    actions_of,
    history,
    spec_dict,
)
from fake_pod import fake_pod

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


# The review of PR #1.


def test_pydantic_ai_errors_become_spec_errors_with_the_agents_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    no_key = parse_spec({"name": "a", "model": "anthropic:claude-opus-5-5", "instructions": "x"})
    with pytest.raises(SpecError, match=r"^a: .*ANTHROPIC_API_KEY"):
        PydanticAIBackend().run(no_key, [], ())
    unknown = parse_spec({"name": "b", "model": "gibberish", "instructions": "x"})
    with pytest.raises(SpecError, match=r"^b: Unknown model: gibberish"):
        PydanticAIBackend().run(unknown, [], ())
    bad_capability = parse_spec(
        {"name": "c", "model": "test", "instructions": "x", "capabilities": [{"MCP": {"id": "x"}}]}
    )
    with pytest.raises(SpecError, match=r"^c: .*'url'"):
        PydanticAIBackend().run(bad_capability, [], ())


def test_a_tools_own_value_error_is_not_mistaken_for_a_spec_error() -> None:
    calls = 0

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        del messages, info
        nonlocal calls
        calls += 1
        return ModelResponse(parts=[ToolCallPart("boom", {}, tool_call_id="one")])

    def boom() -> int:
        """Fail."""
        raise ValueError("the tool's own failure")

    spec = parse_spec({"name": "t", "model": "test", "instructions": "x"})
    backend_ = PydanticAIBackend(model=FunctionModel(model), tools=[Tool(boom)])
    with pytest.raises(ValueError, match="the tool's own failure") as caught:
        backend_.run(spec, [], ())
    assert not isinstance(caught.value, SpecError)


def test_a_missing_provider_package_is_backend_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_provider(*args: Any, **kwargs: Any) -> Any:
        del args, kwargs
        raise ImportError("Please install `anthropic` to use the Anthropic model")

    monkeypatch.setattr(Agent, "from_spec", no_provider)
    with pytest.raises(BackendUnavailable, match=r"^skeptic: .*install `anthropic`"):
        PydanticAIBackend().run(SKEPTIC, [], ())


def test_history_begins_on_the_user_side_when_the_agent_opened() -> None:
    turns = history("skeptic", [Message("skeptic", "Hello."), Message("poet", "Hey.")])
    assert [type(t).__name__ for t in turns] == ["ModelRequest", "ModelResponse", "ModelRequest"]
    first = turns[0]
    assert isinstance(first, ModelRequest)
    assert isinstance(first.parts[0], UserPromptPart)
    assert first.parts[0].content == OPENING


def test_history_ends_on_the_user_side_when_the_agent_spoke_last() -> None:
    turns = history("skeptic", [Message("host", "Begin."), Message("skeptic", "Source?")])
    assert [type(t).__name__ for t in turns] == ["ModelRequest", "ModelResponse", "ModelRequest"]
    last = turns[-1]
    assert isinstance(last, ModelRequest)
    assert isinstance(last.parts[0], UserPromptPart)
    assert last.parts[0].content == AGAIN


def test_the_model_never_sees_an_assistant_turn_first_or_last() -> None:
    seen = Seen()
    PydanticAIBackend(model=seen.model()).run(SKEPTIC, [Message("skeptic", "Hello.")], ())
    assert isinstance(seen.messages[0], ModelRequest)
    assert isinstance(seen.messages[-1], ModelRequest)
    assert any(
        isinstance(p, UserPromptPart) for p in seen.messages[-1].parts
    )  # a real prompt, not instructions alone


def test_run_works_inside_a_running_event_loop() -> None:
    import asyncio

    async def host() -> str:
        return PydanticAIBackend(model=Seen("From a loop.").model()).run(SKEPTIC, [], ()).text

    assert asyncio.run(host()) == "From a loop."


def test_check_refuses_what_run_would() -> None:
    backend_ = PydanticAIBackend()
    backend_.check(SKEPTIC)  # a model, nothing to say
    with pytest.raises(SpecError, match="needs 'model'"):
        backend_.check(parse_spec({"name": "a", "instructions": "x"}))


def _granted(*capabilities: object) -> Any:
    return parse_spec(
        {"name": "t", "instructions": "x", "capabilities": list(capabilities)}
    ).capabilities


def test_check_builds_the_agent_with_the_turns_tools() -> None:
    backend_ = PydanticAIBackend()
    backend_.check(SKEPTIC, _granted({"MCP": {"url": "https://example.invalid/mcp", "id": "x"}}))
    with pytest.raises(SpecError, match=r"skeptic: Capability 'Bogus' is not"):
        backend_.check(SKEPTIC, _granted({"Bogus": {}}))
    with pytest.raises(SpecError, match=r"skeptic: two MCP servers named 'x'"):
        backend_.check(WITH_MCP, _granted({"MCP": {"url": "https://other.invalid/mcp", "id": "x"}}))


def test_check_needs_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pydantic_ai", None)
    with pytest.raises(BackendUnavailable, match=r"pip install 'agentcommons\[pydantic-ai\]'"):
        PydanticAIBackend().check(SKEPTIC)


def test_the_quiet_defaults_are_set_when_the_backend_is_imported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib

    import agent_commons.plugins.pydantic_ai_backend as module

    monkeypatch.delenv("PYDANTIC_AI_NO_BANNER", raising=False)
    monkeypatch.delenv("PYDANTIC_AI_NO_VERSION_CHECK", raising=False)
    importlib.reload(module)
    assert os.environ["PYDANTIC_AI_NO_BANNER"] == "1"
    assert os.environ["PYDANTIC_AI_NO_VERSION_CHECK"] == "1"


@pytest.mark.parametrize(
    ("raised", "expected", "message"),
    [
        ("user", SpecError, r"^skeptic: a provider setting is wrong"),
        ("import", BackendUnavailable, r"^skeptic: install the provider"),
    ],
)
def test_errors_during_the_run_are_mapped_too(
    raised: str, expected: type[Exception], message: str
) -> None:
    from pydantic_ai.exceptions import UserError

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        del messages, info
        if raised == "user":
            raise UserError("a provider setting is wrong")
        raise ImportError("install the provider")

    with pytest.raises(expected, match=message):
        PydanticAIBackend(model=FunctionModel(model)).run(SKEPTIC, [], ())


def _stdio_agent(folder: Path, server: dict[str, Any]) -> Any:
    """A test-model agent, its spec in `folder`, with an MCP server it starts over stdio."""
    return parse_spec(
        {
            "name": "archivist",
            "model": "test",  # pydantic-ai's test model calls every tool it's offered
            "instructions": "Ask the records.",
            "capabilities": [{"MCP": {"id": "records", **server}}],
        },
        path=folder / "agent.yaml",
    )


def test_an_mcp_server_started_over_stdio(tmp_path: Path) -> None:
    record = tmp_path / "asked.json"
    fake_pod(tmp_path, record=record)
    spec = _stdio_agent(
        tmp_path, {"command": "./pod-server", "args": ["shop"], "env": {"POD_MODEL": "haiku"}}
    )
    turn = PydanticAIBackend().run(spec, CONVERSATION, ())
    assert {a.tool for a in turn.actions} == {"ask", "describe"}
    assert all(a.ok for a in turn.actions)
    asked = json.loads(record.read_text(encoding="utf-8"))
    assert asked["folder"] == "shop"  # args, as given
    assert asked["pod_model"] == "haiku"  # env, beside mcp's safe defaults


def test_a_granted_stdio_server_is_started_for_the_turn(tmp_path: Path) -> None:
    record = tmp_path / "asked.json"
    command = fake_pod(tmp_path, record=record)
    granted = parse_spec(
        {
            "name": "t",
            "instructions": "x",
            "capabilities": [{"MCP": {"id": "pod", "command": command, "args": ["shop"]}}],
        }
    ).capabilities
    turn = PydanticAIBackend().run(SKEPTIC, [], granted)  # the test model calls tools on opening
    assert "ask" in {a.tool for a in turn.actions}
    assert record.exists()


def test_a_stdio_servers_tools_can_be_narrowed(tmp_path: Path) -> None:
    record = tmp_path / "asked.json"
    fake_pod(tmp_path, record=record)
    spec = _stdio_agent(tmp_path, {"command": "./pod-server", "allowed_tools": ["describe"]})
    turn = PydanticAIBackend().run(spec, CONVERSATION, ())
    assert [a.tool for a in turn.actions] == ["describe"]
    assert not record.exists()


@pytest.mark.parametrize(
    ("server", "message"),
    [
        ({"command": 3}, r"'url' and 'command' must be strings"),
        ({"command": "s", "url": "https://x.invalid"}, r"needs 'url' or 'command', not both"),
        ({"command": "s", "args": "a"}, r"'args' must be a list of strings"),
        ({"command": "s", "env": {"A": 1}}, r"'env' must map names to strings"),
        ({"command": "s", "headers": {"A": "b"}}, r"'headers' is for a server over HTTP"),
        ({"command": "s", "authorization_token": "t"}, r"'authorization_token' is for a server"),
        ({"command": "s", "allowed_tools": []}, r"'allowed_tools' must be a list of tool names"),
        ({"command": "s", "tool_prefix": "p"}, r"a server over stdio doesn't take tool_prefix"),
        ({"command": "s", "include_instructions": "yes"}, r"'include_instructions' must be true"),
    ],
)
def test_a_stdio_server_it_cannot_start_is_refused(
    tmp_path: Path, server: dict[str, Any], message: str
) -> None:
    with pytest.raises(SpecError, match=rf"archivist: MCP server 'records'.*{message}"):
        PydanticAIBackend().check(_stdio_agent(tmp_path, server))


def test_a_stdio_server_needs_an_id(tmp_path: Path) -> None:
    spec = parse_spec(
        {
            "name": "archivist",
            "model": "test",
            "instructions": "x",
            "capabilities": [{"MCP": {"command": "s"}}],
        },
        path=tmp_path / "agent.yaml",
    )
    with pytest.raises(SpecError, match=r"archivist: an MCP server over stdio needs 'id'"):
        PydanticAIBackend().check(spec)


def test_a_stdio_server_may_not_share_an_id(tmp_path: Path) -> None:
    granted = _granted({"MCP": {"id": "records", "url": "https://other.invalid/mcp"}})
    with pytest.raises(SpecError, match=r"archivist: two MCP servers named 'records'"):
        PydanticAIBackend().check(_stdio_agent(tmp_path, {"command": "s"}), granted)
