"""The command line."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_commons.cli import main
from fake_claude import fake_claude, result_event

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
GREETER = str(EXAMPLES / "greeter" / "agent.yaml")
SKEPTIC = str(EXAMPLES / "skeptic" / "agent.yaml")


def test_check_reports_each_spec(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a stand-in; nothing is called")
    broken = tmp_path / "broken.yaml"
    broken.write_text("name: b\n", encoding="utf-8")
    nope = tmp_path / "nope.yaml"
    nope.write_text("name: n\ninstructions: x\nbackend: nope\n", encoding="utf-8")
    assert main(["check", GREETER, SKEPTIC, str(nope), str(broken)]) == 1
    out, err = capsys.readouterr()
    assert "greeter, backend scripted" in out
    assert "skeptic, backend pydantic-ai on anthropic:claude-opus-5-5" in out
    assert "no backend named 'nope'" in err
    assert "broken.yaml" in err
    assert "no 'instructions'" in err


def test_check_refuses_a_model_whose_provider_has_no_key(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert main(["check", SKEPTIC]) == 1
    assert "skeptic: Set the `ANTHROPIC_API_KEY` environment variable" in capsys.readouterr().err


def test_check_refuses_a_spec_the_backend_would_refuse(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = tmp_path / "agent.yaml"
    spec.write_text("name: a\ninstructions: x\n", encoding="utf-8")  # pydantic-ai, no model
    assert main(["check", str(spec)]) == 1
    assert "needs 'model'" in capsys.readouterr().err


def test_run_reports_pydantic_ais_own_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = tmp_path / "agent.yaml"
    spec.write_text("name: a\ninstructions: x\nmodel: gibberish\n", encoding="utf-8")
    assert main(["run", str(spec), "hi"]) == 1
    assert "a: Unknown model: gibberish" in capsys.readouterr().err


def test_check_passes_when_every_spec_can_run(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", GREETER]) == 0
    assert "on " not in capsys.readouterr().out  # the greeter names no model


def test_backends_lists_what_is_installed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["backends"]) == 0
    assert "scripted\tagent_commons.plugins.scripted.ScriptedBackend" in capsys.readouterr().out


def test_run_prints_the_reply(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", GREETER, "welcome", "--as", "host"]) == 0
    assert capsys.readouterr().out == "Hello, everyone.\n"


def test_run_reports_a_spec_that_cannot_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nope = tmp_path / "nope.yaml"
    nope.write_text("name: n\ninstructions: x\nbackend: nope\n", encoding="utf-8")
    assert main(["run", str(nope), "hi"]) == 1
    assert "no backend named 'nope'" in capsys.readouterr().err


def test_run_reports_a_backend_that_cannot_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = tmp_path / "agent.yaml"
    spec.write_text("name: a\ninstructions: x\n", encoding="utf-8")  # pydantic-ai, no model
    assert main(["run", str(spec), "hi"]) == 1
    assert "needs 'model'" in capsys.readouterr().err


def test_run_starts_inside_the_trace_its_environment_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "run.json"
    binary = fake_claude(tmp_path, result=result_event(), record=record, watch=("TRACEPARENT",))
    monkeypatch.setenv("AGENT_COMMONS_CLAUDE", binary)
    parent = f"00-{'ab' * 16}-{'cd' * 8}-01"
    monkeypatch.setenv("TRACEPARENT", parent)
    spec = tmp_path / "agent.yaml"
    spec.write_text("name: a\nbackend: claude\ninstructions: x\n", encoding="utf-8")
    assert main(["run", str(spec), "hi"]) == 0
    assert json.loads(record.read_text(encoding="utf-8"))["watched"] == {"TRACEPARENT": parent}
