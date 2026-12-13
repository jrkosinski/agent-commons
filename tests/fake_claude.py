"""A stand-in `claude` binary for the claude backend's tests: a script, written into a folder.

It answers `--version` and `--help` with the flags it's given. Otherwise it reads its prompt from
standard input, records its arguments, folder, prompt, MCP config file and the environment variables
it's told to watch as JSON when told where, waits when told to, prints the stream-json events it's
given, then a result event, and exits with the code it's given. It makes no network call.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

FLAGS = (
    "--restricted --no-session-persistence --tools --strict-mcp-config --mcp-config --effort "
    "--setting-sources --model --system-prompt --append-system-prompt --allowedTools "
    "--disallowedTools --output-format --verbose --permission-mode dontAsk"
)

SCRIPT = """#!{python}
import json, os, sys, time
if sys.argv[1:2] == ["--version"]:
    print({version!r}); sys.exit()
if sys.argv[1:2] == ["--help"]:
    print("Options: {flags}"); sys.exit()
prompt = sys.stdin.read()
args = sys.argv[1:]
mcp = None
if "--mcp-config" in args:
    path = args[args.index("--mcp-config") + 1]
    with open(path) as file:
        mcp = {{"path": path, "mode": os.stat(path).st_mode & 0o777, "config": json.load(file)}}
if {record!r}:
    with open({record!r}, "w") as file:
        json.dump({{"argv": args, "cwd": os.getcwd(), "prompt": prompt, "mcp": mcp,
                   "watched": {{k: os.environ.get(k) for k in {watch!r}}}}}, file)
time.sleep({delay!r})
for event in json.loads({events!r}):
    print(json.dumps(event), flush=True)
if {result!r}:
    print(json.dumps(json.loads({result!r})), flush=True)
sys.stderr.write({stderr!r})
sys.exit({exit_code!r})
"""


def result_event(
    text: str = "A canned reply.",
    *,
    is_error: bool = False,
    model: str | None = "claude-haiku-5-5",
) -> dict[str, Any]:
    """The result event `claude -p --output-format stream-json` ends with."""
    event: dict[str, Any] = {
        "type": "result",
        "subtype": "error_during_execution" if is_error else "success",
        "is_error": is_error,
        "result": text,
        "num_turns": 1,
        "total_cost_usd": 0.001,
        "usage": {
            "input_tokens": 10,
            "cache_creation_input_tokens": 5,
            "cache_read_input_tokens": 20,
            "output_tokens": 7,
        },
    }
    if model is not None:
        event["modelUsage"] = {model: {"inputTokens": 35, "outputTokens": 7}}
    return event


def fake_claude(
    folder: Path,
    *,
    result: dict[str, Any] | None = None,
    events: list[dict[str, Any]] = (),  # type: ignore[assignment]
    record: Path | None = None,
    flags: str = FLAGS,
    version: str = "9.9.9 (Claude Code)",
    delay: float = 0,
    stderr: str = "",
    exit_code: int = 0,
    watch: tuple[str, ...] = (),
    name: str = "claude",
) -> str:
    """Write the stand-in into `folder` and return its path."""
    path = folder / name
    path.write_text(
        SCRIPT.format(
            python=sys.executable,
            version=version,
            flags=flags,
            record=str(record) if record else "",
            delay=delay,
            events=json.dumps(list(events)),
            result=json.dumps(result) if result is not None else "",
            stderr=stderr,
            exit_code=exit_code,
            watch=list(watch),
        ),
        encoding="utf-8",
    )
    path.chmod(0o755)
    return str(path)
