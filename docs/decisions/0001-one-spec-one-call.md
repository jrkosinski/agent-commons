# 0001: One Spec, One Call, Backends as Plugins

Decided 2026-12-12.

## Decision

The package reads an agent spec and runs the agent for one turn. The spec is pydantic-ai's
`AgentSpec` shape, which already describes a name, a model, instructions and capabilities, with
one field added, `backend`, naming what runs the agent, and `options` for that backend's own
settings. The interface is `load(path)` and `agent.run(messages, tools) -> Turn`.

Backends are plugins found by entry point. The package ships `scripted`; the ones that call a model
(headless Claude Code, pydantic-ai, a context pod, an A2A agent) are separate work and may live in
other packages.

The package doesn't serve an agent over MCP or A2A, schedule turns, forward tokens, fetch specs
from a repository or export telemetry.

## Why

- The idea comes from IdeaWise's agent_runtime, a shared image that fetches one `AgentSpec` and
  serves it. The part worth reusing is "an agent is one YAML file"; the rest is the platform's
  plumbing (a gateway, a deployer, an identity provider) that a second project can't use. Splitting
  the small part out makes it reusable, which is the point
- A conversation platform, a pod runtime and a serving image all need the same thing from an
  agent, one turn from the messages so far, and each needs a different wrapper around it. The
  wrapper belongs with the project that needs it
- pydantic-ai's format is public and its specs already exist. A spec written for it loads here
  unchanged, with the `pydantic-ai` backend implied

## Consequences

- A spec with an unknown key is refused, since the format is someone else's and a misspelling
  would otherwise pass in silence
- Each backend decides how speakers map to model roles. `Message` has a speaker, not a role
- Growing the package means adding a backend or a field, never a server
