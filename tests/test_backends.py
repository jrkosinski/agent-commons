"""The backend registry and the scripted backend."""

from __future__ import annotations

from importlib.metadata import EntryPoint

import pytest

from agent_commons import Message, SpecError, UnknownBackend, backend, backends, parse_spec
from agent_commons.backends.scripted import ScriptedBackend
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
            EntryPoint("scripted", "agent_commons.backends.scripted:ScriptedBackend", group),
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
