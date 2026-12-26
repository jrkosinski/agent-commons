"""The `pydantic-ai` backend: pydantic-ai's own `Agent.from_spec`, on any model it knows.

A spec with no `backend` means this one, since the format is pydantic-ai's. `model` is written in
pydantic-ai's terms (`anthropic:claude-opus-5-5`; `test` for its offline test model), and the rest
of pydantic-ai's fields (`model_settings`, `retries`, `end_strategy`, `tool_timeout`, `metadata`,
the schemas) pass through from the spec unchanged. Capabilities granted for the turn are added to
the spec's own. The provider's key comes from its environment variable (`ANTHROPIC_API_KEY` for
Anthropic), never from the spec.

An MCP server is pydantic-ai's when it has a `url`. One with a `command` is started over stdio for
the run, in the form the claude backend takes, which pydantic-ai's spec form can't express: an `id`,
the `command`, its `args` and `env`, and `allowed_tools` to narrow what it offers. A command or arg
beginning ./ or ../ is relative to the spec's folder, and the server runs in that folder. Its tools
are named for it (`records_ask` for the server `records`), so two pods can each offer `ask`. The
server gets the environment mcp thinks safe to pass on (the PATH, the home folder) and the spec's
`env` on top, not this process's secrets. An `env` value names one it needs as `${POD_KEY}`, or
`${POD_TIER:-small}` with a default, filled in from this process's environment; `command` and
`args` can name variables too.

    capabilities:
      - MCP: {id: records, command: pod-server, args: [../pods/records], env: {POD_MODEL: haiku}}

    name: skeptic
    model: anthropic:claude-opus-5-5
    instructions: Doubt every claim until it has a source.
    options:
      instrument: true          # pydantic-ai's OpenTelemetry spans, for every agent in the process

The conversation reaches the model as its own history: the agent's turns as the model's responses,
every other speaker's as user messages that begin with the speaker's name, and a line added to the
instructions that says so. The history always begins and ends with a user message, since the
Messages API refuses one that begins with the model's turn and reads one that ends with it as a
prefill. Tool calls the run made come back as the turn's actions.

pydantic-ai's own complaints about a spec (an unknown model, a capability it can't build, a missing
key) come back as `SpecError`, and a missing provider package as `BackendUnavailable`, each with
the agent's name in front. A server over stdio whose command won't be found where it starts is
refused with `BackendUnavailable` too, at the check and the run. A run that fails (a server that
won't start, a model out of retries) raises `TurnFailed`. `run` works inside a running event loop
too, on a thread of its own.

Needs the extra: `pip install agents-commons[pydantic-ai]`. pydantic-ai checks for updates and
prints a banner unless told not to; importing this module tells it not to, since an agent runtime
shouldn't call home. A program that imports pydantic-ai itself before this module sets
`PYDANTIC_AI_NO_BANNER` and `PYDANTIC_AI_NO_VERSION_CHECK` itself.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..registry import BackendUnavailable, TurnFailed
from ..spec import AgentSpec, Capability, SpecError
from ..turn import Action, Message, Turn, Usage
from ._common import (
    ANSWER_TIMEOUT,
    expanded,
    from_spec_folder,
    no_trace,
    plain_name,
    run_to_completion,
    server_runnable,
    string_map,
)

if TYPE_CHECKING:
    from pydantic_ai.messages import ModelMessage
    from pydantic_ai.models import Model
    from pydantic_ai.tools import Tool

NAME = "pydantic-ai"

ENV_DEFAULTS = {"PYDANTIC_AI_NO_BANNER": "1", "PYDANTIC_AI_NO_VERSION_CHECK": "1"}
for _key, _value in ENV_DEFAULTS.items():
    os.environ.setdefault(_key, _value)

CONVERSATION_NOTE = (
    "You are {name}, one of several participants in a conversation. Each message from another "
    "participant begins with their name and a colon. Reply as yourself, in your own words, with no "
    "name in front."
)
OPENING = "The conversation hasn't started. You speak first."
AGAIN = "It's your turn again."
STDIO_KEYS = frozenset({"id", "command", "args", "env", "allowed_tools", "include_instructions"})
NO_EFFECT = frozenset({"url", "description", "defer_loading"})  # url when null; the rest as claude
HTTP_ONLY = ("headers", "authorization_token")
START_TIMEOUT = 60.0  # seconds a server over stdio has to start: a pod reads its folder first
CALL_TIMEOUT = ANSWER_TIMEOUT  # seconds one call to it may take


def _pydantic_ai() -> Any:
    try:
        import pydantic_ai
        import pydantic_ai.exceptions
        import pydantic_ai.messages
    except ImportError as error:
        raise BackendUnavailable(
            f"the {NAME} backend needs the extra: pip install 'agents-commons[{NAME}]'"
        ) from error
    return pydantic_ai


@dataclass(frozen=True)
class StdioServer:
    """An MCP server this backend starts over stdio, checked."""

    id: str
    command: str
    args: tuple[str, ...]
    env: tuple[tuple[str, str], ...]
    allowed_tools: tuple[str, ...] | None
    include_instructions: bool
    cwd: str | None


def _over_stdio(capability: Capability) -> bool:
    return capability.kind == "MCP" and capability.settings.get("command") is not None


def _stdio_server(capability: Capability, name: str, spec: AgentSpec) -> StdioServer:
    settings = capability.settings
    server_id = settings.get("id")
    if not isinstance(server_id, str) or not server_id:
        raise SpecError(f"{name}: an MCP server over stdio needs 'id', the server's name")
    plain_name(server_id, f"{name}: MCP server")  # it names the server's tools
    where = f"{name}: MCP server {server_id!r}"
    if settings.get("url") is not None:
        raise SpecError(f"{where} needs 'url' or 'command', not both")
    command = settings["command"]
    if not isinstance(command, str):
        raise SpecError(f"{where}: 'url' and 'command' must be strings")
    for key in HTTP_ONLY:
        if key in settings:
            raise SpecError(f"{where}: {key!r} is for a server over HTTP")
    unknown = sorted(set(settings) - STDIO_KEYS - NO_EFFECT)
    if unknown:
        raise SpecError(f"{where}: a server over stdio doesn't take {', '.join(unknown)}")
    args = settings.get("args", [])
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise SpecError(f"{where}: 'args' must be a list of strings")
    env = string_map(settings.get("env", {}), "env", where)
    no_trace(env, "env", where)
    allowed = settings.get("allowed_tools")
    if allowed is not None and (
        not isinstance(allowed, list) or not allowed or not all(isinstance(t, str) for t in allowed)
    ):
        raise SpecError(
            f"{where}: 'allowed_tools' must be a list of tool names, leave it out for all"
        )
    include = settings.get("include_instructions", True)
    if not isinstance(include, bool):
        raise SpecError(f"{where}: 'include_instructions' must be true or false")
    return StdioServer(
        server_id,
        from_spec_folder(expanded(command, where), spec.folder),
        tuple(from_spec_folder(expanded(a, where), spec.folder) for a in args),
        tuple((key, expanded(value, where)) for key, value in env.items()),
        None if allowed is None else tuple(allowed),
        include,
        None if spec.folder is None else str(spec.folder),
    )


def stdio_servers(spec: AgentSpec, tools: Sequence[Capability]) -> list[StdioServer]:
    """The MCP servers to start over stdio for a turn, the spec's and the turn's, checked."""
    capabilities = [*spec.capabilities, *tools]
    servers = [_stdio_server(c, spec.name, spec) for c in capabilities if _over_stdio(c)]
    named = [s.id for s in servers] + [
        c.settings["id"]
        for c in capabilities
        if c.kind == "MCP" and not _over_stdio(c) and isinstance(c.settings.get("id"), str)
    ]
    doubled = sorted({n for n in named if named.count(n) > 1})
    if doubled:
        raise SpecError(f"{spec.name}: two MCP servers named {doubled[0]!r}")
    return servers


def _toolset(server: StdioServer, name: str) -> Any:
    """The server as a pydantic-ai toolset, its tools named for it: `records_ask`."""
    try:
        from fastmcp.client.transports import StdioTransport
        from pydantic_ai.mcp import MCPToolset
    except ImportError as error:
        raise BackendUnavailable(
            f"{name}: an MCP server over stdio needs the extra: "
            f"pip install 'agents-commons[{NAME}]'"
        ) from error
    transport = StdioTransport(
        server.command, list(server.args), env=dict(server.env) or None, cwd=server.cwd
    )
    toolset: Any = MCPToolset(
        transport,
        id=server.id,
        include_instructions=server.include_instructions,
        init_timeout=START_TIMEOUT,
        read_timeout=CALL_TIMEOUT,
    )
    if server.allowed_tools is not None:
        allowed = server.allowed_tools
        toolset = toolset.filtered(lambda _ctx, tool: tool.name in allowed)
    return toolset.prefixed(server.id)  # filtered first, so allowed_tools are the server's names


async def _with_servers(
    work: Callable[[], Awaitable[Any]], started: Sequence[tuple[StdioServer, Any]], name: str
) -> Any:
    """Start each server over stdio, then do the work, so a server that won't start says so."""
    async with AsyncExitStack() as stack:
        for server, toolset in started:
            try:
                await stack.enter_async_context(toolset)
            except Exception as error:
                while isinstance(error, ExceptionGroup) and error.exceptions:
                    error = error.exceptions[0]
                said = str(error) or type(error).__name__
                raise TurnFailed(
                    f"{name}: MCP server {server.id!r} didn't start: {said}"
                ) from error
        return await work()


