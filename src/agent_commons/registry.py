"""The backend registry: what runs an agent, found by entry point.

A backend is any object with a `name` and a `run`, and optionally a `check(spec, tools)` that
raises what `run` would for a spec with those tools granted, without running anything: `SpecError`
for the spec, `BackendUnavailable` for what's missing here.
Packages register one under the entry point group `agent_commons.backends`, the name as the key and
a class or factory taking no arguments as the value. `backends()` reads the group once per process.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import cache
from importlib.metadata import entry_points
from typing import Protocol, runtime_checkable

from .spec import AgentSpec, Capability
from .turn import Message, Turn

ENTRY_POINT_GROUP = "agent_commons.backends"


@runtime_checkable
class Backend(Protocol):
    """What runs an agent for one turn."""

    @property
    def name(self) -> str:
        """The name a spec's `backend` field uses."""
        ...

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """Run the agent the spec describes on the messages so far, with these tools on offer.

        `tools` are capabilities granted for this turn beyond the spec's own: the conversation's
        actions, say. A backend that can't offer tools ignores them.
        """
        ...


class BackendUnavailable(RuntimeError):
    """A backend is installed but can't run: a dependency it needs is missing, say."""


class TurnFailed(RuntimeError):
    """A backend ran the agent, and the run failed: an error result, a timeout, a crash."""


class UnknownBackend(LookupError):
    """A spec names a backend no installed package provides."""

    def __init__(self, name: str, known: Sequence[str]) -> None:
        self.name = name
        self.known = tuple(known)
        listed = ", ".join(self.known) if self.known else "none"
        super().__init__(f"no backend named {name!r} is installed (installed: {listed})")


@cache
def backends() -> dict[str, Backend]:
    """Every installed backend by name. A plugin that fails to load is skipped, not fatal."""
    found: dict[str, Backend] = {}
    for entry in entry_points(group=ENTRY_POINT_GROUP):
        try:
            factory = entry.load()
            candidate = factory()
        except Exception:  # a broken plugin mustn't take the others down
            continue
        if isinstance(candidate, Backend):
            found[entry.name] = candidate
    return found


def check_spec(spec: AgentSpec, tools: Sequence[Capability] = ()) -> Backend:
    """The backend a spec names, once it has said the spec can run with these tools granted.

    Raises what `run` would before it ran anything. `tools` are the turn's, as `run` takes them.
    """
    found = backend(spec.backend)
    check = getattr(found, "check", None)
    if callable(check):
        check(spec, tools)
    return found


def backend(name: str) -> Backend:
    """The installed backend with this name, or `UnknownBackend`."""
    try:
        return backends()[name]
    except KeyError:
        raise UnknownBackend(name, sorted(backends())) from None
