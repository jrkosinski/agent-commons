# 0005: pydantic-ai First, and the Conversation as the Model's Own History

Decided 2026-12-13.

## Decision

The first backend that calls a model is pydantic-ai, behind an optional extra. It hands the spec to
`Agent.from_spec`, with pydantic-ai's own fields passed through from the spec and the capabilities
granted for the turn added to the spec's own.

The conversation reaches the model as the model's own history: the agent's turns as responses,
every other speaker's as user messages that begin with the speaker's name. A line added to the
instructions says who the agent is and how to read the rest. The history always begins and ends
with a user message: a conversation the agent opened, or an empty one, starts with a message asking
it to open, and one where it spoke last ends with a message saying it's its turn again. Tool calls the run made come back as actions, each paired with
its return by call id.

Importing the backend sets pydantic-ai's no-banner and no-version-check variables, when they
aren't set already. pydantic-ai's complaints about a spec come back as `SpecError` with the agent's
name; a tool's own `ValueError` is left alone, since the mapping wraps only building the agent. The
agent runs on a loop of its own, on a thread when the caller is already running one.

## Why

- The spec is pydantic-ai's format, so this backend is the one with no mapping to write, and it
  runs offline on pydantic-ai's `TestModel` and `FunctionModel`, which keeps the tests honest
- A model's API has two sides, the model and the user; a conversation among several agents has
  many. Prefixing names on the user side is what a person reading a group chat sees, and the
  instructions tell the model the convention instead of hoping it infers it
- The Messages API refuses a conversation that begins with the model's turn, and reads one that
  ends with it as a prefill, which current Claude models refuse too. A conversation among agents
  hits both: the agent that opens, and the agent alone in a moot
- pydantic-ai checks PyPI for a new version daily and prints a banner. A library that runs other
  people's agents shouldn't call home or write to their terminal unasked

## Consequences

- The extra pins `pydantic-ai-slim[anthropic,mcp]`; a provider other than Anthropic is an extra
  of pydantic-ai's the user adds
- `options.instrument` is process-wide, because that's the switch pydantic-ai offers
- Headless Claude Code and the context pod come next as backends of their own
