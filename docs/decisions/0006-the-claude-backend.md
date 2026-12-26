# 0006: The claude Backend Replaces Claude Code's System Prompt, and Owns Its Command

Decided 2026-12-12.

## Decision

The `claude` backend runs `claude -p` with the spec's instructions as the whole system prompt
(`--system-prompt`, falling back to `--append-system-prompt` on a binary without it), and a line
added that says who the agent is in the conversation. The conversation goes in on standard input as
a transcript, each message in a `<message from="speaker">` tag, ending with a request for the
agent's next message.

The command builder is adapted from context-pods' `claude.py`, inside this package. A turn is
confined on the command line: `--restricted` or project settings only (a binary with neither is
refused), the built-in read tools the spec lists and no others, the tools that run code or write
denied by name, a permission mode that approves nothing unlisted, and only the spec's and the turn's
MCP servers, written to a file only the user can read. The read tools are never approved by rule:
they need no approval inside the folder the agent runs in, and outside it they get none. Without
`options.cwd` it runs in an empty folder made for the turn.

## Why

- John's call, 12 December: Claude Code's own system prompt is about writing software, and a
  conversation agent with a few read-only tools barely needs its tool-use guidance. The spec's
  persona is the whole agent
- `claude -p` takes one prompt, so the conversation travels as text. Claude Code's session resume
  could carry it instead, but each agent would then hold state between turns, which the interface
  doesn't have
- context-pods isn't on PyPI, and agents-commons can't be published with a git dependency. The
  module is small and John's own
- An empty folder by default means `Read` and `Grep`, when granted, find nothing they weren't
  pointed at
- Messages are model output, and a reply over several lines is ordinary. One message a line let a
  line inside a message pass for another speaker's; a tag around each, with any tag inside escaped,
  can't be forged from inside
- An MCP server's headers and environment can hold credentials, and the command line is readable
  by anyone on the machine

## Consequences

- The live check (12 December, Haiku on John's login) came to about a thousand input tokens for a
  two-message conversation; Claude Code's default prompt would have been many times that
- The command builder exists twice, here and in context-pods, until one depends on the other
- A turn failing at Claude Code's end is `TurnFailed`, with what Claude Code said
