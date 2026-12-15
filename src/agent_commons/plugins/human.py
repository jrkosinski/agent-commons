"""The `human` backend: a person takes the turn, typing it at the terminal.

For a conversation with a person in it, such as a moot with a seat for someone beside its agents.
The spec's `name` is the person's name in the conversation, and its `instructions` are their
brief, shown once before their first turn. Each turn shows what was said since the person
last spoke (everything, before their first turn), asks for their turn by name, and reads lines
until a blank line or the end of input.

    name: john
    backend: human
    instructions: You're sitting in on the agents' discussion. Push them on cost.

A blank line on its own passes: the turn is taken, with nothing said. The end of input with nothing
typed means no one is there, and the turn fails. `options.show: false` leaves out the conversation,
for a host that prints each turn as it's taken; the brief and the ask stay. The spec's model and
capabilities and the tools granted for the turn are ignored: a person brings their own.

The person reads standard error and types on standard input, so standard output carries only what
the caller prints. The check and the run refuse when standard input isn't a terminal: no one is
there to ask.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from typing import TextIO

from ..registry import BackendUnavailable, TurnFailed
from ..spec import AgentSpec, Capability, SpecError
from ..turn import Message, Turn

NAME = "human"


def _shows_the_conversation(spec: AgentSpec) -> bool:
    show = spec.options.get("show", True)
    if not isinstance(show, bool):
        raise SpecError(f"{spec.name}: 'options.show' is true or false")
    return show


class HumanBackend:
    """Asks a person at the terminal for each turn.

    `input` and `output` are the streams the person types on and reads, standard input and standard
    error unless given, looked up when a turn is taken.
    """

    name = NAME

    def __init__(self, input: TextIO | None = None, output: TextIO | None = None) -> None:
        self._input = input
        self._output = output

    def _streams(self, spec: AgentSpec) -> tuple[TextIO, TextIO]:
        reader = self._input or sys.stdin
        if not reader.isatty():
            raise BackendUnavailable(
                f"{spec.name}: standard input isn't a terminal, so no one is there to type the turn"
            )
        return reader, self._output or sys.stderr

    def check(self, spec: AgentSpec, tools: Sequence[Capability] = ()) -> None:
        """Refuse a bad `show`, and refuse when no one is at a terminal. Tools are ignored."""
        del tools
        _shows_the_conversation(spec)
        self._streams(spec)

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """Show the person what's new, ask for their turn, and read it."""
        del tools
        show = _shows_the_conversation(spec)
        reader, writer = self._streams(spec)
        spoke = [i for i, message in enumerate(messages) if message.speaker == spec.name]
        if not spoke:
            writer.write(f"{spec.name}, your brief: {spec.instructions}\n")
        if show:
            for message in messages[spoke[-1] + 1 if spoke else 0 :]:
                writer.write(f"{message.speaker}: {message.content}\n")
        writer.write(f"{spec.name}, your turn. A blank line ends it, and one on its own passes.\n")
        writer.flush()
        lines: list[str] = []
        while True:
            line = reader.readline()
            if not line:  # the end of input
                if not lines:
                    raise TurnFailed(f"{spec.name}: the input ended, and no one took the turn")
                break
            if not line.strip():
                break
            lines.append(line.rstrip("\r\n"))
        return Turn(text="\n".join(lines), model=NAME)
