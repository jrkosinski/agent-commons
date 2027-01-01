# Changelog

Every release, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). The release workflow publishes a version's section as
its GitHub release notes.

## [Unreleased]

### Added

- With `options.multiline: true`, a person can paste several paragraphs and end the turn with
  a dot on a line of its own

## [0.1.0] - 2026-12-26

### Added

- The package on PyPI is `agents-commons`. PyPI refused `agentcommons`, the name until now, as too
  similar to another project's; the import is still `agent_commons`
- Main protected: changes only through pull requests whose CI checks pass, and release tags made
  only by an admin, as GitHub rulesets in `.github/rulesets/`; the `pypi` environment deploys only
  from a release tag
- The `human` backend: a person takes the turn at the terminal. They're shown their brief once and
  what was said since they last spoke, and type their turn, ended by a blank line; a blank line on
  its own passes, and the end of input means they've gone. What was typed before the ask is thrown
  away. With no terminal on standard input or standard error, the check and the run refuse.
  `options.show: false` leaves the conversation out, for a program that prints each turn itself
- The `human` backend's `options.wait`: the person has that many seconds to send their first line,
  or the turn passes and a line half typed by then is thrown away. Once the first line is in, they
  have as long as they need. Where `select` can't watch standard input (Windows' console), the check
  and the run refuse a wait
- The pydantic-ai backend starts an MCP server with a `command` over stdio, in the form the claude
  backend takes, which pydantic-ai's spec form can't express; a server with a `url` is still
  pydantic-ai's own. Its tools are named for it (`records_ask`), it runs in the spec's folder, and
  one that won't start fails the turn
- A stdio MCP server's `command`, `args` and `env` can name this process's variables, as `${VAR}`
  or `${VAR:-default}`, on the claude and pydantic-ai backends
- A pydantic-ai run whose model runs out of retries raises `TurnFailed`
- The claude and pydantic-ai backends refuse an MCP server over stdio whose command won't be found
  where the server starts, on its own PATH or from its folder, at the check and the run, with
  `BackendUnavailable`, as the pod backend refuses a `pod-server` that isn't there
- A claude turn joins the current OpenTelemetry span: Claude Code gets it as `TRACEPARENT` and
  `TRACESTATE`, which `claude -p` reads the parent of its own spans from, and its stdio servers get
  it as a pod reads it
- `agent-commons run` takes its turn inside the trace `TRACEPARENT` and `TRACESTATE` name, read as
  W3C has them, when the program has no span of its own
- A pod's turn joins the current OpenTelemetry span: the pod's server gets its trace and span ids
  as context-pods reads them, over stdio or HTTP. A spec that sets the trace itself is refused, as
  is an `x-pod-call` header that isn't a JSON object
- `opentelemetry-api` as a dependency: the API alone, which does nothing until a program installs
  an SDK
- The `pod` backend, behind the `pod` extra: a context pod over MCP, started with `pod-server` over
  stdio or reached at a URL, takes its turn by answering the conversation through its `ask`
- The `claude` backend: headless Claude Code on the machine's login, the spec's instructions in
  place of Claude Code's system prompt, the conversation on standard input, and the turn confined
  to the built-in read tools and MCP servers the spec grants
- `TurnFailed`, for a backend whose run failed: an error result, a crash, a timeout
- The `pydantic-ai` backend, behind the `pydantic-ai` extra: `Agent.from_spec` on any model
  pydantic-ai knows, the conversation as the model's own history, tool calls as actions, and
  `options.instrument` for pydantic-ai's OpenTelemetry spans
- pydantic-ai's remaining spec fields pass through in `AgentSpec.extra`
- `BackendUnavailable`, for a backend whose dependency isn't installed; the command line reports it
- `check_spec(spec, tools)`, and an optional `check(spec, tools)` on a backend, so a program, and
  `agent-commons check`, can have a spec refused for what `run` would refuse with those tools
  granted, before any turn. The scripted backend checks its lines; claude checks the spec, the
  granted MCP servers and that Claude Code is there and can be confined; pydantic-ai builds the
  agent, unrun, and says when pydantic-ai isn't installed; pod checks the spec and its server
- `$schema`, the key pydantic-ai documents at the top of a spec file, is accepted

### Changed

- The claude and pod backends pass no trace on from this process's environment (`TRACEPARENT`,
  `TRACESTATE`, `POD_TRACE_ID`, `POD_PARENT_SPAN`): one there was left by a shell, or by whatever
  this program runs under, and isn't the turn's. Claude Code used to get them all
- A spec can't set those four in a stdio server's `env` on the claude and pydantic-ai backends, or a
  W3C trace in the pod backend's `options.env` or `x-pod-call` header, as it couldn't set a pod's
- A backend's work run on a worker thread, inside a caller's running event loop, takes the
  caller's trace with it, and no other context
- The backends this package ships moved from `agent_commons.backends` to `agent_commons.plugins`,
  so the registry's `backends()` keeps its name once one of them is imported. The entry point group
  is still `agent_commons.backends`

## 0.0.1 - 2026-12-12

Never tagged or published: 0.1.0 is the first release on PyPI, and carries these too.

The first version, as the repo started.

### Added

- The spec: pydantic-ai's `AgentSpec` shape read strictly, with `backend` and `options` added
- The interface: `load(path)` and `agent.run(messages, tools)`, with `Message`, `Turn`, `Action`
  and `Usage`
- Backends as plugins under the entry point group `agent_commons.backends`, and `UnknownBackend`
  naming the installed ones when a spec asks for one that isn't
- The `scripted` backend, which replays lines from the spec and calls no model
- The `agent-commons` command: `check`, `backends` and `run`
- The tooling: uv, ruff, mypy strict, pytest with the network blocked, pre-commit with gitleaks,
  CI on every pull request, Dependabot, and a tag-driven release through trusted publishing

[Unreleased]: https://github.com/jrkosinski/agent-commons/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/jrkosinski/agent-commons/releases/tag/v0.1.0
