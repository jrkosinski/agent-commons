"""The command line."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_commons.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
GREETER = str(EXAMPLES / "greeter" / "agent.yaml")
SKEPTIC = str(EXAMPLES / "skeptic" / "agent.yaml")


def test_check_reports_each_spec(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    broken = tmp_path / "broken.yaml"
    broken.write_text("name: b\n", encoding="utf-8")
    assert main(["check", GREETER, SKEPTIC, str(broken)]) == 1
    out, err = capsys.readouterr()
    assert "greeter, backend scripted" in out
    assert "skeptic" not in out
    assert "no backend named 'pydantic-ai'" in err
    assert "broken.yaml" in err
    assert "no 'instructions'" in err


def test_check_passes_when_every_spec_can_run(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", GREETER]) == 0
    assert "on " not in capsys.readouterr().out  # the greeter names no model


def test_backends_lists_what_is_installed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["backends"]) == 0
    assert "scripted\tagent_commons.backends.scripted.ScriptedBackend" in capsys.readouterr().out


def test_run_prints_the_reply(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", GREETER, "welcome", "--as", "host"]) == 0
    assert capsys.readouterr().out == "Hello, everyone.\n"


def test_run_reports_a_spec_that_cannot_run(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", SKEPTIC, "hi"]) == 1
    assert "pydantic-ai" in capsys.readouterr().err
