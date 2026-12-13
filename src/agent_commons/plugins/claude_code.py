"""The `claude` backend: headless Claude Code (`claude -p`), confined to what the spec grants.

Runs on whatever Claude Code is logged in to: a subscription or an API key, as the machine has it.
The spec's instructions replace Claude Code's own system prompt, which is about writing software,
with a line added that says who the agent is in the conversation. The conversation goes in on
standard input as a transcript, each message in a `<message from="speaker">` tag.

    name: skeptic
    backend: claude
    model: haiku                    # Claude Code's own names: haiku, sonnet, opus, or a model id
    instructions: Doubt every claim until it has a source.
    capabilities:                   # MCP servers, over HTTP (url) or stdio (command and args)
      - MCP: {url: https://mcp.deepwiki.com/mcp, id: deepwiki, allowed_tools: [ask_question]}
      - MCP: {command: ./serve, args: [--port, "0"], id: shop}   # ./ and ../ are the spec's
    options:
      tools: [Read, Grep]           # built-in read tools to allow; none when left out
      cwd: work                     # the folder it runs in, relative to the spec; else an empty one
      effort: low                   # Claude Code's --effort
      timeout: 600                  # seconds before the turn fails

What a turn can reach is set on the command line, and nothing else is read: `--restricted` (or
project settings only, on a binary without it; a binary with neither is refused) leaves the user's
settings files and the tools that run code out, `--tools` lists the only built-in tools, the rest
are denied by name as well, and the permission mode approves nothing that isn't listed. The read
tools need no approval inside the folder the agent runs in, so they're never approved beyond it.
The only MCP servers are the spec's and the turn's, written to a file only the user can read, so
their headers and environment stay off the command line. A `${VAR}`, or `${VAR:-default}`, in a
stdio server's `command`, `args` or `env` is filled in from this process's environment first. Each
server's tools are approved by name, or the whole server when the spec lists none. A stdio server
whose command won't be found where Claude Code starts it is refused before Claude Code starts, which
would go on without it. Without `cwd` the agent runs in an empty folder made for the turn and
removed after it.

When the turn runs inside an OpenTelemetry span, Claude Code gets the span as TRACEPARENT and
TRACESTATE, which `claude -p` reads the parent of its own spans from, and each stdio server gets it
as POD_TRACE_ID and POD_PARENT_SPAN, as a pod reads it. The trace is the span's alone: one in this
process's environment isn't passed on, and a server's `env` can't set one.

The binary is `AGENT_COMMONS_CLAUDE` when set, otherwise the newest Claude Code on the PATH or
inside the VS Code extension. Adapted from context-pods' `claude.py`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from ..registry import BackendUnavailable, TurnFailed
from ..spec import AgentSpec, Capability, SpecError
from ..turn import Action, Message, Turn, Usage
from ._common import (
    environment_without_trace,
    expanded,
    from_spec_folder,
    no_trace,
    plain_name,
    pod_trace,
    runnable,
    server_runnable,
    string_map,
    transcript,
)

NAME = "claude"
BINARY_ENV = "AGENT_COMMONS_CLAUDE"
EXTENSION_BINARIES = ".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude"

READ_TOOLS = ("Read", "Grep", "Glob", "WebFetch")
NEVER = (  # denied whatever is granted
    "Bash",
    "Write",
    "Edit",
    "MultiEdit",
    "NotebookEdit",
    "Task",
    "Agent",
    "WebSearch",
)
NEEDS_APPROVAL = ("WebFetch",)  # the read tools need none inside the folder, and get none outside
MCP_KEYS = frozenset(
    {"id", "url", "command", "args", "env", "headers", "authorization_token", "allowed_tools"}
    | {"description", "include_instructions", "defer_loading"}  # pydantic-ai's, with no effect here
)
DEFAULT_TIMEOUT = 600.0

CONVERSATION_NOTE = (
    "You are {name}, one of several participants in a conversation. You'll be given the "
    'conversation so far, each message in a <message from="speaker"> tag. Reply as yourself, in '
    "your own words, with no name or tag around it."
)
PROMPT = """The conversation so far:

{transcript}

