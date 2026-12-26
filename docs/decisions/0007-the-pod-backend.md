# 0007: A Pod Takes Its Turn Through Its ask, Reached Over MCP

Decided 2026-12-12.

## Decision

The `pod` backend asks the pod's own `ask` tool one question for each turn: the spec's instructions,
the conversation so far with each message in a `<message from="speaker">` tag, and a request for the
pod's next message, as the spec names it. The answer is the turn. The spec's `model` reaches a pod
started here as `POD_MODEL`, the variable pod-server reads, and the turn reports it; a pod server
already running keeps its own, and a spec that names one for it is refused.

The pod is reached over MCP with the `mcp` package, behind the `pod` extra: `pod-server <folder>`
over stdio, started for the turn, or a pod server already running at a URL. No context-pods code is
imported.

## Why

- John's call, 12 December: `ask` with the transcript in works with every pod there is. A `speak`
  tool made for conversations would fit better, but it means a change to context-pods first, and
  nothing yet shows `ask` falls short
- John's call, 12 December: context-pods isn't on PyPI, and agents-commons can't be published with a
  git dependency. A pod is an MCP server, and its `ask` takes one text input, so the client is small
- The whole transcript goes in each turn, as it does for the other backends. Whether an agent should
  see a window of it instead is still open, and belongs to the conversation that calls the backend

## Consequences

- The live check (12 December, the personal-context pod on Haiku, its learning switched off through
  `POD_FEATURES_OFF` since its knowledge store wasn't running) answered in character from the repo's
  records in about eight seconds
- A pod's work stays inside it: the turn has no actions and no usage, and its answer ends with the
  pod's own footer of sources and cost
- A pod that needs its knowledge store fails its turn when the store is down, with the pod's own
  words on why
