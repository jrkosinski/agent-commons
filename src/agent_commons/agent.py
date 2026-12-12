"""An agent: a spec and the backend that runs it, behind one call."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .registry import Backend, backend
from .spec import AgentSpec, Capability, read_spec
from .turn import Message, Turn


@dataclass(frozen=True)
class Agent:
    """One agent, ready to take a turn."""

    spec: AgentSpec
    backend: Backend

    @property
    def name(self) -> str:
        """The spec's name."""
        return self.spec.name

    def run(self, messages: Sequence[Message], tools: Sequence[Capability] = ()) -> Turn:
        """Take a turn on the messages so far."""
        return self.backend.run(self.spec, tuple(messages), tuple(tools))


def agent_from(spec: AgentSpec, *, using: Backend | None = None) -> Agent:
    """An agent for a spec, on the backend it names, or on `using` when given."""
    return Agent(spec, using if using is not None else backend(spec.backend))


def load(path: str | Path, *, using: Backend | None = None) -> Agent:
    """Read a spec file and build its agent."""
    return agent_from(read_spec(path), using=using)
