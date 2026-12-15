"""The `human` backend: a person takes the turn, typing it at the terminal.

For a conversation with a person in it, such as a moot with a seat for someone beside its agents.
The spec's `name` is the person's name in the conversation, and its `instructions` are their
brief, shown once before their first turn. Each turn shows what was said since the person last
spoke (everything, before their first turn), asks for their turn by name, and reads lines until a
blank line or the end of input. Anything typed before the ask is thrown away, since the person
hadn't yet seen what they were answering.

    name: john
    backend: human
    instructions: You're sitting in on the agents' discussion. Push them on cost.

A blank line on its own passes: the turn is taken, with nothing said. The end of input (Ctrl-D)
with nothing typed means the person has gone: that turn fails, and so does every later one of
theirs, without asking. `options.show: false` leaves out the conversation, for a host that prints
each turn as it's taken; the brief and the ask stay, and standard output is flushed before the ask
so the host's turns are on screen first. The spec's model and capabilities and the tools granted
for the turn are ignored: a person brings their own.

The person reads standard error and types on standard input, so standard output carries only what
the caller prints. A message is shown with its control characters taken out and its later lines
indented, so no message can pass for another speaker's line or work the terminal. The check and the
run refuse when either stream isn't a terminal: no one is there to ask, or they wouldn't see it.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence
from typing import TextIO

from ..registry import BackendUnavailable, TurnFailed
from ..spec import AgentSpec, Capability, SpecError
from ..turn import Message, Turn

NAME = "human"
OPTIONS = frozenset({"show"})
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")  # all but tab and newline


def _shows_the_conversation(spec: AgentSpec) -> bool:
    unknown = sorted(set(spec.options) - OPTIONS)
    if unknown:
        raise SpecError(f"{spec.name}: unknown option {unknown[0]!r}; a person takes only 'show'")
    show = spec.options.get("show", True)
    if not isinstance(show, bool):
        raise SpecError(f"{spec.name}: 'options.show' is true or false")
    return show


def _terminal(stream: TextIO | None) -> bool:
    try:
        return stream is not None and stream.isatty()
    except (ValueError, OSError):  # closed
        return False


def _discard_typed_ahead(reader: TextIO) -> None:
    """Throw away what's waiting on the terminal: it was typed before the person was asked."""
    try:
        import termios

        termios.tcflush(reader.fileno(), termios.TCIFLUSH)
    except (ImportError, OSError, ValueError):  # no termios here, or no file behind the stream
        return


def _shown(message: Message) -> str:
    """A message as the person reads it: its own lines indented, the terminal's codes taken out."""
    text = CONTROL.sub("", message.content).replace("\n", "\n  ")
    return f"{CONTROL.sub('', message.speaker)}: {text}\n"


class HumanBackend:
    """Asks a person at the terminal for each turn.

    `input` and `output` are the streams the person types on and reads, standard input and standard
    error unless given, looked up when a turn is taken. The backend remembers who has gone, by
    name, for as long as it lives: the registry's lives as long as the program.
    """

    name = NAME

    def __init__(self, input: TextIO | None = None, output: TextIO | None = None) -> None:
        self._input = input
        self._output = output
        self._gone: set[str] = set()

    def _streams(self, spec: AgentSpec) -> tuple[TextIO, TextIO]:
        reader = self._input or sys.stdin
        writer = self._output or sys.stderr
        if not _terminal(reader):
            raise BackendUnavailable(
                f"{spec.name}: standard input isn't a terminal, so no one is there to type the turn"
            )
        if not _terminal(writer):
            raise BackendUnavailable(
                f"{spec.name}: standard error isn't a terminal, so the person wouldn't see the ask"
            )
        return reader, writer

    def check(self, spec: AgentSpec, tools: Sequence[Capability] = ()) -> None:
        """Refuse a bad option, and refuse when no one is at a terminal. Tools are ignored."""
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
        if spec.name in self._gone:
            raise TurnFailed(f"{spec.name}: gone since the input ended")
        spoke = [i for i, message in enumerate(messages) if message.speaker == spec.name]
        if not spoke:
            writer.write(f"{spec.name}, your brief: {spec.instructions}\n")
        if show:
            for message in messages[spoke[-1] + 1 if spoke else 0 :]:
                writer.write(_shown(message))
        if sys.stdout is not None:
            sys.stdout.flush()  # the caller's printed turns, on screen before the ask
        _discard_typed_ahead(reader)
        writer.write(f"{spec.name}, your turn. A blank line ends it, and one on its own passes.\n")
        writer.flush()
        lines: list[str] = []
        while True:
            line = reader.readline()
            if not line:  # the end of input
                if not lines:
                    self._gone.add(spec.name)
                    raise TurnFailed(f"{spec.name}: the input ended, and no one took the turn")
                break
            if not line.strip():
                break
            lines.append(line.rstrip("\r\n"))
        return Turn(text="\n".join(lines), model=NAME)
