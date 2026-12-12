"""Builds an agent from one YAML spec and runs it for a turn, whatever runs it underneath.

    agent = load("agents/skeptic/agent.yaml")
    turn = agent.run(messages)

The spec is pydantic-ai's `AgentSpec` shape with one field added, `backend`, naming what runs the
agent. Backends are plugins found by entry point; this package ships `scripted`, which replays lines
from the spec and calls no model.
"""

from __future__ import annotations

from importlib.metadata import version

from .agent import Agent, agent_from, load
from .registry import Backend, UnknownBackend, backend, backends
from .spec import AgentSpec, Capability, SpecError, parse_spec, read_spec
from .turn import Action, Message, Turn, Usage

__version__ = version("agentcommons")

__all__ = [
    "Action",
    "Agent",
    "AgentSpec",
    "Backend",
    "Capability",
    "Message",
    "SpecError",
    "Turn",
    "UnknownBackend",
    "Usage",
    "__version__",
    "agent_from",
    "backend",
    "backends",
    "load",
    "parse_spec",
    "read_spec",
]
