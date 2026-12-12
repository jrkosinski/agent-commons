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

When the turn runs inside an OpenTelemetry span, the pod joins its trace: its server gets the
span's trace id and span id as POD_TRACE_ID and POD_PARENT_SPAN, the variables context-pods reads,
or, over HTTP, in the `x-pod-call` header a running pod server reads them from. The trace is the
span's alone: a spec can't set it, and a pod started here doesn't inherit one from this process.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import shutil
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO, cast

from opentelemetry import trace

from ..registry import BackendUnavailable, TurnFailed
from ..spec import AgentSpec, Capability, SpecError
from ..turn import Message, Turn
from ._common import (
    ANSWER_TIMEOUT,
    from_spec_folder,
    run_to_completion,
    string_map,
    transcript,
)

NAME = "pod"
DEFAULT_COMMAND = "pod-server"
DEFAULT_TIMEOUT = ANSWER_TIMEOUT
OPTIONS = frozenset({"pod", "url", "command", "env", "headers", "timeout"})
MODEL_ENV = "POD_MODEL"  # what pod-server reads for the model its ask runs on
NEEDS_EXTRA = f"the {NAME} backend needs the mcp package: pip install 'agentcommons[pod]'"
CALL_HEADER = "x-pod-call"  # where a running pod server reads a call's own values, as JSON
TRACE = ("POD_TRACE_ID", "POD_PARENT_SPAN")  # what context-pods reads a call's trace from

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
    model: str | None = None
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
    unknown = sorted(set(options) - OPTIONS)
    if unknown:
        listed = ", ".join(f"options.{key}" for key in unknown)
        raise SpecError(f"{name}: the {NAME} backend doesn't take {listed}")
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
        if not isinstance(url, str) or not url:
            raise SpecError(f"{name}: options.url must be the pod server's URL")
        if spec.model is not None:
            raise SpecError(
                f"{name}: a running pod server keeps its own model; leave model out, or start "
                "the pod here with options.pod"
            )
        for key in ("command", "env"):
            if key in options:
                raise SpecError(
                    f"{name}: options.{key} is for a pod started here, with options.pod"
                )
        headers = string_map(options.get("headers", {}), "options.headers", name)
        _check_call_header(headers, name)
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
    _no_trace(env, "options.env", name)
    if spec.model is not None:
        if MODEL_ENV in env:
            raise SpecError(
                f"{name}: model and options.env's {MODEL_ENV} both name the pod's model; keep one"
            )
        env[MODEL_ENV] = spec.model
    return Settings(
        float(timeout),
        model=env.get(MODEL_ENV),
        folder=folder,
        command=from_spec_folder(command, spec.folder),
        env=env,
    )


def question(spec: AgentSpec, messages: Sequence[Message]) -> str:
    """What the pod is asked for its turn."""
    if not messages:
        return OPENING.format(instructions=spec.instructions, name=spec.name)
    return QUESTION.format(
        instructions=spec.instructions, name=spec.name, transcript=transcript(messages)
    )


def current_trace() -> dict[str, str]:
    """The current span's trace, as context-pods reads it; nothing when there's no span."""
    span = trace.get_current_span().get_span_context()
    if not span.is_valid:
        return {}
    return {
        "POD_TRACE_ID": trace.format_trace_id(span.trace_id),
        "POD_PARENT_SPAN": trace.format_span_id(span.span_id),
    }


def _no_trace(values: Mapping[str, Any], what: str, name: str) -> None:
    """Refuse a trace the spec sets: it's the current span's."""
    if set(values) & set(TRACE):
        raise SpecError(
            f"{name}: {what} can't set {' or '.join(TRACE)}; a pod joins the trace of the span "
            "its turn runs in"
        )


def _call_header(headers: Mapping[str, str]) -> str:
    """The spec's call header, whatever its case; an empty object when there's none."""
    return next((v for k, v in headers.items() if k.lower() == CALL_HEADER), "{}")


def _check_call_header(headers: Mapping[str, str], name: str) -> None:
    """Check the spec's call header: a JSON object, with no trace in it."""
    try:
        values = json.loads(_call_header(headers))
    except ValueError:
        values = None
    if not isinstance(values, dict):
        raise SpecError(f"{name}: options.headers' {CALL_HEADER} must be a JSON object")
    _no_trace(values, f"options.headers' {CALL_HEADER}", name)


