"""The command line."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from opentelemetry import trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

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


PARENT = f"00-{'ab' * 16}-{'cd' * 8}-01"
CALLER = SpanContext(0x5CA1AB1E << 96, 0x0DDBA11 << 32, False, TraceFlags(TraceFlags.SAMPLED))


def _claude_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variable: str = "TRACEPARENT"
) -> str | None:
    """Run a claude spec through the command; the variable Claude Code was started with."""
    record = tmp_path / "run.json"
    binary = fake_claude(tmp_path, result=result_event(), record=record, watch=(variable,))
    monkeypatch.setenv("AGENT_COMMONS_CLAUDE", binary)
    spec = tmp_path / "agent.yaml"
    spec.write_text("name: a\nbackend: claude\ninstructions: x\n", encoding="utf-8")
    assert main(["run", str(spec), "hi"]) == 0
    given: str | None = json.loads(record.read_text(encoding="utf-8"))["watched"][variable]
    return given


def test_run_starts_inside_the_trace_its_environment_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACEPARENT", PARENT)
    assert _claude_given(tmp_path, monkeypatch) == PARENT


def test_run_keeps_a_callers_span(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    caller = (
        f"00-{trace.format_trace_id(CALLER.trace_id)}-{trace.format_span_id(CALLER.span_id)}-01"
    )
    with trace.use_span(NonRecordingSpan(CALLER)):
        assert _claude_given(tmp_path, monkeypatch) == caller
    monkeypatch.setenv("TRACEPARENT", PARENT)
    with trace.use_span(NonRecordingSpan(CALLER)):
        assert _claude_given(tmp_path, monkeypatch) == caller


def test_run_with_no_trace_passes_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _claude_given(tmp_path, monkeypatch) is None


def test_run_takes_the_environments_trace_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACEPARENT", PARENT)
    monkeypatch.setenv("TRACESTATE", "vendor=kept")
    assert _claude_given(tmp_path, monkeypatch, "TRACESTATE") == "vendor=kept"


def test_run_reads_traceparent_as_w3c_whatever_the_propagators(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from opentelemetry import propagate
    from opentelemetry.propagators.composite import CompositePropagator

    monkeypatch.setattr(propagate, "_HTTP_TEXT_FORMAT", CompositePropagator([]))  # as under `none`
    monkeypatch.setenv("TRACEPARENT", PARENT)
    assert _claude_given(tmp_path, monkeypatch) == PARENT


def test_a_propagator_that_isnt_installed_doesnt_stop_the_command() -> None:
    env = {**os.environ, "OTEL_PROPAGATORS": "b3"}
    done = subprocess.run(
        [sys.executable, "-m", "agent_commons.cli", "backends"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "claude" in done.stdout


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_run_on_a_human_spec_prints_what_the_person_typed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = tmp_path / "john.yaml"
    spec.write_text("name: john\nbackend: human\ninstructions: Answer.\n", encoding="utf-8")
    monkeypatch.setattr("sys.stdin", _Terminal("Hello back.\n\n"))
    screen = _Terminal()
    monkeypatch.setattr("sys.stderr", screen)
    assert main(["run", str(spec), "welcome", "--as", "host"]) == 0
    assert capsys.readouterr().out == "Hello back.\n"
    assert "host: welcome" in screen.getvalue()


def test_check_refuses_a_human_spec_with_no_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = tmp_path / "john.yaml"
    spec.write_text("name: john\nbackend: human\ninstructions: Answer.\n", encoding="utf-8")
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert main(["check", str(spec)]) == 1
    assert "isn't a terminal" in capsys.readouterr().err
