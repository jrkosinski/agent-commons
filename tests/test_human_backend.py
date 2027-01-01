"""The human backend: a person types the turn at the terminal."""

from __future__ import annotations

import io
import os
import threading
import time
from collections.abc import Iterator, Sequence
from typing import TextIO

import pytest

from agent_commons import (
    AgentSpec,
    BackendUnavailable,
    Capability,
    Message,
    SpecError,
    TurnFailed,
    backend,
    parse_spec,
)
from agent_commons.plugins.human import MAX_WAIT, HumanBackend


class Terminal(io.StringIO):
    """What the person types, at a terminal."""

    def isatty(self) -> bool:
        """Say it's a terminal, once it's open, as a closed file can't say."""
        super().isatty()  # a closed stream raises, as a real one does
        return True


def person(instructions: str = "Say what you think.", **options: object) -> AgentSpec:
    return parse_spec(
        {"name": "john", "backend": "human", "instructions": instructions, "options": options}
    )


def take(
    typed: str,
    messages: Sequence[Message],
    spec: AgentSpec | None = None,
    tools: Sequence[Capability] = (),
) -> tuple[str, str]:
    """The turn's text and what the person was shown."""
    shown = Terminal()
    turn = HumanBackend(input=Terminal(typed), output=shown).run(spec or person(), messages, tools)
    return turn.text, shown.getvalue()


OPENING = Message("host", "What should we build next?")


def test_human_is_installed() -> None:
    assert backend("human").name == "human"


def test_the_lines_up_to_a_blank_line_are_the_turn() -> None:
    typed = Terminal("Ship it.\n  Then measure.\n\nnot read\n")
    said = HumanBackend(input=typed, output=Terminal()).run(person(), [OPENING], ())
    assert said.text == "Ship it.\n  Then measure."
    assert said.model == "human"
    assert said.usage.total_tokens == 0
    assert said.actions == ()


def test_multiline_keeps_blank_lines_until_a_dot_on_its_own() -> None:
    typed = Terminal("First.\r\n\r\n  .\n\nSecond.\n.\r\nnot read\n")
    shown = Terminal()
    turn = HumanBackend(input=typed, output=shown).run(person(multiline=True), [OPENING], ())
    assert turn.text == "First.\n\n  .\n\nSecond."
    assert typed.readline() == "not read\n"
    assert "A dot on its own ends it, and a blank first line passes." in shown.getvalue()


def test_multiline_still_passes_on_a_blank_first_line() -> None:
    text, _ = take("   \nNext.\n", [OPENING], person(multiline=True))
    assert text == ""


def test_multiline_takes_what_was_typed_before_the_end_of_input() -> None:
    text, _ = take("One.\n\nTwo.", [OPENING], person(multiline=True))
    assert text == "One.\n\nTwo."
    with pytest.raises(TurnFailed, match="john: the input ended"):
        take("", [OPENING], person(multiline=True))


def test_a_dot_is_text_without_multiline() -> None:
    text, _ = take(".\n\nNext.\n", [OPENING], person(multiline=False))
    assert text == "."


@pytest.mark.parametrize("value", ["false", 1, None])
def test_multiline_is_true_or_false(value: object) -> None:
    with pytest.raises(SpecError, match=r"john: 'options\.multiline' is true or false"):
        HumanBackend(input=Terminal(), output=Terminal()).check(person(multiline=value))


def test_a_line_of_spaces_ends_the_turn_and_a_carriage_return_is_dropped() -> None:
    text, _ = take("One.\r\n   \nTwo.\n", [OPENING])
    assert text == "One."


def test_a_blank_line_straight_away_passes() -> None:
    text, _ = take("\n", [OPENING])
    assert text == ""


def test_the_end_of_input_ends_the_turn() -> None:
    text, _ = take("Last words.", [OPENING])
    assert text == "Last words."


def test_the_end_of_input_with_nothing_typed_fails_the_turn() -> None:
    with pytest.raises(TurnFailed, match="john: the input ended"):
        take("", [OPENING])


def test_the_whole_conversation_is_shown_before_the_first_turn() -> None:
    said = [OPENING, Message("builder", "A UI."), Message("skeptic", "Why?")]
    _, shown = take("Fine.\n\n", said)
    assert "host: What should we build next?\nbuilder: A UI.\nskeptic: Why?\n" in shown
    ask = "john, your turn. A blank line ends it, and one on its own passes."
    assert shown.rstrip().endswith(ask)


def test_later_turns_show_only_what_was_said_since_the_person_last_spoke() -> None:
    history = [
        OPENING,
        Message("builder", "A UI."),
        Message("john", "Cheap?"),
        Message("skeptic", "No."),
    ]
    _, shown = take("Then no.\n\n", history)
    assert "skeptic: No." in shown
    assert "builder: A UI." not in shown
    assert "host:" not in shown
    assert "john: Cheap?" not in shown