def spec_dict(spec: AgentSpec, tools: Sequence[Capability]) -> dict[str, Any]:
    """The pydantic-ai `AgentSpec` mapping for a spec, with the granted tools added.

    An MCP server started over stdio is left out: it goes to pydantic-ai as a toolset.
    """
    if spec.model is None:
        raise SpecError(f"{spec.name}: a {NAME} agent needs 'model'")
    capabilities = [c for c in [*spec.capabilities, *tools] if not _over_stdio(c)]
    data: dict[str, Any] = {
        "name": spec.name,
        "model": spec.model,
        "instructions": [CONVERSATION_NOTE.format(name=spec.name), spec.instructions],
        "capabilities": [{c.kind: dict(c.settings)} for c in capabilities],
        **spec.extra,
    }
    if spec.description is not None:
        data["description"] = spec.description
    return data


def history(name: str, messages: Sequence[Message]) -> list[ModelMessage]:
    """The conversation as the model's own history, from the point of view of `name`."""
    from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart

    turns: list[ModelMessage] = []
    for message in messages:
        if message.speaker == name:
            turns.append(ModelResponse(parts=[TextPart(message.content)]))
        else:
            turns.append(
                ModelRequest(parts=[UserPromptPart(f"{message.speaker}: {message.content}")])
            )
    if not turns or isinstance(turns[0], ModelResponse):
        turns.insert(0, ModelRequest(parts=[UserPromptPart(OPENING)]))
    if isinstance(turns[-1], ModelResponse):
        turns.append(ModelRequest(parts=[UserPromptPart(AGAIN)]))
    return turns


