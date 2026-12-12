"""A stand-in `pod-server` for the pod backend's tests: an MCP server, written into a folder.

Started as `pod-server <folder>`, it serves over stdio the tools it's given, as a pod does; with
`--http <port>` first, it serves over HTTP on localhost. Its `ask` records the question, the folder
and the environment's POD_MODEL as JSON when told where, waits when told to, then answers or fails
as it's told. It can exit before serving, with a word on stderr, as a pod-server refusing its POD.md
would. It makes no model call.
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPT = """#!{python}
import json, os, sys, time
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

args = sys.argv[1:]
port = None
if args[:1] == ["--http"]:
    port, args = int(args[1]), args[2:]
folder = args[0] if args else ""
if {refuse!r}:
    sys.stderr.write({refuse!r})
    sys.exit(2)
server = MCPServer("fake-pod")


@server.tool()
def describe() -> str:
    return json.dumps({{"name": "fake"}})


if {ask!r}:
    def ask({argument}: str) -> str:
        if {record!r}:
            with open({record!r}, "w") as file:
                json.dump({{"question": {argument}, "folder": folder,
                           "pod_model": os.environ.get("POD_MODEL")}}, file)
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
    refuse: str = "",
    name: str = "pod-server",
) -> str:
    """Write the stand-in into `folder` and return its path."""
    path = folder / name
    path.write_text(
        SCRIPT.format(
            python=sys.executable,
            reply=reply,
            record=str(record) if record else "",
            argument=argument,
            ask=ask,
            delay=delay,
            fail=fail,
            refuse=refuse,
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
