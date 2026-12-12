"""The `claude` backend: headless Claude Code (`claude -p`), confined to what the spec grants.

Runs on whatever Claude Code is logged in to: a subscription or an API key, as the machine has it.
The spec's instructions replace Claude Code's own system prompt, which is about writing software,
with a line added that says who the agent is in the conversation. The conversation goes in on
standard input as a transcript, one `speaker: words` line a message.

    name: skeptic
    backend: claude
    model: haiku                    # Claude Code's own names: haiku, sonnet, opus, or a model id
    instructions: Doubt every claim until it has a source.
    capabilities:                   # MCP servers, over HTTP (url) or stdio (command and args)
      - MCP: {url: https://mcp.deepwiki.com/mcp, id: deepwiki, allowed_tools: [ask_question]}
    options:
      tools: [Read, Grep]           # built-in read tools to allow; none when left out
      cwd: work                     # the folder it runs in, relative to the spec; else an empty one
      effort: low                   # Claude Code's --effort
      timeout: 600                  # seconds before the turn fails

What a turn can reach is set on the command line, and nothing else is read: `--restricted` (or
project settings only, on a binary without it) leaves the user's settings files and the tools that
run code out, `--tools` lists the only built-in tools, the rest are denied by name as well, and the
only MCP servers are the spec's and the turn's. Each MCP server's tools are allowed by name, or the
whole server when the spec lists none. Without `cwd` the agent runs in an empty folder made for the
turn and removed after it.

The binary is `AGENT_COMMONS_CLAUDE` when set, otherwise the newest Claude Code on the PATH or
inside the VS Code extension. Adapted from context-pods' `claude.py`.
"""

from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..registry import BackendUnavailable, TurnFailed
from ..spec import AgentSpec, Capability, SpecError
from ..turn import Action, Message, Turn, Usage

NAME = "claude"
BINARY_ENV = "AGENT_COMMONS_CLAUDE"
EXTENSION_BINARIES = ".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude"

READ_TOOLS = ("Read", "Grep", "Glob", "WebFetch")
NEVER = ("Bash", "Write", "Edit", "NotebookEdit", "WebSearch")  # denied whatever is granted
DEFAULT_TIMEOUT = 600.0

CONVERSATION_NOTE = (
    "You are {name}, one of several participants in a conversation. You'll be given the "
    "conversation so far, one message a line, each beginning with its speaker's name. Reply as "
    "yourself, in your own words, with no name in front."
)
PROMPT = """The conversation so far:

{transcript}

Write your next message in the conversation, as {name}. Only the message, with no name in front."""
OPENING = (
    "The conversation hasn't started. Write its first message, as {name}. Only the message, with "
    "no name in front."
)


