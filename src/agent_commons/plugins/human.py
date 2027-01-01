"""The `human` backend: a person takes the turn, typing it at the terminal.

For a conversation with a person in it, such as a moot with a seat for someone beside its agents.
The spec's `name` is the person's name in the conversation, and its `instructions` are their
brief, shown once before their first turn. Each turn shows what was said since the person last
spoke (everything, before their first turn), asks for their turn by name, and reads lines.
A blank line ends the turn by default. Input before the ask is discarded since the person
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

With `options.multiline: true`, a dot on a line of its own ends the turn. A blank first line
still passes, but later blank lines stay in the turn so the person can paste several paragraphs.

`options.wait` is how many seconds the person has to send their first line, up to `MAX_WAIT`; left
out, the turn waits as long as it takes. The clock stops at that line: the terminal hands input
over a line at a time, at Enter, and a person who has sent one has as long as they need. With no
line by then, the turn passes and the person is told; a line half typed is thrown away. The wait
watches standard input with `select`, which can't watch Windows' console; there the check and the
run refuse a wait.

The person reads standard error and types on standard input, so standard output carries only what
the caller prints. A message is shown with its control characters taken out and its later lines
indented, so no message can pass for another speaker's line or work the terminal. The check and the
run refuse when either stream isn't a terminal: no one is there to ask, or they wouldn't see it.
"""

from __future__ import annotations

import re
import select
import sys
from collections.abc import Sequence
from typing import TextIO

from ..registry import BackendUnavailable, TurnFailed
from ..spec import AgentSpec, Capability, SpecError
from ..turn import Message, Turn

NAME = "human"
OPTIONS = frozenset({"show", "wait", "multiline"})
MAX_WAIT = 86_400  # seconds: the longest wait taken, a day
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")  # all but tab and newline


def _options(spec: AgentSpec) -> tuple[bool, float | None, bool]:
    """What to show, how long to wait for the first line and whether to keep blank lines."""
    unknown = sorted(set(spec.options) - OPTIONS)
    if unknown:
        raise SpecError(
            f"{spec.name}: unknown option {unknown[0]!r}; a person takes only 'show',"
            " 'wait' and 'multiline'"
        )
    show = spec.options.get("show", True)
    if not isinstance(show, bool):
        raise SpecError(f"{spec.name}: 'options.show' is true or false")
    multiline = spec.options.get("multiline", False)
    if not isinstance(multiline, bool):
        raise SpecError(f"{spec.name}: 'options.multiline' is true or false")
    if "wait" not in spec.options:
        return show, None, multiline
    wait = spec.options["wait"]
    # compared as given, before any conversion: NaN fails both comparisons, an int too big for a
    # float compares exactly, and nothing past MAX_WAIT reaches select, which can't take it
    if isinstance(wait, bool) or not isinstance(wait, int | float) or not 0 < wait <= MAX_WAIT:
        raise SpecError(
            f"{spec.name}: 'options.wait' is a number of seconds above zero, up to {MAX_WAIT}"
        )
    return show, float(wait), multiline


def _seconds(wait: float) -> str:
    """The wait as the spec gave it: 120 seconds, 0.25 seconds, 1 second."""
    shown = str(int(wait)) if wait.is_integer() else repr(wait)
    return "1 second" if wait == 1 else f"{shown} seconds"


def _terminal(stream: TextIO | None) -> bool:
    try:
        return stream is not None and stream.isatty()
    except (ValueError, OSError):  # closed
        return False


def _watchable(reader: TextIO) -> bool:
    """Whether `select` can watch the stream for the person's first line."""
    try:
        select.select([reader], [], [], 0)
    except (OSError, ValueError, TypeError):  # no file behind it, or a console select can't watch
        return False
    return True


def _sends_a_line_within(reader: TextIO, wait: float) -> bool:
    """Whether the person's first line arrives within the wait: a line, at Enter, not a key."""
    ready, _, _ = select.select([reader], [], [], wait)
    return bool(ready)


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

    def _streams(self, spec: AgentSpec, wait: float | None) -> tuple[TextIO, TextIO]:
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
        if wait is not None and not _watchable(reader):
            raise BackendUnavailable(
                f"{spec.name}: standard input can't be watched for a first line here; leave out"
                " 'options.wait'"
            )
        return reader, writer

    def check(self, spec: AgentSpec, tools: Sequence[Capability] = ()) -> None:
        """Refuse a bad option, and refuse when no one is at a terminal. Tools are ignored."""
        del tools
        _, wait, _ = _options(spec)
        self._streams(spec, wait)

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """Show the person what's new, ask for their turn, and read it."""
        del tools
        show, wait, multiline = _options(spec)
        reader, writer = self._streams(spec, wait)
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
        ask = f"{spec.name}, your turn. "
        if multiline:
            ask += "A dot on its own ends it, and a blank first line passes."
        else:
            ask += "A blank line ends it, and one on its own passes."
        if wait is not None:
            ask += f" Send your first line within {_seconds(wait)}, or it passes."
        writer.write(ask + "\n")
        writer.flush()
        if wait is not None and not _sends_a_line_within(reader, wait):
            _discard_typed_ahead(reader)  # a line half typed, never sent
            writer.write(
                f"\n{spec.name}: no line in {_seconds(wait)}; your turn passes, and anything half"
                " typed is gone.\n"
            )
            writer.flush()
            return Turn(text="", model=NAME)
        lines: list[str] = []
        while True:
            line = reader.readline()
            if not line:  # the end of input
                if not lines:
                    self._gone.add(spec.name)
                    raise TurnFailed(f"{spec.name}: the input ended, and no one took the turn")
                break
            line = line.rstrip("\r\n")
            if multiline and line == ".":
                break
            if not line.strip() and (not multiline or not lines):
                break
            lines.append(line)
        return Turn(text="\n".join(lines), model=NAME)
