"""The `pydantic-ai` backend: pydantic-ai's own `Agent.from_spec`, on any model it knows.

A spec with no `backend` means this one, since the format is pydantic-ai's. `model` is written in
pydantic-ai's terms (`anthropic:claude-opus-5-5`; `test` for its offline test model), and the rest
of pydantic-ai's fields (`model_settings`, `retries`, `end_strategy`, `tool_timeout`, `metadata`,
the schemas) pass through from the spec unchanged. Capabilities granted for the turn are added to
the spec's own. The provider's key comes from its environment variable (`ANTHROPIC_API_KEY` for
Anthropic), never from the spec.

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
the agent's name in front. `run` works inside a running event loop too, on a thread of its own.

Needs the extra: `pip install agentcommons[pydantic-ai]`. pydantic-ai checks for updates and prints
a banner unless told not to; importing this module tells it not to, since an agent runtime
shouldn't call home. A program that imports pydantic-ai itself before this module sets
`PYDANTIC_AI_NO_BANNER` and `PYDANTIC_AI_NO_VERSION_CHECK` itself.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import os
from collections.abc import Coroutine, Sequence
from typing import TYPE_CHECKING, Any

from ..registry import BackendUnavailable
from ..spec import AgentSpec, Capability, SpecError
from ..turn import Action, Message, Turn, Usage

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


def _pydantic_ai() -> Any:
    try:
        import pydantic_ai
        import pydantic_ai.exceptions
        import pydantic_ai.messages
    except ImportError as error:
        raise BackendUnavailable(
            f"the {NAME} backend needs the extra: pip install 'agentcommons[{NAME}]'"
        ) from error
    return pydantic_ai


def _run_to_completion(work: Coroutine[Any, Any, Any]) -> Any:
    """Run a coroutine to the end on a loop of its own, which is closed afterwards.

    Here when this thread has no running loop; on a thread of its own when it has one (an async
    service, a notebook, a server built on top), since a loop can't be started inside another.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(work)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, work).result()


def spec_dict(spec: AgentSpec, tools: Sequence[Capability]) -> dict[str, Any]:
    """The pydantic-ai `AgentSpec` mapping for a spec, with the granted tools added."""
    if spec.model is None:
        raise SpecError(f"{spec.name}: a {NAME} agent needs 'model'")
    capabilities = [*spec.capabilities, *tools]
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

    def check(self, spec: AgentSpec) -> None:
        """Refuse a spec `run` would refuse before it reached pydantic-ai."""
        spec_dict(spec, ())

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """One turn: build the agent from the spec, run it on the history, read the result."""
        pydantic_ai = _pydantic_ai()
        data = spec_dict(spec, tools)
        if spec.options.get("instrument"):
            pydantic_ai.Agent.instrument_all()
        user_error = pydantic_ai.exceptions.UserError
        try:
            agent = pydantic_ai.Agent.from_spec(data, model=self.model, tools=self.tools)
        except (user_error, ValueError) as error:
            raise SpecError(f"{spec.name}: {error}") from error
        except ImportError as error:
            raise BackendUnavailable(f"{spec.name}: {error}") from error
        prior = history(spec.name, messages)
        try:
            result = _run_to_completion(agent.run(None, message_history=prior))
        except user_error as error:
            raise SpecError(f"{spec.name}: {error}") from error
        except ImportError as error:
            raise BackendUnavailable(f"{spec.name}: {error}") from error
        new = result.new_messages()
        responses = [m for m in new if isinstance(m, pydantic_ai.messages.ModelResponse)]
        model_name = responses[-1].model_name if responses else None
        return Turn(
            text=str(result.output),
            actions=actions_of(new),
            usage=Usage(result.usage.input_tokens, result.usage.output_tokens),
            model=model_name or spec.model,
        )