Write your next message in the conversation, as {name}. Only the message, with no name or tag \
around it."""
OPENING = (
    "The conversation hasn't started. Write its first message, as {name}. Only the message, with "
    "no name or tag around it."
)


def _cli_output(binary: str, flag: str) -> str:
    try:
        return subprocess.run(
            [binary, flag],
            capture_output=True,
            text=True,
            env=environment_without_trace(),
            timeout=30,
            check=False,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


class _Probe[T]:
    """A probe of a binary, remembered once it has found something and asked again until then."""

    def __init__(self, probe: Callable[[str], T]) -> None:
        self._probe = probe
        self._found: dict[str, T] = {}
        self.__doc__ = probe.__doc__

    def __call__(self, binary: str) -> T:
        if binary in self._found:
            return self._found[binary]
        found = self._probe(binary)
        if found:
            self._found[binary] = found
        return found

    def cache_clear(self) -> None:
        """Forget what was found."""
        self._found.clear()


@_Probe
def cli_version(binary: str) -> tuple[int, ...]:
    """The binary's version, as numbers; empty when it won't say."""
    found = re.search(r"(\d+(?:\.\d+)+)", _cli_output(binary, "--version"))
    return tuple(int(p) for p in found.group(1).split(".")) if found else ()


@_Probe
def cli_help(binary: str) -> str:
    """The binary's help; empty when it won't give it."""
    return _cli_output(binary, "--help")


def cli_flags(binary: str) -> frozenset[str]:
    """The flags the binary's help lists; a command uses only these."""
    return frozenset(re.findall(r"--[a-zA-Z][a-zA-Z-]*", cli_help(binary)))


def home() -> Path:
    """The user's home folder, where the VS Code extension keeps its Claude Code."""
    return Path.home()


def candidates() -> list[str]:
    """Every Claude Code found: on the PATH, and inside the VS Code extension's versions."""
    on_path = shutil.which("claude")
    in_extension = [str(p) for p in home().glob(EXTENSION_BINARIES)]
    return [*([on_path] if on_path else []), *in_extension]


def find_binary() -> str:
    """`AGENT_COMMONS_CLAUDE`, or the newest Claude Code on the PATH or in the VS Code extension."""
    if os.environ.get(BINARY_ENV):
        named = os.environ[BINARY_ENV]
        if shutil.which(named) is None:
            raise BackendUnavailable(f"{BINARY_ENV} names {named}, which isn't a program here")
        return named
    found = candidates()
    if not found:
        raise BackendUnavailable(
            f"the {NAME} backend needs Claude Code: put `claude` on the PATH or set {BINARY_ENV}"
        )
    return max(found, key=cli_version)


@dataclass(frozen=True)
class Settings:
    """What the spec and the turn ask of Claude Code, checked."""

    tools: tuple[str, ...]
    servers: dict[str, dict[str, Any]]
    allowed_mcp: tuple[str, ...]
    effort: str | None
    timeout: float
    cwd: Path | None


def _server(
    capability: Capability, name: str, folder: Path | None
) -> tuple[str, dict[str, Any], tuple[str, ...]]:
    if capability.kind != "MCP":
        raise SpecError(
            f"{name}: the {NAME} backend takes MCP capabilities only, not {capability.kind}"
        )
    settings = capability.settings
    server_id = settings.get("id")
    if not isinstance(server_id, str) or not server_id:
        raise SpecError(f"{name}: an MCP capability needs 'id', the server's name")
    where = f"{name}: MCP server {server_id!r}"
    plain_name(server_id, f"{name}: MCP server")
    unknown = sorted(set(settings) - MCP_KEYS)
    if unknown:
        raise SpecError(f"{where}: the {NAME} backend doesn't take {', '.join(unknown)}")
    url, run = settings.get("url"), settings.get("command")
    if url is None and run is None:
        raise SpecError(f"{where} needs 'url' or 'command'")
    if url is not None and run is not None:
        raise SpecError(f"{where} needs 'url' or 'command', not both")
    if isinstance(url, str):
        server: dict[str, Any] = {"type": "http", "url": url}
        headers = string_map(settings.get("headers", {}), "headers", where)
        token = settings.get("authorization_token")
        if token is not None:
            if not isinstance(token, str):
                raise SpecError(f"{where}: 'authorization_token' must be a string")
            headers["Authorization"] = token  # as pydantic-ai sends it
        if headers:
            server["headers"] = headers
    elif isinstance(run, str):
        for key in ("headers", "authorization_token"):
            if key in settings:
                raise SpecError(f"{where}: {key!r} is for a server over HTTP")
        args = settings.get("args", [])
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise SpecError(f"{where}: 'args' must be a list of strings")
        server = {
            "type": "stdio",
            "command": from_spec_folder(expanded(run, where), folder),
            "args": [from_spec_folder(expanded(a, where), folder) for a in args],
        }
        if "env" in settings:
            env = string_map(settings["env"], "env", where)
            no_trace(env, "env", where)
            server["env"] = {key: expanded(value, where) for key, value in env.items()}
    else:
        raise SpecError(f"{where}: 'url' and 'command' must be strings")
    if "allowed_tools" not in settings:
        return server_id, server, (f"mcp__{server_id}",)
    listed = settings["allowed_tools"]
    if not isinstance(listed, list) or not listed or not all(isinstance(t, str) for t in listed):
        raise SpecError(
            f"{where}: 'allowed_tools' must be a list of tool names, leave it out for all"
        )
    return server_id, server, tuple(f"mcp__{server_id}__{plain_name(t, where)}" for t in listed)


