# 0009: The pydantic-ai Backend Starts Stdio Servers Itself

Decided 2026-12-13.

## Decision

An MCP capability with a `command` is started over stdio by the pydantic-ai backend: it becomes a
pydantic-ai `MCPToolset` over a stdio transport, passed beside the spec rather than in it. The form
is the claude backend's: `id`, `command`, `args`, `env` and `allowed_tools`, with `./` and `../`
relative to the spec. A capability with a `url` goes to pydantic-ai unchanged.

## Why

- pydantic-ai's spec form can't say it. In 2.81 its `MCP` capability needs a `url`, and a string
  `local` is taken as a URL and refused if it isn't one: anything else must be built in Python. A
  spec file that starts `pod-server <pod>` was the question in UNKNOWNS (pc-7yw), and the answer is
  no, not through pydantic-ai's form
- One form for both backends means one agent spec reaches a context pod on either, and a moot can
  grant the same server to a participant whatever it runs on
- pydantic-ai builds a stdio server the same way itself, for its own `mcpServers` config files
- A custom capability type was the other way. It would need registering with every `from_spec`
  call and would put a second spelling of the same server in spec files

## Consequences

- The server gets mcp's safe environment and the spec's `env`, not this process's: a pod's settings
  go in `env`
- The server's tools keep their own names, as pydantic-ai's `MCP` capability leaves them by
  default; Claude Code prefixes them with the server's id
- The current span isn't passed to a server started this way, as the pod backend passes it; a pod
  reached so starts a trace of its own
