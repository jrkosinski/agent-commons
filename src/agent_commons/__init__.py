"""Builds an agent from one YAML spec and runs it for a turn, whatever runs it underneath.

    agent = load("agents/skeptic/agent.yaml")
    turn = agent.run(messages)

The spec is pydantic-ai's `AgentSpec` shape with one field added, `backend`, naming what runs the
agent. Backends are plugins found by entry point; this package ships `scripted`, which replays lines
from the spec and calls no model, `pydantic-ai`, pydantic-ai's own `Agent.from_spec` on any
model it knows (the `pydantic-ai` extra), `claude`, headless Claude Code, `pod`, a context pod
answering through its `ask` (the `pod` extra), and `human`, a person typing at the terminal.
"""

from __future__ import annotations

from importlib.metadata import version

from .agent import Agent, agent_from, load
from .registry import (
    Backend,
    BackendUnavailable,
    TurnFailed,
    UnknownBackend,
    backend,
    backends,
    check_spec,
)
from .spec import AgentSpec, Capability, SpecError, parse_spec, read_spec
from .turn import Action, Message, Turn, Usage

__version__ = version("agents-commons")

__all__ = [
    "Action",
    "Agent",
    "AgentSpec",
    "Backend",
    "BackendUnavailable",
    "Capability",
    "Message",
    "SpecError",
    "Turn",
    "TurnFailed",
    "UnknownBackend",
    "Usage",
    "__version__",
    "agent_from",
    "backend",
    "backends",
    "check_spec",
    "load",
    "parse_spec",
    "read_spec",
]