def settings_for(spec: AgentSpec, granted: Sequence[Capability]) -> Settings:
    """Check the spec's options and capabilities, and the turn's, for this backend.

    A capability granted for the turn that isn't an MCP server is left out, as the `Backend`
    protocol has it; one in the spec itself is refused.
    """
    name, options = spec.name, spec.options
    tools = options.get("tools", [])
    if not isinstance(tools, list):
        raise SpecError(f"{name}: options.tools must be a list of {', '.join(READ_TOOLS)}")
    unknown = [t for t in tools if t not in READ_TOOLS]
    if unknown:
        listed = ", ".join(map(str, unknown))
        raise SpecError(
            f"{name}: options.tools may hold only {', '.join(READ_TOOLS)}, not {listed}"
        )
    timeout = options.get("timeout", DEFAULT_TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, int | float) or timeout <= 0:
        raise SpecError(f"{name}: options.timeout must be a number of seconds above zero")
    effort = options.get("effort")
    if effort is not None and not isinstance(effort, str):
        raise SpecError(f"{name}: options.effort must be a string")
    cwd = options.get("cwd")
    if cwd is not None and not isinstance(cwd, str):
        raise SpecError(f"{name}: options.cwd must be a string, a folder relative to the spec")
    folder = None
    if cwd is not None:
        folder = Path(cwd) if spec.folder is None else spec.folder / cwd
        if not folder.is_dir():
            raise SpecError(f"{name}: options.cwd {folder} isn't a folder")
    servers: dict[str, dict[str, Any]] = {}
    allowed: list[str] = []
    offered = [c for c in granted if c.kind == "MCP"]
    for capability in [*spec.capabilities, *offered]:
        server_id, server, names = _server(capability, name, spec.folder)
        if server_id in servers:
            raise SpecError(f"{name}: two MCP servers named {server_id!r}")
        servers[server_id] = server
        allowed.extend(names)
    return Settings(tuple(tools), servers, tuple(allowed), effort, float(timeout), folder)


def confinement(binary: str, flags: frozenset[str], name: str) -> list[str]:
    """The flags that leave the user's settings out, or BackendUnavailable when it has neither."""
    if "--restricted" in flags:
        return ["--restricted"]
    if "--setting-sources" in flags:
        return ["--setting-sources", "project"]
    raise BackendUnavailable(
        f"{name}: can't confine {binary}: its help shows neither --restricted nor --setting-sources"
    )


def command(binary: str, spec: AgentSpec, granted: Sequence[Capability], config: Path) -> list[str]:
    """The `claude -p` command for a turn, with only the flags this binary has.

    `config` is the file holding the turn's MCP servers, written by `write_config`. A binary that
    shows neither way of leaving the user's settings out is refused.
    """
    settings = settings_for(spec, granted)
    help_text = cli_help(binary)
    flags = cli_flags(binary)
    argv = [binary, "-p", "--output-format", "stream-json", "--verbose"]
    argv += confinement(binary, flags, spec.name)
    if "--no-session-persistence" in flags:
        argv.append("--no-session-persistence")
    if "--permission-mode" in flags:
        argv += ["--permission-mode", "dontAsk" if "dontAsk" in help_text else "default"]
    argv += ["--strict-mcp-config", "--mcp-config", str(config)]
    if "--tools" in flags:
        argv += ["--tools", ",".join(settings.tools)]
    if spec.model:
        argv += ["--model", spec.model]
    if settings.effort and "--effort" in flags:
        argv += ["--effort", settings.effort]
    argv += ["--disallowedTools", *NEVER, *(t for t in READ_TOOLS if t not in settings.tools)]
    system = CONVERSATION_NOTE.format(name=spec.name) + "\n\n" + spec.instructions
    if "--system-prompt" in flags:
        argv += ["--system-prompt", system]
    else:
        argv += ["--append-system-prompt", system]
    allowed = [*(t for t in settings.tools if t in NEEDS_APPROVAL), *settings.allowed_mcp]
    if allowed:
        argv += ["--allowedTools", *allowed]
    return argv


def write_config(settings: Settings, folder: Path) -> Path:
    """Write the turn's MCP servers to a file in `folder` that only the user can read.

    A server over stdio gets the current span's trace as context-pods reads it, so a pod's
    telemetry names the turn as its parent.
    """
    carried = pod_trace()
    servers = {
        server_id: {**server, "env": {**server.get("env", {}), **carried}}
        if server["type"] == "stdio" and carried
        else server
        for server_id, server in settings.servers.items()
    }
    path = folder / "mcp.json"
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        json.dump({"mcpServers": servers}, file)
    return path


