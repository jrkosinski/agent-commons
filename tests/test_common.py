"""What the shipped backends share."""

from __future__ import annotations

import asyncio
import contextvars

from agent_commons.plugins._common import run_to_completion

WHO: contextvars.ContextVar[str] = contextvars.ContextVar("who", default="nobody")


async def _who() -> str:
    return WHO.get()


def test_the_callers_context_reaches_the_work_on_a_worker_thread() -> None:
    async def host() -> str:
        WHO.set("the host")
        who: str = run_to_completion(_who())  # a loop is running, so the work goes to a thread
        return who

    assert asyncio.run(host()) == "the host"


def test_the_callers_context_reaches_the_work_here() -> None:
    token = WHO.set("the caller")
    try:
        assert run_to_completion(_who()) == "the caller"
    finally:
        WHO.reset(token)