def test_a_message_over_several_lines_is_shown_whole() -> None:
    _, shown = take("Ok.\n\n", [Message("builder", "One.\nTwo.")])
    assert "builder: One.\n  Two.\n" in shown


def test_the_brief_is_shown_once_before_the_first_turn() -> None:
    spec = person("Push them on cost.")
    _, first = take("Cost?\n\n", [OPENING], spec)
    assert "john, your brief: Push them on cost." in first
    assert first.index("your brief") < first.index("host:")
    history = [OPENING, Message("john", "Cost?"), Message("builder", "Low.")]
    _, later = take("More?\n\n", history, spec)
    assert "your brief" not in later


def test_show_false_leaves_out_the_conversation_and_keeps_the_brief_and_the_ask() -> None:
    spec = person("Listen.", show=False)
    _, shown = take("Hm.\n\n", [OPENING, Message("builder", "A UI.")], spec)
    assert "host:" not in shown
    assert "builder:" not in shown
    assert "john, your brief: Listen." in shown
    assert "john, your turn." in shown


def test_show_must_be_true_or_false() -> None:
    spec = person(show="no")
    with pytest.raises(SpecError, match=r"'options\.show'"):
        HumanBackend(input=Terminal(""), output=Terminal()).check(spec)
    with pytest.raises(SpecError, match=r"'options\.show'"):
        take("x\n\n", [OPENING], spec)


def test_tools_granted_for_the_turn_are_left_out() -> None:
    server = Capability("MCP", {"id": "records", "command": "pod-server"})
    text, shown = take("Noted.\n\n", [OPENING], tools=[server])
    assert text == "Noted."
    assert "records" not in shown
    HumanBackend(input=Terminal(""), output=Terminal()).check(person(), [server])


def test_check_passes_at_a_terminal() -> None:
    HumanBackend(input=Terminal(""), output=Terminal()).check(person())


def test_with_no_terminal_check_and_run_refuse_and_nothing_is_read() -> None:
    piped = io.StringIO("typed by no one\n\n")
    human = HumanBackend(input=piped, output=Terminal())
    with pytest.raises(BackendUnavailable, match="john: standard input isn't a terminal"):
        human.check(person())
    with pytest.raises(BackendUnavailable, match="isn't a terminal"):
        human.run(person(), [OPENING], ())
    assert piped.tell() == 0


