"""The `pod` backend: a context pod takes its turn by answering the conversation through its `ask`.

    name: shop-data
    backend: pod
    instructions: Answer from the shop's own figures, in two sentences.
    options:
      pod: ../pods/shop-data        # the pod's folder, relative to the spec; pod-server starts it
      command: pod-server           # what starts it, when it isn't pod-server on the PATH
      env: {POD_MODEL: haiku}       # added to this process's environment for the server
      timeout: 900                  # seconds before the turn fails

or, for a pod server already running over HTTP, `url` (and `headers`) in place of `pod`, `command`
and `env`.

The pod is reached over MCP, as any agent reaches one, and no context-pods code is imported. Its
`ask` gets one question: the spec's instructions, the conversation so far with each message in a tag
naming its speaker, and a request for the pod's next message. The answer is the turn. What the pod
did to reach it (its sources, its model, its tokens) stays inside the pod, so the turn reports no
actions and no usage. A server started over stdio lives for the turn; one over HTTP is only
connected to.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from ..registry import BackendUnavailable, TurnFailed
from ..spec import AgentSpec, Capability, SpecError
from ..turn import Message, Turn
from ._common import run_to_completion, string_map, transcript

NAME = "pod"
DEFAULT_COMMAND = "pod-server"
DEFAULT_TIMEOUT = 900.0

QUESTION = """{instructions}

You are {name}, one of several participants in a conversation. The conversation so far, each \
message in a <message from="speaker"> tag:

{transcript}

Write your next message in the conversation, as {name}, from what you know. Only the message, \
with no name or tag around it."""
OPENING = """{instructions}

You are {name}, one of several participants in a conversation that hasn't started. Write its first \
message, from what you know. Only the message, with no name or tag around it."""


@dataclass(frozen=True)
class Settings:
    """Where the pod is and how long it has, checked."""

    timeout: float
    folder: Path | None = None
    command: str = DEFAULT_COMMAND
    env: dict[str, str] = field(default_factory=dict)
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def where(self) -> str:
        """The pod, as an error names it."""
        return self.url or f"the pod in {self.folder}"


def settings_for(spec: AgentSpec) -> Settings:
    """Check the spec's options for this backend."""
    name, options = spec.name, spec.options
    if spec.capabilities:
        raise SpecError(
            f"{name}: a pod brings its own tools; the {NAME} backend takes no capabilities"
        )
    pod, url = options.get("pod"), options.get("url")
    if (pod is None) == (url is None):
        raise SpecError(
            f"{name}: options needs 'pod', the pod's folder, or 'url', a pod server over HTTP, "
            "and not both"
        )
    timeout = options.get("timeout", DEFAULT_TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, int | float) or timeout <= 0:
        raise SpecError(f"{name}: options.timeout must be a number of seconds above zero")
    if url is not None:
        if not isinstance(url, str):
            raise SpecError(f"{name}: options.url must be a string")
        for key in ("command", "env"):
            if key in options:
                raise SpecError(
                    f"{name}: options.{key} is for a pod started here, with options.pod"
                )
        headers = string_map(options.get("headers", {}), "options.headers", name)
        return Settings(float(timeout), url=url, headers=headers)
    if not isinstance(pod, str):
        raise SpecError(
            f"{name}: options.pod must be a string, the pod's folder relative to the spec"
        )
    if "headers" in options:
        raise SpecError(f"{name}: options.headers is for a pod server over HTTP, with options.url")
    folder = (Path(pod) if spec.folder is None else spec.folder / pod).resolve()
    if not (folder / "POD.md").is_file():
        raise SpecError(f"{name}: no POD.md in {folder}; options.pod names a pod's folder")
    command = options.get("command", DEFAULT_COMMAND)
    if not isinstance(command, str):
        raise SpecError(f"{name}: options.command must be a string")
    env = string_map(options.get("env", {}), "options.env", name)
    return Settings(float(timeout), folder=folder, command=command, env=env)


def question(spec: AgentSpec, messages: Sequence[Message]) -> str:
    """What the pod is asked for its turn."""
    if not messages:
        return OPENING.format(instructions=spec.instructions, name=spec.name)
    return QUESTION.format(
        instructions=spec.instructions, name=spec.name, transcript=transcript(messages)
    )


