# 0006: The claude Backend Replaces Claude Code's System Prompt, and Owns Its Command

Decided 2026-12-13.

## Decision

The `claude` backend runs `claude -p` with the spec's instructions as the whole system prompt
(`--system-prompt`, falling back to `--append-system-prompt` on a binary without it), and a line
added that says who the agent is in the conversation. The conversation goes in on standard input as
a transcript, one `speaker: words` line a message, ending with a request for the agent's next
message.

The command builder is adapted from context-pods' `claude.py`, inside this package. A turn is
confined on the command line: `--restricted` or project settings only, the built-in read tools the
spec lists and no others, the tools that run code or write denied by name, and only the spec's and
the turn's MCP servers. Without `options.cwd` it runs in an empty folder made for the turn.

## Why

- John's call, 13 December: Claude Code's own system prompt is about writing software, and a
  conversation agent with a few read-only tools barely needs its tool-use guidance. The spec's
  persona is the whole agent
- `claude -p` takes one prompt, so the conversation travels as text. Claude Code's session resume
  could carry it instead, but each agent would then hold state between turns, which the interface
  doesn't have
- context-pods isn't on PyPI, and agentcommons can't be published with a git dependency. The
  module is small and John's own
- An empty folder by default means `Read` and `Grep`, when granted, find nothing they weren't
  pointed at

## Consequences

- The live check (13 December, Haiku on John's login) came to about a thousand input tokens for a
  two-message conversation; Claude Code's default prompt would have been many times that
- The command builder exists twice, here and in context-pods, until one depends on the other
- A turn failing at Claude Code's end is `TurnFailed`, with what Claude Code said