def actions_of(new_messages: Sequence[ModelMessage]) -> tuple[Action, ...]:
    """The tool calls a run made, each paired with what came back."""
    from pydantic_ai.messages import ToolCallPart, ToolReturnPart

    calls: dict[str, Action] = {}
    for message in new_messages:
        for part in message.parts:
            if isinstance(part, ToolCallPart):
                calls[part.tool_call_id] = Action(part.tool_name, part.args_as_dict())
            elif isinstance(part, ToolReturnPart) and part.tool_call_id in calls:
                # A failed call (bad arguments, an unknown tool) comes back the same way, with
                # the outcome saying so and the content being what the model was told.
                call = calls[part.tool_call_id]
                calls[part.tool_call_id] = Action(
                    call.tool, call.input, part.content, part.outcome == "success"
                )
    return tuple(calls.values())


class PydanticAIBackend:
    """Runs the spec through pydantic-ai.

    `model` and `tools`, when given, go to every agent this backend builds, over the spec's: a test
    model, or Python tools a consumer defines. A spec file can't express either.
    """

    name = NAME

    def __init__(self, model: Model | None = None, tools: Sequence[Tool[Any]] = ()) -> None:
        self.model = model
        self.tools = tuple(tools)

    def _agent(
        self, spec: AgentSpec, tools: Sequence[Capability]
    ) -> tuple[Any, list[tuple[StdioServer, Any]]]:
        """The agent for the spec and the turn's tools, built but not run, and its stdio servers."""
        pydantic_ai = _pydantic_ai()
        data = spec_dict(spec, tools)
        started = [(s, _toolset(s, spec.name)) for s in stdio_servers(spec, tools)]
        try:
            agent = pydantic_ai.Agent.from_spec(
                data, model=self.model, tools=self.tools, toolsets=[t for _, t in started]
            )
        except (pydantic_ai.exceptions.UserError, ValueError) as error:
            raise SpecError(f"{spec.name}: {error}") from error
        except ImportError as error:
            raise BackendUnavailable(f"{spec.name}: {error}") from error
        for server, _ in started:  # where it starts: the spec's folder, else this process's
            folder = Path.cwd() if server.cwd is None else Path(server.cwd)
            who = f"{spec.name}: MCP server {server.id!r}"
            server_runnable(server.command, who, folder, dict(server.env))
        return agent, started

    def check(self, spec: AgentSpec, tools: Sequence[Capability] = ()) -> None:
        """Refuse a spec pydantic-ai won't build an agent from, with the turn's tools.

        The agent is built as `run` builds it, and not run: no model is called and no server
        connected to. A provider whose key isn't set is refused, as `run` would refuse it.
        """
        self._agent(spec, tools)

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """One turn: build the agent from the spec, run it on the history, read the result."""
        pydantic_ai = _pydantic_ai()
        if spec.options.get("instrument"):
            pydantic_ai.Agent.instrument_all()
        agent, started = self._agent(spec, tools)
        user_error = pydantic_ai.exceptions.UserError
        prior = history(spec.name, messages)
        try:
            result = run_to_completion(
                _with_servers(lambda: agent.run(None, message_history=prior), started, spec.name)
            )
        except user_error as error:
            raise SpecError(f"{spec.name}: {error}") from error
        except ImportError as error:
            raise BackendUnavailable(f"{spec.name}: {error}") from error
        except pydantic_ai.exceptions.UnexpectedModelBehavior as error:  # out of retries, say
            raise TurnFailed(f"{spec.name}: {error}") from error
        new = result.new_messages()
        responses = [m for m in new if isinstance(m, pydantic_ai.messages.ModelResponse)]
        model_name = responses[-1].model_name if responses else None
        return Turn(
            text=str(result.output),
            actions=actions_of(new),
            usage=Usage(result.usage.input_tokens, result.usage.output_tokens),
            model=model_name or spec.model,
        )
