"""Reading specs: the shape, the defaults, what's refused."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_commons import AgentSpec, Capability, SpecError, parse_spec, read_spec
from agent_commons.spec import DEFAULT_BACKEND

MINIMAL = {"name": "a", "instructions": "Be brief."}


def test_minimal_spec_gets_the_defaults() -> None:
    spec = parse_spec(MINIMAL)
    assert spec == AgentSpec(name="a", instructions="Be brief.")
    assert spec.backend == DEFAULT_BACKEND
    assert spec.model is None
    assert spec.capabilities == ()
    assert dict(spec.options) == {}
    assert spec.folder is None


def test_full_spec_is_read() -> None:
    spec = parse_spec(
        {
            **MINIMAL,
            "backend": "scripted",
            "model": "anthropic:claude-sonnet-5-5",
            "description": "d",
            "capabilities": [
                {"MCP": {"url": "https://x/mcp", "id": "x"}},
                "Skills",
                {"Skills": None},
            ],
            "options": {"lines": ["one"]},
        }
    )
    assert spec.backend == "scripted"
    assert spec.model == "anthropic:claude-sonnet-5-5"
    assert spec.description == "d"
    assert spec.capabilities == (
        Capability("MCP", {"url": "https://x/mcp", "id": "x"}),
        Capability("Skills"),
        Capability("Skills"),
    )
    assert spec.options["lines"] == ["one"]


def test_schema_key_from_pydantic_ais_docs_is_accepted() -> None:
    spec = parse_spec({**MINIMAL, "$schema": "./agent.schema.json"})
    assert dict(spec.extra) == {"$schema": "./agent.schema.json"}


def test_pydantic_ai_fields_pass_through_in_extra() -> None:
    spec = parse_spec({**MINIMAL, "model_settings": {"max_tokens": 1}, "retries": 2})
    assert dict(spec.extra) == {"model_settings": {"max_tokens": 1}, "retries": 2}
    assert dict(parse_spec(MINIMAL).extra) == {}
    with pytest.raises(TypeError):
        spec.extra["retries"] = 3  # type: ignore[index]


def test_options_and_settings_are_read_only() -> None:
    spec = parse_spec({**MINIMAL, "options": {"k": 1}, "capabilities": [{"MCP": {"id": "x"}}]})
    with pytest.raises(TypeError):
        spec.options["k"] = 2  # type: ignore[index]
    with pytest.raises(TypeError):
        spec.capabilities[0].settings["id"] = "y"  # type: ignore[index]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "must be a mapping"),
        ({"instructions": "x"}, "no 'name'"),
        ({"name": "a"}, "no 'instructions'"),
        ({"name": "", "instructions": "x"}, "'name' must be a non-empty string"),
        ({"name": 3, "instructions": "x"}, "'name' must be a non-empty string"),
        ({**MINIMAL, "modle": "x"}, "keys this package doesn't know: modle"),
        ({**MINIMAL, "capabilities": "MCP"}, "'capabilities' must be a list"),
        ({**MINIMAL, "capabilities": [{"MCP": {}, "Skills": {}}]}, "must have one key"),
        ({**MINIMAL, "capabilities": [{"MCP": "x"}]}, "capabilities[0].MCP must be a mapping"),
        ({**MINIMAL, "capabilities": [{"MCP": {1: "x"}}]}, "key that isn't a string"),
        ({**MINIMAL, "options": [1]}, "'options' must be a mapping"),
        ({**MINIMAL, "backend": " "}, "'backend' must be a non-empty string"),
    ],
)
def test_bad_specs_are_refused(data: object, message: str) -> None:
    with pytest.raises(SpecError, match=message.replace("[", r"\[").replace("]", r"\]")):
        parse_spec(data)


def test_read_spec_keeps_the_path(tmp_path: Path) -> None:
    file = tmp_path / "agent.yaml"
    file.write_text("name: a\ninstructions: Be brief.\n", encoding="utf-8")
    spec = read_spec(file)
    assert spec.path == file.resolve()
    assert spec.folder == tmp_path.resolve()


def test_read_spec_reads_json_too(tmp_path: Path) -> None:
    file = tmp_path / "agent.json"
    file.write_text('{"name": "a", "instructions": "x"}', encoding="utf-8")
    assert read_spec(file).name == "a"


def test_read_spec_names_the_file_in_errors(tmp_path: Path) -> None:
    file = tmp_path / "agent.yaml"
    file.write_text("name: a\n", encoding="utf-8")
    with pytest.raises(SpecError, match=r"agent\.yaml: the spec has no 'instructions'"):
        read_spec(file)
    file.write_text("name: [\n", encoding="utf-8")
    with pytest.raises(SpecError, match="isn't valid YAML"):
        read_spec(file)
    with pytest.raises(SpecError, match="can't read"):
        read_spec(tmp_path / "missing.yaml")


def test_examples_parse() -> None:
    examples = Path(__file__).resolve().parents[1] / "examples"
    specs = {read_spec(f).name for f in examples.glob("*/agent.yaml")}
    assert specs == {"greeter", "skeptic"}
