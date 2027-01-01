# Agent Commons

[![CI](https://github.com/jrkosinski/agent-commons/actions/workflows/ci.yml/badge.svg)](https://github.com/jrkosinski/agent-commons/actions/workflows/ci.yml)

Builds an agent from one YAML spec and runs it for a turn, whatever runs it underneath.

```python
from agent_commons import Message, load

agent = load("agents/skeptic/agent.yaml")
turn = agent.run([Message("host", "Is the earth round?")])
print(turn.text, turn.actions, turn.usage)
```

The spec is [pydantic-ai's `AgentSpec`](https://pydantic.dev/docs/ai/core-concepts/agent-spec/)
shape with one field added, `backend`, which names what runs the agent. A backend is a plugin: a
desire-paths context pod, headless Claude Code, pydantic-ai itself, a remote agent over A2A. This
package ships five: `scripted`, which replays lines from the spec and calls no model;
`pydantic-ai`, pydantic-ai's own `Agent.from_spec` on any model it knows; `claude`, headless
Claude Code on whatever login the machine has; `pod`, a context pod answering through its `ask`;
and `human`, a person typing at the terminal. A2A comes in a pull request from here.

The package does one thing. It doesn't serve an agent over MCP or A2A, schedule anything, forward
tokens or fetch specs from a repository; whoever needs those builds them on top. `docs/decisions/0001`
says why.

## Status

The spec, the interface, the registry, the command line, and five backends: `scripted`,
`pydantic-ai`, `claude`, `pod` and `human`. The claude and pod backends have made real calls; the
pydantic-ai backend has run on pydantic-ai's offline models only so far.

Install with `pip install agents-commons`, `agents-commons[pydantic-ai]` for the pydantic-ai
backend, or `agents-commons[pod]` for the pod backend. The repo is `agent-commons` and the import is
`agent_commons`; PyPI had `agent-commons` already (`docs/decisions/0015`).

## The Spec

One YAML file per agent. `name` and `instructions` are required; everything else has a default.

```yaml
name: skeptic
backend: claude                 # what runs it; pydantic-ai when left out
model: haiku                    # in the backend's own terms
description: Doubts every claim until it has a source.
instructions: |
  You doubt every claim until someone gives a source for it.
capabilities:                   # as pydantic-ai writes them: one key, the kind
  - MCP:
      command: pod-server
      args: [../pods/shop-data]
      id: shop-data
options:                        # the backend's own settings; the spec doesn't look inside
  effort: low
```

A spec without `backend` is a plain pydantic-ai spec and means the `pydantic-ai` backend.
pydantic-ai's other fields (`model_settings`, `retries`, `end_strategy`, `tool_timeout`, `metadata`,
the schemas) are kept in the spec's `extra` and reach that backend unchanged. An unknown top-level
key is refused. JSON parses too. `examples/` has a scripted agent and a pydantic-ai one.

## The Interface

```python
agent = load(path)  # read the spec, find its backend
turn = agent.run(messages, tools=())  # one turn
```

`messages` is the conversation so far: `Message(speaker, content)`, where the speaker is a name. A
conversation among several agents has no fixed roles, and each backend maps speakers to its model's
roles itself. `tools` are capabilities granted for this turn beyond the spec's own, the conversation's
actions, say.

`turn` has the text, the actions taken (`Action(tool, input, output, ok)`), the tokens spent
(`Usage`) and the model that ran. That's the whole surface.

## Backends

A backend is any object with a `name` and a `run(spec, messages, tools) -> Turn`. Packages
register one under the entry point group `agent_commons.backends`:

```toml
[project.entry-points."agent_commons.backends"]
claude = "my_package.claude:ClaudeBackend"
```

`agent-commons backends` lists what's installed, `backends()` returns them by name, and a spec
naming one that isn't installed is refused with `UnknownBackend`, which names the ones that are. A
backend may also have `check(spec, tools)`, which refuses a spec it would refuse at `run` with the
same tools granted, without running anything; `check_spec(spec, tools)` asks it. A plugin that fails
to import is skipped, and the rest still load.

| Backend | Runs the agent as | Status |
|---|---|---|
| `scripted` | Replays `options.lines`, one per turn; no model | Shipped |
| `claude` | Headless Claude Code (`claude -p`), confined to what the spec grants | Shipped |
| `pydantic-ai` | `Agent.from_spec`, the model through any provider pydantic-ai knows; the `pydantic-ai` extra | Shipped |
| `pod` | A context pod over MCP: the conversation becomes an `ask`; the `pod` extra | Shipped |
| `human` | A person at the terminal, who reads what was said and types the turn | Shipped |
| `a2a` | A remote agent through its agent card | Planned |

### The pod Backend

A context pod takes its turn by answering a question: the spec's instructions, the conversation so
far with each message in a tag naming its speaker, and a request for its next message. A turn run
inside an OpenTelemetry span takes the span to the pod (`POD_TRACE_ID` and `POD_PARENT_SPAN`, or
the `x-pod-call` header over HTTP), so the pod's own telemetry joins the caller's trace. The pod is
reached over MCP, as any agent reaches one, with no context-pods code imported.

```yaml
name: shop-data
backend: pod
model: haiku                    # the model the pod's ask runs on, as POD_MODEL; its own when left out
instructions: Answer from the shop's own figures, in two sentences.
options:
  pod: ../pods/shop-data        # the pod's folder, relative to the spec; pod-server starts it
  command: pod-server           # what starts it, when it isn't pod-server on the PATH; ./ is the spec's
  env: {POD_FEATURES_OFF: learning}   # added to this process's environment for the server
  timeout: 900                  # seconds the ask has; the server's shutdown isn't counted
```

For a pod server already running over HTTP, `url` and `headers` take the place of `pod`, `command`
and `env`, and the server keeps its own model, so `model` is refused. Any other option is refused
too. A server started over stdio lives for the turn. What the pod did to answer (its sources,
its model, its tokens) stays inside it, so the turn has no actions and no usage. A pod brings its
own tools, so a spec with capabilities is refused and a turn's are ignored. The pod's `ask` failing
is `TurnFailed` with what the pod said, and a server that stops is `TurnFailed` with what it wrote
to stderr. A server with no `ask`, or one whose `ask` takes no question, isn't a pod: `SpecError`.

### The pydantic-ai Backend

`model` is in pydantic-ai's terms: `anthropic:claude-opus-5-5`, or `test` for its offline model.
The provider's key comes from its environment variable (`ANTHROPIC_API_KEY` for Anthropic), never
from the spec. The conversation reaches the model as its own history: the agent's turns as the
model's responses, every other speaker's as user messages that begin with the speaker's name, and a
line added to the instructions saying so. The history always begins and ends on the user side: the
Messages API refuses one that begins with the model's turn, and reads one that ends with it as a
prefill. Tool calls the run made come back as the turn's actions. pydantic-ai's own complaints about
a spec (an unknown model, a capability it can't build, a missing key) come back as `SpecError`, a
missing provider package as `BackendUnavailable`.

An MCP server with a `url` is pydantic-ai's own. One with a `command` is started over stdio for the
run, in the form the claude backend takes (`id`, `command`, `args`, `env`, `allowed_tools`), since
pydantic-ai's spec form takes only a URL. A command or argument beginning `./` or `../` is relative
to the spec, and the server runs in the spec's folder. Its tools are named for it, as Claude Code
and pydantic-ai's own config files name them: `records_ask` for the server `records`, so two pods
can each offer `ask`. The server gets the environment mcp passes on as safe (the PATH, the home
folder) and the spec's `env` on top, not this process's keys. A key it needs is named in `env` as
`${POD_KEY}`, or `${POD_TIER:-small}` with a default, and filled in from this process's environment;
`command` and `args` can name variables the same way. So the same spec reaches a context pod's `pod-server` over stdio on either backend.

The backend's check builds the agent as `run` does, with the turn's tools, and doesn't run it, so
pydantic-ai's complaints come before a turn: a spec whose provider has no key set is refused there,
as is an `env` value naming a variable that isn't set and has no default. The check doesn't start a
server over stdio, but one whose command won't be found where it starts (on its own PATH, from the
spec's folder) is refused there, and at the run, with `BackendUnavailable`. A server that won't start fails its turn with `TurnFailed`, as does a model
that runs out of retries. `run` works inside a running event loop, on a thread of its own.

`options.instrument: true` switches on pydantic-ai's OpenTelemetry spans, for every agent in the
process. Importing the backend turns off pydantic-ai's update check and banner; a program that
imports pydantic-ai itself first sets `PYDANTIC_AI_NO_BANNER` and `PYDANTIC_AI_NO_VERSION_CHECK`
itself.

`PydanticAIBackend(model=..., tools=...)` takes a model and Python tools for every agent it builds,
which a spec file can't express; tests use it with pydantic-ai's `FunctionModel`.

### The claude Backend

Runs `claude -p` on whatever Claude Code is logged in to. `model` is in Claude Code's terms
(`haiku`, `sonnet`, `opus`, or a model id). The spec's instructions replace Claude Code's own system
prompt, which is about writing software, with a line added that says who the agent is in the
conversation; the conversation goes in on standard input as a transcript, each message in a
`<message from="speaker">` tag, so a message over several lines stays one message.

What a turn can reach is set on the command line: `--restricted` (or project settings only, on an
older binary; one with neither is refused) leaves the user's settings files and the tools that run
code out, `options.tools` lists the only built-in tools (`Read`, `Grep`, `Glob`, `WebFetch`; none by
default), the rest are denied by name too, and the permission mode approves nothing that isn't
listed. The read tools work inside the folder the agent runs in and nowhere else. Without
`options.cwd` that folder is an empty one made for the turn.

The only MCP servers are the spec's and the turn's, over HTTP (`url`, `headers`,
`authorization_token`) or stdio (`command`, `args`, `env`), written to a file only the user can
read. A stdio server's `command` or argument beginning `./` or `../` is relative to the spec, and a
`${VAR}` or `${VAR:-default}` in its `command`, `args` or `env` is filled in from this process's
environment. A server's tools are allowed by name with `allowed_tools`, or all of them when it's
left out. A stdio server whose command won't be found where Claude Code starts it (on its own PATH,
from the turn's folder) is refused, at the check and the run, with `BackendUnavailable`, since
Claude Code would go on without it. A capability granted for a turn that isn't an MCP server is
ignored. `options.effort` and `options.timeout` pass through.

A turn run inside an OpenTelemetry span gives Claude Code the span as `TRACEPARENT` and
`TRACESTATE`, which `claude -p` reads the parent of its own spans from, and gives each stdio server
the span as a pod reads it (`POD_TRACE_ID` and `POD_PARENT_SPAN`). With Claude Code's telemetry on,
its events name the turn's trace. Its spans go under the turn's when the turn's span is sampled;
when it isn't, Claude Code records none. A trace in this process's environment isn't passed on,
and a spec can't set one.

A run that ends in an error result, crashes or passes its timeout raises `TurnFailed`. The binary
is `AGENT_COMMONS_CLAUDE` when set, otherwise the newest Claude Code on the PATH or in the VS Code
extension; one that isn't there raises `BackendUnavailable`.

### The human Backend

A person takes the turn. The spec's `name` is their name in the conversation and its instructions
are their brief, shown once before their first turn:

```yaml
name: john
backend: human
instructions: You're sitting in on the agents' discussion. Push them on cost.
```

Each turn shows the person what was said since they last spoke (everything, before their first
turn), asks for their turn by name, and reads until a blank line by default. Input before the
ask is discarded since the person hasn't seen what they're answering. A blank line on its own
passes: the turn is taken with nothing said. The end of input (Ctrl-D) with nothing typed means the
person has gone: that turn fails with `TurnFailed`, and so does each later one of theirs, without
asking. `options.show: false` leaves the conversation out, for a program that prints each turn
itself, so the person doesn't read it twice; standard output is flushed before the ask, so those
turns are on screen first.

To paste several paragraphs, set `options.multiline: true`. End the turn with a dot (`.`) on a
line by itself. A blank first line still passes. After the first line, blank lines stay in the
turn. The end of input takes whatever's been typed.

The person reads standard error and types on standard input, so standard output carries only what
the calling program prints. A message's control characters are taken out and its later lines
indented, so it can't pass for another speaker's line or work the terminal. When either stream
isn't a terminal, there's no one to ask or they wouldn't see the ask: the check and the run raise
`BackendUnavailable`. The spec's model and capabilities and a turn's tools are ignored.

`options.wait` gives the person that many seconds to send their first line, up to `MAX_WAIT`, and
the ask says so; left out, the turn waits as long as they take. The clock stops at that line: the
terminal hands input over a line at a time, at Enter, and a person who has sent one has as long as
they need. With no line by then, the turn passes and the person is told, and a line half typed is
thrown away. The wait watches standard input with `select`, which can't watch Windows' console;
there the check and the run refuse a wait.

```yaml
options:
  wait: 120                     # seconds to send a first line, or the turn passes
```

## Command Line

```sh
agent-commons check agents/*/agent.yaml      # each spec: its name and backend, or what's wrong
agent-commons backends                        # the installed backends
agent-commons run examples/greeter/agent.yaml "welcome" --as host
```

Started with `TRACEPARENT` set (Claude Code sets it on the Bash commands it runs while its tracing
is on), `run` takes its turn inside that trace, with `TRACESTATE`, read as W3C has them whatever
`OTEL_PROPAGATORS` says. A program that calls `main` inside a span of its own keeps that span.

## Development

Needs [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run pre-commit install

uv run pytest                      # tests, with network access blocked
uv run mypy                        # types, strict
uv run ruff check                  # lint
uv run ruff format                 # formatting
uv run pre-commit run --all-files  # lint, formatting, types, file checks, staged secrets
uv run pre-commit run gitleaks-history --hook-stage manual  # secrets in every commit
```

The secret scan is gitleaks, which pre-commit builds the first time it runs, with a Go toolchain it
downloads for the purpose.

CI runs the hooks, scans every commit in the history for secrets, builds the wheel and runs the
tests on every pull request, across the supported Python versions. Dependabot proposes dependency
updates weekly, and security fixes as soon as they're published.
Main takes changes only through pull requests, and a pull request merges only once the checks
pass; `docs/decisions/0013` says how.

`CONTRIBUTING.md` says how a change gets in, and which rules the checks hold it to.

## Releasing

1. In a pull request, run `uv version X.Y.Z`, which sets the version in both `pyproject.toml` and
   `uv.lock`, and give the version a section in `CHANGELOG.md`
2. Once it's merged, tag main and push the tag:

   ```sh
   git switch main && git pull
   git tag vX.Y.Z && git push origin vX.Y.Z
   ```

The tag starts the release workflow. It runs CI on the tagged commit, and refuses a tag on a commit
that isn't on main, a tag that doesn't match the version, and a version with no changelog notes.
Then it builds the package, checks its metadata, publishes it to PyPI through trusted publishing,
and creates the GitHub release with the changelog section as its notes. `docs/decisions/0003` says
why it works this way. PyPI has to know the publisher before the first release: project
`agents-commons`, this repo, workflow `release.yml`, environment `pypi`.

## License

MIT.