def prompt(name: str, messages: Sequence[Message]) -> str:
    """The conversation so far, as the turn's prompt: each message in a tag naming its speaker.

    A tag inside a message is escaped, so no line of one message can pass for another's.
    """
    if not messages:
        return OPENING.format(name=name)
    return PROMPT.format(transcript=transcript(messages), name=name)


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    return json.dumps(content)


def read_stream(stdout: str) -> tuple[dict[str, Any] | None, tuple[Action, ...]]:
    """The stream-json output as (the final result event, the tool calls paired with results)."""
    final: dict[str, Any] | None = None
    calls: dict[str, Action] = {}
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if event.get("type") == "assistant" and isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "tool_use":
                    calls[str(part.get("id"))] = Action(str(part.get("name")), part.get("input"))
        elif event.get("type") == "user" and isinstance(content, list):
            for part in content:
                if not isinstance(part, dict) or part.get("type") != "tool_result":
                    continue
                call = calls.get(str(part.get("tool_use_id")))
                if call is not None:
                    calls[str(part.get("tool_use_id"))] = Action(
                        call.tool,
                        call.input,
                        _text_of(part.get("content")),
                        not part.get("is_error"),
                    )
        elif event.get("type") == "result":
            final = event
    return final, tuple(calls.values())


def environment() -> dict[str, str]:
    """Claude Code's environment: this process's, with the current span as its parent.

    `claude -p` reads the span its own spans go under from TRACEPARENT and TRACESTATE. They're the
    current span's alone, sampled or not; with no span there's none, whatever this process has.
    """
    carried: dict[str, str] = {}
    TraceContextTextMapPropagator().inject(carried)
    return {**environment_without_trace(), **{k.upper(): v for k, v in carried.items()}}


@contextmanager
def _folder(settings: Settings) -> Iterator[Path]:
    if settings.cwd is not None:
        yield settings.cwd.resolve()
        return
    with tempfile.TemporaryDirectory(prefix="agent-commons-") as empty:
        yield Path(empty)


def _servers_runnable(settings: Settings, name: str) -> None:
    """Refuse a stdio server whose command isn't a program: Claude Code would go on without it.

    Claude Code starts its servers in the turn's folder: `options.cwd`, else an empty one.
    """
    for server_id, server in settings.servers.items():
        if server["type"] == "stdio":
            who = f"{name}: MCP server {server_id!r}"
            server_runnable(server["command"], who, settings.cwd, server.get("env", {}))


class ClaudeCodeBackend:
    """Runs the spec through headless Claude Code.

    `binary`, when given, is the Claude Code to run; otherwise it's found when a turn runs.
    """

    name = NAME

    def __init__(self, binary: str | None = None) -> None:
        self.binary = binary

    def check(self, spec: AgentSpec, tools: Sequence[Capability] = ()) -> None:
        """Refuse a spec it can't run with the turn's tools; say when Claude Code can't be found.

        Claude Code is asked for its help, to see it can be confined; no model is called.
        """
        _servers_runnable(settings_for(spec, tools), spec.name)
        binary = runnable(self.binary or find_binary(), spec.name)
        confinement(binary, cli_flags(binary), spec.name)

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """One turn: run `claude -p` on the conversation and read its stream."""
        settings = settings_for(spec, tools)
        _servers_runnable(settings, spec.name)
        binary = runnable(self.binary or find_binary(), spec.name)
        with (
            tempfile.TemporaryDirectory(prefix="agent-commons-config-") as private,
            _folder(settings) as cwd,
        ):
            argv = command(binary, spec, tools, write_config(settings, Path(private)))
            try:
                done = subprocess.run(
                    argv,
                    input=prompt(spec.name, messages),
                    capture_output=True,
                    text=True,
                    cwd=cwd,
                    env=environment(),
                    timeout=settings.timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as error:
                raise TurnFailed(
                    f"{spec.name}: no reply within {settings.timeout:g} seconds"
                ) from error
            except OSError as error:
                raise BackendUnavailable(
                    f"{spec.name}: can't run {binary}: {error.strerror or error}"
                ) from error
        final, actions = read_stream(done.stdout)
        if final is None:
            said = done.stderr.strip()[-500:] or "no output"
            raise TurnFailed(f"{spec.name}: claude exited with {done.returncode}: {said}")
        kind = final.get("subtype")
        if final.get("is_error") or kind not in (None, "success"):
            raise TurnFailed(f"{spec.name}: {final.get('result') or kind}")
        usage = final.get("usage") or {}
        models = final.get("modelUsage") or {}

        def tokens(key: str) -> int:
            return int(usage.get(key) or 0)

        return Turn(
            text=str(final.get("result") or ""),
            actions=actions,
            usage=Usage(
                tokens("input_tokens")
                + tokens("cache_creation_input_tokens")
                + tokens("cache_read_input_tokens"),
                tokens("output_tokens"),
            ),
            model=next(iter(models), None) or spec.model or NAME,
        )
