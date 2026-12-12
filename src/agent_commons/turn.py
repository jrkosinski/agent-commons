"""What goes into an agent and what comes out: messages in, a turn out."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Message:
    """One thing said so far, by whom.

    `speaker` is a name: another agent's, the agent's own, or whoever opened the conversation. A
    backend maps speakers to its model's roles itself (its own name to the assistant, the rest to
    the user, say), since a conversation among several agents has no fixed roles.
    """

    speaker: str
    content: str


@dataclass(frozen=True)
class Action:
    """One tool call the agent made during its turn, with what came back."""

    tool: str
    input: Any = None
    output: Any = None
    ok: bool = True


@dataclass(frozen=True)
class Usage:
    """Tokens the turn spent, as the backend reported them; zero when it reports none."""

    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        """Input plus output."""
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True)
class Turn:
    """What an agent produced when its turn came."""

    text: str
    actions: tuple[Action, ...] = ()
    usage: Usage = Usage()
    model: str | None = None
