"""What the shipped backends share."""

from __future__ import annotations

import asyncio
import contextvars

import pytest
from opentelemetry import trace
from opentelemetry.trace import NonRecordingSpan, SpanContext

from agent_commons import SpecError
from agent_commons.plugins._common import expanded, plain_name, run_to_completion

SPAN = SpanContext(trace_id=0xAB << 120, span_id=0xCD << 56, is_remote=False)
WHO: contextvars.ContextVar[str] = contextvars.ContextVar("who", default="nobody")


async def _seen() -> tuple[int, str]:
    return trace.get_current_span().get_span_context().span_id, WHO.get()


def test_on_a_worker_thread_only_the_callers_trace_goes_with_the_work() -> None:
    async def host() -> tuple[int, str]:
        WHO.set("the host")
        with trace.use_span(NonRecordingSpan(SPAN)):
            seen: tuple[int, str] = run_to_completion(_seen())  # a loop is running: a thread
            assert trace.get_current_span().get_span_context() == SPAN
            return seen

    assert asyncio.run(host()) == (SPAN.span_id, "nobody")


def test_here_the_work_runs_in_the_callers_context() -> None:
    token = WHO.set("the caller")
    try:
        with trace.use_span(NonRecordingSpan(SPAN)):
            assert run_to_completion(_seen()) == (SPAN.span_id, "the caller")
    finally:
        WHO.reset(token)


def test_expanded_fills_in_each_variable_and_leaves_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("A_KEY", "k")
    monkeypatch.setenv("EMPTY", "")
    monkeypatch.delenv("UNSET", raising=False)
    assert expanded("${A_KEY}-${UNSET:-d}-${EMPTY:-d}-$A_KEY-${", "w") == "k-d--$A_KEY-${"
    with pytest.raises(SpecError, match=r"^w: \$\{UNSET\} isn't set, and has no default$"):
        expanded("${UNSET}", "w")


def test_plain_name_refuses_what_a_tools_name_cant_hold() -> None:
    assert plain_name("records-2_b", "w") == "records-2_b"
    with pytest.raises(SpecError, match=r"^w: 'a.b' may hold only letters"):
        plain_name("a.b", "w")