def _cli_output(binary: str, flag: str) -> str:
    try:
        return subprocess.run(
            [binary, flag], capture_output=True, text=True, timeout=30, check=False
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


@functools.cache
def cli_version(binary: str) -> tuple[int, ...]:
    """The binary's version, as numbers; empty when it won't say."""
    found = re.search(r"(\d+(?:\.\d+)+)", _cli_output(binary, "--version"))
    return tuple(int(p) for p in found.group(1).split(".")) if found else ()


@functools.cache
def cli_flags(binary: str) -> frozenset[str]:
    """The flags the binary's help lists; a command uses only these."""
    return frozenset(re.findall(r"--[a-zA-Z][a-zA-Z-]*", _cli_output(binary, "--help")))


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
        return os.environ[BINARY_ENV]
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


def _server(capability: Capability, name: str) -> tuple[str, dict[str, Any], tuple[str, ...]]:
    if capability.kind != "MCP":
        raise SpecError(
            f"{name}: the {NAME} backend takes MCP capabilities only, not {capability.kind}"
        )
    settings = capability.settings
    server_id = settings.get("id")
    if not isinstance(server_id, str) or not server_id:
        raise SpecError(f"{name}: an MCP capability needs 'id', the server's name")
    if isinstance(settings.get("url"), str):
        server: dict[str, Any] = {"type": "http", "url": settings["url"]}
        if isinstance(settings.get("headers"), Mapping):
            server["headers"] = dict(settings["headers"])
    elif isinstance(settings.get("command"), str):
        args = settings.get("args", [])
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise SpecError(f"{name}: MCP server {server_id!r}: 'args' must be a list of strings")
        server = {"type": "stdio", "command": settings["command"], "args": list(args)}
        if isinstance(settings.get("env"), Mapping):
            server["env"] = dict(settings["env"])
    else:
        raise SpecError(f"{name}: MCP server {server_id!r} needs 'url' or 'command'")
    listed = settings.get("allowed_tools")
    if isinstance(listed, list) and listed:
        allowed = tuple(f"mcp__{server_id}__{tool}" for tool in listed)
    else:
        allowed = (f"mcp__{server_id}",)
    return server_id, server, allowed


def settings_for(spec: AgentSpec, granted: Sequence[Capability]) -> Settings:
    """Check the spec's options and capabilities, and the turn's, for this backend."""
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
    servers: dict[str, dict[str, Any]] = {}
    allowed: list[str] = []
    for capability in [*spec.capabilities, *granted]:
        server_id, server, names = _server(capability, name)
        servers[server_id] = server
        allowed.extend(names)
    return Settings(tuple(tools), servers, tuple(allowed), effort, float(timeout), folder)


def command(binary: str, spec: AgentSpec, granted: Sequence[Capability]) -> list[str]:
    """The `claude -p` command for a turn, with only the flags this binary has."""
    settings = settings_for(spec, granted)
    flags = cli_flags(binary)
    argv = [binary, "-p", "--output-format", "stream-json", "--verbose"]
    if "--restricted" in flags:
        argv.append("--restricted")
    elif "--setting-sources" in flags:
        argv += ["--setting-sources", "project"]
    if "--no-session-persistence" in flags:
        argv.append("--no-session-persistence")
    argv += ["--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": settings.servers})]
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
    allowed = [*settings.tools, *settings.allowed_mcp]
    if allowed:
        argv += ["--allowedTools", *allowed]
    return argv


def prompt(name: str, messages: Sequence[Message]) -> str:
    """The conversation so far, as the turn's prompt."""
    if not messages:
        return OPENING.format(name=name)
    transcript = "\n".join(f"{m.speaker}: {m.content}" for m in messages)
    return PROMPT.format(transcript=transcript, name=name)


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


@contextmanager
def _folder(settings: Settings) -> Iterator[Path]:
    if settings.cwd is not None:
        yield settings.cwd.resolve()
        return
    with tempfile.TemporaryDirectory(prefix="agent-commons-") as empty:
        yield Path(empty)


class ClaudeCodeBackend:
    """Runs the spec through headless Claude Code.

    `binary`, when given, is the Claude Code to run; otherwise it's found when a turn runs.
    """

    name = NAME

    def __init__(self, binary: str | None = None) -> None:
        self.binary = binary

    def check(self, spec: AgentSpec) -> None:
        """Refuse a spec this backend can't run, and say when Claude Code can't be found."""
        settings_for(spec, ())
        if self.binary is None:
            find_binary()

    def run(
        self, spec: AgentSpec, messages: Sequence[Message], tools: Sequence[Capability]
    ) -> Turn:
        """One turn: run `claude -p` on the conversation and read its stream."""
        settings = settings_for(spec, tools)
        binary = self.binary or find_binary()
        argv = command(binary, spec, tools)
        with _folder(settings) as cwd:
            try:
                done = subprocess.run(
                    argv,
                    input=prompt(spec.name, messages),
                    capture_output=True,
                    text=True,
                    cwd=cwd,
                    timeout=settings.timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as error:
                raise TurnFailed(
                    f"{spec.name}: no reply within {settings.timeout:g} seconds"
                ) from error
        final, actions = read_stream(done.stdout)
        if final is None:
            said = done.stderr.strip()[-500:] or "no output"
            raise TurnFailed(f"{spec.name}: claude exited with {done.returncode}: {said}")
        if final.get("is_error"):
            raise TurnFailed(f"{spec.name}: {final.get('result') or final.get('subtype')}")
        usage = final.get("usage") or {}
        models = final.get("modelUsage") or {}
        return Turn(
            text=str(final.get("result", "")),
            actions=actions,
            usage=Usage(
                int(usage.get("input_tokens", 0))
                + int(usage.get("cache_creation_input_tokens", 0))
                + int(usage.get("cache_read_input_tokens", 0)),
                int(usage.get("output_tokens", 0)),
            ),
            model=next(iter(models), None) or spec.model or NAME,
        )
