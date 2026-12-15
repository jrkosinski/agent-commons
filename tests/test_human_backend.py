"""The human backend: a person types the turn at the terminal."""

from __future__ import annotations

import io
from collections.abc import Sequence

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
from agent_commons.plugins.human import HumanBackend


class Terminal(io.StringIO):
    """What the person types, at a terminal."""

    def isatty(self) -> bool:
        """Say it's a terminal."""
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
    shown = io.StringIO()
    turn = HumanBackend(input=Terminal(typed), output=shown).run(spec or person(), messages, tools)
    return turn.text, shown.getvalue()


OPENING = Message("host", "What should we build next?")


def test_human_is_installed() -> None:
    assert backend("human").name == "human"


def test_the_lines_up_to_a_blank_line_are_the_turn() -> None:
    typed = Terminal("Ship it.\n  Then measure.\n\nnot read\n")
    said = HumanBackend(input=typed, output=io.StringIO()).run(person(), [OPENING], ())
    assert said.text == "Ship it.\n  Then measure."
    assert said.model == "human"
    assert said.usage.total_tokens == 0
    assert said.actions == ()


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
    assert "builder: One.\nTwo.\n" in shown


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
        HumanBackend(input=Terminal(""), output=io.StringIO()).check(spec)
    with pytest.raises(SpecError, match=r"'options\.show'"):
        take("x\n\n", [OPENING], spec)


def test_tools_granted_for_the_turn_are_left_out() -> None:
    server = Capability("MCP", {"id": "records", "command": "pod-server"})
    text, shown = take("Noted.\n\n", [OPENING], tools=[server])
    assert text == "Noted."
    assert "records" not in shown
    HumanBackend(input=Terminal(""), output=io.StringIO()).check(person(), [server])


def test_check_passes_at_a_terminal() -> None:
    HumanBackend(input=Terminal(""), output=io.StringIO()).check(person())


def test_with_no_terminal_check_and_run_refuse_and_nothing_is_read() -> None:
    piped = io.StringIO("typed by no one\n\n")
    human = HumanBackend(input=piped, output=io.StringIO())
    with pytest.raises(BackendUnavailable, match="john: standard input isn't a terminal"):
        human.check(person())
    with pytest.raises(BackendUnavailable, match="isn't a terminal"):
        human.run(person(), [OPENING], ())
    assert piped.tell() == 0


def test_the_streams_default_to_the_programs_own(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", Terminal("From the keyboard.\n\n"))
    turn = HumanBackend().run(person(), [OPENING], ())
    assert turn.text == "From the keyboard."
    out, err = capsys.readouterr()
    assert out == ""
    assert "john, your turn." in err
