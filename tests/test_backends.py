"""The backend registry and the scripted backend."""

from __future__ import annotations

from collections.abc import Sequence
from importlib.metadata import EntryPoint
from typing import Any

import pytest

from agent_commons import (
    AgentSpec,
    Capability,
    Message,
    SpecError,
    Turn,
    UnknownBackend,
    backend,
    backends,
    parse_spec,
)
from agent_commons.plugins.scripted import ScriptedBackend
from agent_commons.registry import ENTRY_POINT_GROUP


def test_scripted_is_installed() -> None:
    assert backend("scripted").name == "scripted"
    assert "scripted" in backends()


def test_unknown_backend_names_the_installed_ones() -> None:
    with pytest.raises(UnknownBackend, match=r"no backend named 'nope'.*installed: .*scripted"):
        backend("nope")
    error = UnknownBackend("x", [])
    assert error.known == ()
    assert "installed: none" in str(error)


def test_a_broken_plugin_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    import agent_commons.registry as module

    def fake_entry_points(*, group: str) -> list[EntryPoint]:
        assert group == ENTRY_POINT_GROUP
        return [
            EntryPoint("broken", "agent_commons.no_such_module:Thing", group),
            EntryPoint("not_a_backend", "builtins:object", group),
            EntryPoint("scripted", "agent_commons.plugins.scripted:ScriptedBackend", group),
        ]

    monkeypatch.setattr(module, "entry_points", fake_entry_points)
    module.backends.cache_clear()
    try:
        assert sorted(module.backends()) == ["scripted"]
    finally:
        module.backends.cache_clear()


def scripted(lines: list[str], **options: object) -> object:
    return parse_spec(
        {
            "name": "g",
            "backend": "scripted",
            "instructions": "x",
            "options": {"lines": lines, **options},
        }
    )


def test_scripted_says_its_lines_in_order_then_repeats_the_last() -> None:
    spec = scripted(["one", "two"])
    run = ScriptedBackend().run
    history: list[Message] = [Message("host", "begin")]
    said = []
    for _ in range(4):
        turn = run(spec, history, ())  # type: ignore[arg-type]
        said.append(turn.text)
        history.append(Message("g", turn.text))
        history.append(Message("other", "hm"))
    assert said == ["one", "two", "two", "two"]
    assert turn.model == "scripted"
    assert turn.actions == ()
    assert turn.usage.total_tokens == 0


def test_scripted_wraps_when_asked() -> None:
    spec = scripted(["one", "two"], wrap=True)
    history = [Message("g", "one"), Message("g", "two")]
    assert ScriptedBackend().run(spec, history, ()).text == "one"  # type: ignore[arg-type]


@pytest.mark.parametrize("options", [{}, {"lines": []}, {"lines": "one"}, {"lines": [1]}])
def test_scripted_needs_lines(options: dict[str, object]) -> None:
    spec = parse_spec({"name": "g", "backend": "scripted", "instructions": "x", "options": options})
    with pytest.raises(SpecError, match=r"needs 'options\.lines'"):
        ScriptedBackend().run(spec, [], ())
    with pytest.raises(SpecError, match=r"needs 'options\.lines'"):
        ScriptedBackend().check(spec)


def test_scripted_check_passes_lines() -> None:
    ScriptedBackend().check(scripted(["one"]))  # type: ignore[arg-type]


class Checking:
    """A backend that notes the tools each check was given."""

    name = "checking"

    def __init__(self) -> None:
        self.checked: list[tuple[Capability, ...]] = []

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """Never asked to here."""
        raise AssertionError((spec, messages, tools))

    def check(self, spec: AgentSpec, tools: Sequence[Capability]) -> None:
        """Note the tools."""
        del spec
        self.checked.append(tuple(tools))


def test_check_spec_passes_a_backend_with_no_check(
    monkeypatch: pytest.MonkeyPatch, recording: Any
) -> None:
    import agent_commons.registry as module

    monkeypatch.setattr(module, "backend", {"recording": recording}.__getitem__)
    spec = parse_spec({"name": "a", "backend": "recording", "instructions": "x"})
    assert module.check_spec(spec) is recording


def test_check_spec_gives_the_check_the_turns_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    import agent_commons.registry as module

    found = Checking()
    monkeypatch.setattr(module, "backend", {"checking": found}.__getitem__)
    spec = parse_spec({"name": "a", "backend": "checking", "instructions": "x"})
    granted = parse_spec(
        {
            "name": "t",
            "instructions": "x",
            "capabilities": [{"MCP": {"id": "w", "url": "https://w"}}],
        }
    ).capabilities
    assert module.check_spec(spec, granted) is found
    assert module.check_spec(spec) is found
    assert found.checked == [tuple(granted), ()]