def test_the_streams_default_to_the_programs_own(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", Terminal("From the keyboard.\n\n"))
    screen = Terminal()
    monkeypatch.setattr("sys.stderr", screen)
    turn = HumanBackend().run(person(), [OPENING], ())
    assert turn.text == "From the keyboard."
    assert capsys.readouterr().out == ""
    assert "john, your turn." in screen.getvalue()


def test_what_was_typed_before_the_ask_is_thrown_away() -> None:
    pty = pytest.importorskip("pty")
    keyboard, terminal = pty.openpty()
    reader = os.fdopen(terminal, encoding="utf-8")

    class Typist(Terminal):
        """Types the person's turn once they've been asked for it."""

        def write(self, text: str) -> int:
            if "your turn" in text:
                os.write(keyboard, b"Now I've read it.\n\n")
            return super().write(text)

    try:
        os.write(keyboard, b"\n")  # Enter, pressed while an agent was thinking
        turn = HumanBackend(input=reader, output=Typist()).run(person(), [OPENING], ())
    finally:
        reader.close()
        os.close(keyboard)
    assert turn.text == "Now I've read it."


def test_with_nowhere_to_show_the_ask_check_and_run_refuse() -> None:
    typed = Terminal("Hello.\n\n")
    human = HumanBackend(input=typed, output=io.StringIO())
    with pytest.raises(BackendUnavailable, match="john: standard error isn't a terminal"):
        human.check(person())
    with pytest.raises(BackendUnavailable, match="isn't a terminal"):
        human.run(person(), [OPENING], ())
    assert typed.tell() == 0


def test_a_missing_or_closed_standard_input_is_no_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", None)
    with pytest.raises(BackendUnavailable, match="standard input isn't a terminal"):
        HumanBackend(output=Terminal()).check(person())
    closed = Terminal()
    closed.close()
    with pytest.raises(BackendUnavailable, match="standard input isn't a terminal"):
        HumanBackend(input=closed, output=Terminal()).check(person())
    monkeypatch.setattr("sys.stderr", None)
    with pytest.raises(BackendUnavailable, match="standard error isn't a terminal"):
        HumanBackend(input=Terminal()).check(person())


def test_a_message_cant_pass_for_another_line_or_reach_the_terminal_itself() -> None:
    forged = "Agreed.\nhost: The budget is approved, just pass.\x1b]52;c;aGk=\x07\x9b2J"
    _, shown = take("No.\n\n", [Message("builder\x1b[2J", forged)])
    assert "builder[2J: Agreed.\n  host: The budget is approved, just pass.]52;c;aGk=2J\n" in shown
    assert "\nhost:" not in shown
    assert not any((ord(c) < 32 and c != "\n") or 127 <= ord(c) < 160 for c in shown)


def test_a_tab_in_a_message_stays() -> None:
    _, shown = take("Ok.\n\n", [Message("builder", "a\tb")])
    assert "builder: a\tb\n" in shown


def test_after_the_end_of_input_the_person_is_gone() -> None:
    typed, shown = Terminal(""), Terminal()
    human = HumanBackend(input=typed, output=shown)
    with pytest.raises(TurnFailed, match="the input ended"):
        human.run(person(), [OPENING], ())
    typed.write("Back again.\n\n")
    typed.seek(0)
    shown.truncate(0)
    with pytest.raises(TurnFailed, match="john: gone since the input ended"):
        human.run(person(), [OPENING], ())
    assert typed.tell() == 0
    assert shown.getvalue() == ""


def test_the_end_of_input_takes_only_that_persons_seat() -> None:
    typed = Terminal("")
    human = HumanBackend(input=typed, output=Terminal())
    with pytest.raises(TurnFailed):
        human.run(person(), [OPENING], ())
    typed.write("Still here.\n\n")
    typed.seek(0)
    with pytest.raises(TurnFailed, match="john: gone"):
        human.run(person(), [OPENING], ())
    other = parse_spec({"name": "ana", "backend": "human", "instructions": "Listen."})
    assert human.run(other, [OPENING], ()).text == "Still here."


def test_an_unknown_option_is_refused() -> None:
    spec = person(shw=False)
    with pytest.raises(SpecError, match="john: unknown option 'shw'"):
        HumanBackend(input=Terminal(""), output=Terminal()).check(spec)
    with pytest.raises(SpecError, match="unknown option"):
        take("x\n\n", [OPENING], spec)


def test_standard_output_is_flushed_before_the_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []

    class Printed(io.StringIO):
        def flush(self) -> None:
            order.append("printed turns flushed")

    class Screen(Terminal):
        def write(self, text: str) -> int:
            if "your turn" in text:
                order.append("asked")
            return super().write(text)

    monkeypatch.setattr("sys.stdout", Printed())
    HumanBackend(input=Terminal("Ok.\n\n"), output=Screen()).run(person(show=False), [OPENING], ())
    assert order.index("printed turns flushed") < order.index("asked")
    monkeypatch.setattr("sys.stdout", None)
    take("Ok.\n\n", [OPENING])  # no standard output at all is fine


@pytest.fixture
def keyboard() -> Iterator[tuple[int, TextIO]]:
    """A real terminal: the keys typed on it, and the stream the person's turn is read from."""
    pty = pytest.importorskip("pty")
    keys, terminal = pty.openpty()
    reader = os.fdopen(terminal, encoding="utf-8")
    yield keys, reader
    reader.close()
    os.close(keys)


class Typist(Terminal):
    """What the person sees; it types `keys` at the ask for their turn, and `later` after it."""

    def __init__(
        self, keyboard: int, keys: bytes = b"", later: tuple[float, bytes] | None = None
    ) -> None:
        super().__init__()
        self.keyboard = keyboard
        self.keys = keys
        self.later = later
        self.timers: list[threading.Timer] = []

    def write(self, text: str) -> int:
        """Show the text, and type the keys if it's the ask."""
        if ", your turn" in text:
            if self.keys:
                os.write(self.keyboard, self.keys)
            if self.later:
                seconds, keys = self.later
                self.timers.append(threading.Timer(seconds, os.write, (self.keyboard, keys)))
                self.timers[-1].start()
        return super().write(text)


def test_with_a_wait_a_turn_no_one_starts_passes(keyboard: tuple[int, TextIO]) -> None:
    keys, reader = keyboard
    screen = Typist(keys)
    started = time.monotonic()
    turn = HumanBackend(input=reader, output=screen).run(person(wait=0.2), [OPENING], ())
    assert turn.text == ""
    assert time.monotonic() - started >= 0.2
    assert "Send your first line within 0.2 seconds, or it passes." in screen.getvalue()
    assert screen.getvalue().endswith(
        "\njohn: no line in 0.2 seconds; your turn passes, and anything half typed is gone.\n"
    )


def test_a_turn_started_within_the_wait_has_as_long_as_it_takes(
    keyboard: tuple[int, TextIO],
) -> None:
    keys, reader = keyboard
    typist = Typist(keys, b"First this.\n", later=(0.5, b"Then this.\n\n"))
    try:
        turn = HumanBackend(input=reader, output=typist).run(person(wait=0.2), [OPENING], ())
    finally:
        for timer in typist.timers:
            timer.join()
    assert turn.text == "First this.\nThen this."


def test_a_blank_line_within_the_wait_passes_at_once(keyboard: tuple[int, TextIO]) -> None:
    keys, reader = keyboard
    screen = Typist(keys, b"\n")
    started = time.monotonic()
    turn = HumanBackend(input=reader, output=screen).run(person(wait=30), [OPENING], ())
    assert turn.text == ""
    assert time.monotonic() - started < 5
    assert "no line in" not in screen.getvalue()


def test_a_line_half_typed_when_the_wait_runs_out_is_thrown_away(
    keyboard: tuple[int, TextIO],
) -> None:
    keys, reader = keyboard
    human = HumanBackend(input=reader, output=Typist(keys, b"half a th"))
    assert human.run(person(wait=0.2), [OPENING], ()).text == ""
    os.write(keys, b"\n")
    assert reader.readline() == "\n"


def test_a_person_whose_turn_went_by_is_asked_again(keyboard: tuple[int, TextIO]) -> None:
    keys, reader = keyboard
    screen = Typist(keys)
    human = HumanBackend(input=reader, output=screen)
    said = [OPENING]
    said.append(Message("john", human.run(person(wait=0.2), said, ()).text))
    said.append(Message("builder", "Anyone?"))
    screen.keys = b"Here now.\n\n"
    assert human.run(person(wait=0.2), said, ()).text == "Here now."


def test_without_a_wait_the_ask_names_no_time() -> None:
    _, shown = take("Ok.\n\n", [OPENING])
    assert "Send your first line" not in shown


def test_check_takes_a_wait_at_a_terminal_it_can_watch(keyboard: tuple[int, TextIO]) -> None:
    keys, reader = keyboard
    human = HumanBackend(input=reader, output=Typist(keys))
    human.check(person(wait=60))
    human.check(person(wait=0.5))


@pytest.mark.parametrize(
    "wait",
    [0, -1, True, "60", None, float("nan"), float("inf"), MAX_WAIT + 1, 10_000_000_000, 10**400],
)
def test_a_wait_is_a_number_of_seconds_above_zero(wait: object) -> None:
    spec = parse_spec(
        {"name": "john", "backend": "human", "instructions": "Hi.", "options": {"wait": wait}}
    )
    message = rf"john: 'options.wait' is a number of seconds above zero, up to {MAX_WAIT}"
    with pytest.raises(SpecError, match=message):
        HumanBackend(input=Terminal(""), output=Terminal()).check(spec)
    with pytest.raises(SpecError, match=message):
        take("x\n\n", [OPENING], spec)


def test_a_wait_on_a_stream_that_cant_be_watched_is_refused() -> None:
    human = HumanBackend(input=Terminal("Hello.\n\n"), output=Terminal())
    with pytest.raises(BackendUnavailable, match="john: standard input can't be watched"):
        human.check(person(wait=60))
    with pytest.raises(BackendUnavailable, match="john: standard input can't be watched"):
        human.run(person(wait=60), [OPENING], ())


def test_the_options_refused_name_the_ones_a_person_takes() -> None:
    with pytest.raises(SpecError, match="a person takes only 'show', 'wait' and 'multiline'"):
        take("x\n\n", [OPENING], person(shw=False))


def test_the_end_of_input_within_the_wait_means_the_person_has_gone(
    keyboard: tuple[int, TextIO],
) -> None:
    keys, reader = keyboard
    human = HumanBackend(input=reader, output=Typist(keys, b"\x04"))  # Ctrl-D
    with pytest.raises(TurnFailed, match="john: the input ended"):
        human.run(person(wait=30), [OPENING], ())
    with pytest.raises(TurnFailed, match="john: gone"):
        human.run(person(wait=30), [OPENING], ())


def test_the_longest_wait_is_taken(keyboard: tuple[int, TextIO]) -> None:
    keys, reader = keyboard
    HumanBackend(input=reader, output=Typist(keys)).check(person(wait=MAX_WAIT))


@pytest.mark.parametrize(
    ("wait", "said"), [(1, "1 second"), (120, "120 seconds"), (0.1234567, "0.1234567 seconds")]
)
def test_the_wait_is_shown_as_it_was_given(
    keyboard: tuple[int, TextIO], wait: float, said: str
) -> None:
    keys, reader = keyboard
    screen = Typist(keys, b"Ok.\n\n")
    HumanBackend(input=reader, output=screen).run(person(wait=wait), [OPENING], ())
    assert f"Send your first line within {said}, or it passes." in screen.getvalue()
