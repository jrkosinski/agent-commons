"""A stand-in `pod-server` for the pod backend's tests: an MCP server, written into a folder.

Started as `pod-server <folder>`, it serves over stdio the tools it's given, as a pod does; with
`--http <port>` first, it serves over HTTP on localhost. Its `ask` records the question, the folder
the folder it runs in, the environment's POD_MODEL, POD_TRACE_ID and POD_PARENT_SPAN and any other
variables it's told to watch, and over HTTP the headers it was sent, as JSON when told where; it
waits when told to, then answers or fails as it's told. It can warn on stderr as it starts, take its
time starting, exit before serving with a word on stderr (as a pod-server refusing its POD.md
would), or linger as it exits. It makes no model call.
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPT = """#!{python}
import atexit, json, os, sys, time
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

args = sys.argv[1:]
port = None
if args[:1] == ["--http"]:
    port, args = int(args[1]), args[2:]
folder = args[0] if args else ""
if {warn!r}:
    sys.stderr.write({warn!r})
    sys.stderr.flush()
if {refuse!r}:
    sys.stderr.buffer.write({refuse!r})
    sys.exit(2)
if {linger!r}:
    atexit.register(time.sleep, {linger!r})
time.sleep({start_delay!r})
server = MCPServer("fake-pod")


@server.tool()
def describe() -> str:
    return json.dumps({{"name": "fake"}})


if {ask!r}:
    def ask({parameters}) -> str:
        if {record!r}:
            request = ctx.request_context.request
            with open({record!r}, "w") as file:
                json.dump({{"question": {question}, "folder": folder,
                           "pod_model": os.environ.get("POD_MODEL"),
                           "trace": os.environ.get("POD_TRACE_ID"),
                           "parent": os.environ.get("POD_PARENT_SPAN"),
                           "headers": dict(request.headers) if request else None,
                           "cwd": os.getcwd(),
                           "watched": {{k: os.environ.get(k) for k in {watch!r}}}}}, file)
        time.sleep({delay!r})
        if {fail!r}:
            raise ToolError({fail!r})
        return {reply!r}

    server.tool(name="ask")(ask)

if port:
    server.run("streamable-http", port=port)
else:
    server.run()
"""


def fake_pod(
    folder: Path,
    *,
    reply: str = "A pod's answer.",
    record: Path | None = None,
    argument: str = "question",
    ask: bool = True,
    delay: float = 0,
    fail: str = "",
    refuse: str | bytes = "",
    warn: str = "",
    linger: float = 0,
    start_delay: float = 0,
    watch: tuple[str, ...] = (),
    name: str = "pod-server",
) -> str:
    """Write the stand-in into `folder` and return its path."""
    path = folder / name
    path.write_text(
        SCRIPT.format(
            python=sys.executable,
            reply=reply,
            record=str(record) if record else "",
            parameters=f"{argument}: str, ctx: Context" if argument else "ctx: Context",
            question=argument or "None",
            ask=ask,
            delay=delay,
            fail=fail,
            refuse=refuse.encode() if isinstance(refuse, str) else refuse,
            warn=warn,
            linger=linger,
            start_delay=start_delay,
            watch=list(watch),
        ),
        encoding="utf-8",
    )
    path.chmod(0o755)
    return str(path)


def a_pod(folder: Path) -> Path:
    """A pod's folder: one holding a POD.md."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "POD.md").write_text("# A Pod\n", encoding="utf-8")
    return folder