def _with_trace(headers: dict[str, str], carried: dict[str, str]) -> dict[str, str]:
    """The headers, with the trace added to the call's header beside what the spec put there."""
    if not carried:
        return headers
    out = {k: v for k, v in headers.items() if k.lower() != CALL_HEADER}
    out[CALL_HEADER] = json.dumps({**json.loads(_call_header(headers)), **carried})
    return out


class _NotAPod(Exception):
    """Why the server isn't a pod."""


async def _tools(session: Any) -> dict[str, Any]:
    from mcp.types import PaginatedRequestParams

    tools: dict[str, Any] = {}
    page = await session.list_tools()
    while True:
        tools.update((t.name, t) for t in page.tools)
        if not page.next_cursor:
            return tools
        page = await session.list_tools(params=PaginatedRequestParams(cursor=page.next_cursor))


async def _ask_in(session: Any, text: str) -> tuple[str, bool]:
    """Ask the pod on an open session: its answer, and whether the ask failed."""
    from mcp.types import CallToolResult, TextContent

    await session.initialize()
    tools = await _tools(session)
    if "ask" not in tools:
        raise _NotAPod(f"it has no ask tool, only {', '.join(sorted(tools)) or 'nothing'}")
    schema = tools["ask"].input_schema or {}
    names = list(schema.get("required") or []) or list(schema.get("properties") or {})
    if not names:
        raise _NotAPod("its ask takes no question")
    # With call_tool's default flags, any result but a tool's own is raised, not returned.
    result = cast("CallToolResult", await session.call_tool("ask", {names[0]: text}))
    said = "\n".join(c.text for c in result.content if isinstance(c, TextContent))
    return said, bool(result.is_error)


async def _ask(
    settings: Settings, text: str, errors: TextIO, carried: dict[str, str]
) -> tuple[str, bool]:
    """Open a session with the pod and ask it. The deadline is the ask's, not the shutdown's.

    `carried` is the turn's trace, as `current_trace` gives it.
    """
    from mcp import ClientSession

    if settings.url is None:
        from mcp import StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=settings.command,
            args=[str(settings.folder)],
            env={
                **{k: v for k, v in os.environ.items() if k not in TRACE},
                **settings.env,
                **carried,
            },
        )
        async with (
            stdio_client(params, errlog=errors) as (read, write),
            ClientSession(read, write) as session,
        ):
            async with asyncio.timeout(settings.timeout):
                return await _ask_in(session, text)
    import httpx2
    from mcp.client.streamable_http import streamable_http_client

    client = httpx2.AsyncClient(
        headers=_with_trace(settings.headers, carried),
        timeout=httpx2.Timeout(30.0, read=settings.timeout + 30),
    )
    async with (
        client,
        streamable_http_client(settings.url, http_client=client) as (read, write),
        ClientSession(read, write) as session,
    ):
        async with asyncio.timeout(settings.timeout):
            return await _ask_in(session, text)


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

    def check(self, spec: AgentSpec, tools: Sequence[Capability] = ()) -> None:
        """Refuse a spec this backend can't run, and say when the pod's server can't be started.

        `tools` are left out, as `run` leaves them: a pod brings its own.
        """
        del tools
        settings = settings_for(spec)
        if importlib.util.find_spec("mcp") is None:
            raise BackendUnavailable(NEEDS_EXTRA)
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
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errors:
            try:
                said, failed = run_to_completion(
                    _ask(settings, question(spec, messages), errors, current_trace())
                )
            except ImportError as error:
                raise BackendUnavailable(NEEDS_EXTRA) from error
            except Exception as error:
                raise _failure(spec.name, settings, _innermost(error), errors) from error
        if failed:
            raise TurnFailed(f"{spec.name}: {settings.where} failed: {said or 'no word why'}")
        return Turn(text=said, model=settings.model)


def _failure(name: str, settings: Settings, error: BaseException, errors: TextIO) -> Exception:
    if isinstance(error, _NotAPod):
        return SpecError(f"{name}: {settings.where} isn't a pod: {error}")
    if isinstance(error, TimeoutError):
        return TurnFailed(f"{name}: no reply within {settings.timeout:g} seconds")
    if isinstance(error, OSError) and settings.url is None:
        return BackendUnavailable(
            f"{name}: can't start {settings.command}: {error.strerror or error}"
        )
    errors.seek(0)
    said = errors.read().strip()[-500:]
    failure = f"{name}: {settings.where} failed: {str(error) or type(error).__name__}"
    return TurnFailed(f"{failure}; the server said: {said}" if said else failure)
