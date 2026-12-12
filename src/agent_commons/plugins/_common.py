"""What more than one shipped backend needs: the conversation as tagged text, a loop to run on."""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextvars
import html
import re
from collections.abc import Coroutine, Mapping, Sequence
from pathlib import Path
from typing import Any

from ..spec import SpecError
from ..turn import Message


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
    caller's context goes with it either way, the current trace span among it.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(work)
    context = contextvars.copy_context()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(context.run, asyncio.run, work).result()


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
