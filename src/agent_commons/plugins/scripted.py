"""The `scripted` backend: replays lines from the spec and calls no model.

For tests, demos and dry runs of a conversation. The spec's `options.lines` is the list of things
the agent says, in order; the backend is stateless and picks the line by counting how many times
this agent has already spoken in the messages. Past the last line it repeats the last one, or with
`options.wrap: true` starts over.

    name: greeter
    backend: scripted
    instructions: Says hello, then goodbye.
    options:
      lines: ["Hello.", "Goodbye."]
"""

from __future__ import annotations

from collections.abc import Sequence

from ..spec import AgentSpec, Capability, SpecError
from ..turn import Message, Turn

NAME = "scripted"


def lines_of(spec: AgentSpec) -> list[str]:
    """The spec's lines, checked."""
    lines = spec.options.get("lines")
    if not isinstance(lines, list) or not lines or not all(isinstance(x, str) for x in lines):
        raise SpecError(f"{spec.name}: a scripted agent needs 'options.lines', a list of strings")
    return list(lines)


class ScriptedBackend:
    """Replays the spec's lines, one per turn."""

    name = NAME

    def check(self, spec: AgentSpec, tools: Sequence[Capability] = ()) -> None:
        """Refuse a spec with no lines to say. Tools are ignored, as `run` ignores them."""
        del tools
        lines_of(spec)

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """Say the next line. Tools are ignored; a script takes no actions."""
        del tools
        lines = lines_of(spec)
        spoken = sum(1 for message in messages if message.speaker == spec.name)
        if spoken < len(lines):
            index = spoken
        elif spec.options.get("wrap"):
            index = spoken % len(lines)
        else:
            index = len(lines) - 1
        return Turn(text=lines[index], model=NAME)