class _NotAPod(Exception):
    def __init__(self, tools: list[str]) -> None:
        super().__init__(", ".join(tools) or "nothing")


async def _ask_in(session: Any, text: str, timeout: float) -> tuple[str, bool]:
    from mcp.types import CallToolResult, TextContent

    await session.initialize()
    tools = {t.name: t for t in (await session.list_tools()).tools}
    if "ask" not in tools:
        raise _NotAPod(sorted(tools))
    schema = tools["ask"].input_schema or {}
    names = list(schema.get("required") or []) or list(schema.get("properties") or {})
    arguments = {names[0]: text} if names else {}
    result = await session.call_tool("ask", arguments, read_timeout_seconds=timeout)
    if not isinstance(result, CallToolResult):
        return "the pod's ask wanted more than an answer", True
    said = "\n".join(c.text for c in result.content if isinstance(c, TextContent))
    return said, bool(result.is_error)


async def _ask(settings: Settings, text: str, errors: TextIO) -> tuple[str, bool]:
    from mcp import ClientSession

    async with asyncio.timeout(settings.timeout):
        if settings.url is None:
            from mcp import StdioServerParameters
            from mcp.client.stdio import stdio_client

            params = StdioServerParameters(
                command=settings.command,
                args=[str(settings.folder)],
                env={**os.environ, **settings.env},
            )
            async with (
                stdio_client(params, errlog=errors) as (read, write),
                ClientSession(read, write) as session,
            ):
                return await _ask_in(session, text, settings.timeout)
        import httpx2
        from mcp.client.streamable_http import streamable_http_client

        client = httpx2.AsyncClient(
            headers=settings.headers, timeout=httpx2.Timeout(30.0, read=settings.timeout + 30)
        )
        async with (
            client,
            streamable_http_client(settings.url, http_client=client, terminate_on_close=False) as (
                read,
                write,
            ),
            ClientSession(read, write) as session,
        ):
            return await _ask_in(session, text, settings.timeout)


def _innermost(error: BaseException) -> BaseException:
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return error


def _runnable(command: str, name: str) -> None:
    if shutil.which(command) is None:
        raise BackendUnavailable(f"{name}: can't run {command}: it isn't a program here")


class PodBackend:
    """Asks a context pod, over MCP, for its next message in the conversation."""

    name = NAME

    def check(self, spec: AgentSpec) -> None:
        """Refuse a spec this backend can't run, and say when the pod's server can't be started."""
        settings = settings_for(spec)
        if settings.url is None:
            _runnable(settings.command, spec.name)

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """One turn: the conversation goes to the pod's `ask`, and its answer comes back.

        `tools` are left out: a pod brings its own.
        """
        del tools
        settings = settings_for(spec)
        if settings.url is None:
            _runnable(settings.command, spec.name)
        with tempfile.TemporaryFile("w+", encoding="utf-8") as errors:
            try:
                said, failed = run_to_completion(_ask(settings, question(spec, messages), errors))
            except ImportError as error:
                raise BackendUnavailable(
                    f"the {NAME} backend needs the mcp package: pip install 'agentcommons[pod]'"
                ) from error
            except Exception as error:
                raise _failure(spec.name, settings, _innermost(error), errors) from error
        if failed:
            raise TurnFailed(f"{spec.name}: {settings.where} failed: {said or 'no word why'}")
        return Turn(text=said, model=spec.model)


def _failure(name: str, settings: Settings, error: BaseException, errors: TextIO) -> Exception:
    if isinstance(error, _NotAPod):
        return SpecError(f"{name}: {settings.where} isn't a pod: it has no ask tool, only {error}")
    if isinstance(error, TimeoutError):
        return TurnFailed(f"{name}: no reply within {settings.timeout:g} seconds")
    if isinstance(error, OSError) and settings.url is None:
        return BackendUnavailable(
            f"{name}: can't start {settings.command}: {error.strerror or error}"
        )
    errors.seek(0)
    said = errors.read().strip()[-500:]
    return TurnFailed(f"{name}: {settings.where} failed: {said or error or type(error).__name__}")
