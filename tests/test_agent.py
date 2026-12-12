"""Loading an agent and running it."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_commons import Capability, Message, UnknownBackend, agent_from, load, parse_spec
from conftest import RecordingBackend

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_load_builds_the_agent_on_the_spec_backend() -> None:
    agent = load(EXAMPLES / "greeter" / "agent.yaml")
    assert agent.name == "greeter"
    assert agent.backend.name == "scripted"
    assert agent.run([Message("host", "welcome")]).text == "Hello, everyone."


def test_load_refuses_a_backend_that_isnt_installed(tmp_path: Path) -> None:
    spec = tmp_path / "agent.yaml"
    spec.write_text("name: a\ninstructions: x\nbackend: nope\n", encoding="utf-8")
    with pytest.raises(UnknownBackend, match="'nope'"):
        load(spec)


def test_the_skeptic_example_loads_on_pydantic_ai() -> None:
    assert load(EXAMPLES / "skeptic" / "agent.yaml").backend.name == "pydantic-ai"


def test_using_overrides_the_spec_backend(recording: RecordingBackend) -> None:
    agent = load(EXAMPLES / "skeptic" / "agent.yaml", using=recording)
    tools = [Capability("MCP", {"id": "pod"})]
    turn = agent.run([Message("host", "hi")], tools)
    assert turn.text == "noted"
    spec, messages, granted = recording.calls[0]
    assert spec.name == "skeptic"
    assert messages == (Message("host", "hi"),)
    assert granted == tuple(tools)


def test_agent_from_a_parsed_spec(recording: RecordingBackend) -> None:
    agent = agent_from(parse_spec({"name": "a", "instructions": "x"}), using=recording)
    assert agent.run([]).text == "noted"
