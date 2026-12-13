"""What more than one shipped backend needs: the conversation as tagged text, a loop to run on."""

from __future__ import annotations

import asyncio
import concurrent.futures
import html
import os
import re
import shutil
from collections.abc import Coroutine, Mapping, Sequence
from pathlib import Path
from typing import Any

from opentelemetry import context as otel_context

from ..registry import BackendUnavailable
from ..spec import SpecError
from ..turn import Message

ANSWER_TIMEOUT = 900.0  # seconds a pod has to answer: its ask runs a model of its own
NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def tagged(message: Message) -> str:
    """One message in a tag naming its speaker, with any tag inside it escaped."""
    content = re.sub(r"<(/?message)", r"&lt;\1", message.content, flags=re.IGNORECASE)
    return f'<message from="{html.escape(message.speaker)}">\n{content}\n</message>'


def transcript(messages: Sequence[Message]) -> str:
    """The conversation as text, each message tagged, so no line of one can pass for another's."""
    return "\n\n".join(tagged(m) for m in messages)


def run_to_completion(work: Coroutine[Any, Any, Any]) -> Any:
    """Run a coroutine to the end on a loop of its own, which is closed afterwards.

    Here when this thread has no running loop; on a thread of its own when it has one (an async
    service, a notebook, a server built on top), since a loop can't be started inside another. The
    caller's trace goes with it either way. On a thread of its own the trace is all that goes: a
    context variable can hold something tied to the caller's loop, such as a client or a session.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(work)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_traced, otel_context.get_current(), work).result()


def _traced(caller: otel_context.Context, work: Coroutine[Any, Any, Any]) -> Any:
    """Run a coroutine to the end inside the caller's trace."""
    token = otel_context.attach(caller)
    try:
        return asyncio.run(work)
    finally:
        otel_context.detach(token)


def string_map(value: Any, what: str, where: str) -> dict[str, str]:
    """A spec's map of names to strings, such as headers or an environment, checked."""
    if not isinstance(value, Mapping) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise SpecError(f"{where}: {what!r} must map names to strings")
    return dict(value)


def from_spec_folder(path: str, folder: Path | None) -> str:
    """A path beginning ./ or ../ is relative to the spec's folder; anything else stays as it is."""
    if folder is None or not path.startswith(("./", "../")):
        return path
    return str((folder / path).resolve())


def runnable(command: str, who: str) -> str:
    """The command, when it's a program here; otherwise `BackendUnavailable`, naming `who`."""
    if shutil.which(command) is None:
        raise BackendUnavailable(f"{who}: can't run {command}: it isn't a program here")
    return command


def plain_name(value: str, where: str) -> str:
    """A name that goes into a tool's name, such as an MCP server's id, checked."""
    if not NAME_PATTERN.fullmatch(value):
        raise SpecError(
            f"{where}: {value!r} may hold only letters, digits, '_' and '-', "
            "the characters a tool's name may hold"
        )
    return value


def expanded(value: str, where: str) -> str:
    """A spec's value with each `${VAR}` and `${VAR:-default}` filled in from the environment.

    A variable that's set fills its place, even when it's empty; one that isn't takes its default,
    and with none the spec is refused, so a server isn't started without a key it was promised.
    """

    def fill(match: re.Match[str]) -> str:
        name, default = match.group(1), match.group(2)
        if name in os.environ:
            return os.environ[name]
        if default is None:
            raise SpecError(f"{where}: ${{{name}}} isn't set, and has no default")
        return default

    return VARIABLE.sub(fill, value)
