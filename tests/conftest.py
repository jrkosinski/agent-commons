"""Shared test fixtures."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import pytest

from agent_commons import AgentSpec, Capability, Message, Turn


@dataclass
class RecordingBackend:
    """A backend that remembers what it was asked and answers with a fixed text."""

    reply: str = "noted"
    name: str = "recording"
    calls: list[tuple[AgentSpec, tuple[Message, ...], tuple[Capability, ...]]] = field(
        default_factory=list
    )

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """Remember the call and reply."""
        self.calls.append((spec, tuple(messages), tuple(tools)))
        return Turn(text=self.reply)


@pytest.fixture
def recording() -> RecordingBackend:
    return RecordingBackend()


@pytest.fixture(autouse=True)
def _no_trace_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """A trace the shell has, set aside: a Bash command Claude Code runs while tracing has one."""
    for name in ("TRACEPARENT", "TRACESTATE", "BAGGAGE", "POD_TRACE_ID", "POD_PARENT_SPAN"):
        monkeypatch.delenv(name, raising=False)
