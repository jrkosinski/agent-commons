# Unknowns

What building this uncovered and didn't settle, by date. An entry leaves once a decision record or
a change answers it.

## 2026-12-12

- **A pod's answer carries its footer.** A pod's `ask` ends its answer with its sources and a line
  of turns, cost and seconds, and the pod backend keeps them in the turn's text. A conversation may
  want them as the turn's metadata rather than its words; that would read context-pods' format
- **A pod server per turn.** Over stdio the pod's server starts for each turn and stops after it,
  about a second each. A conversation of many turns could keep it up, or use a server already
  running over HTTP (context-pods' `running.py` keeps them), which `url` already reaches
- **Reads outside the folder on a binary without `--restricted`.** On Claude Code 2.1.346,
  `--restricted` confines the read tools to the folder, and the live check confirmed it. On an older
  binary, with project settings only, the refusal rests on the permission mode approving nothing
  unlisted; that hasn't been run
- **The claude backend's dependency, settled.** The command builder is adapted from context-pods'
  `claude.py` into the backend. context-pods isn't on PyPI, and a git dependency would keep
  agentcommons off it. The two copies can drift; when context-pods is published, the backend could
  depend on it instead
- **A long conversation through the claude backend.** The whole transcript goes in on every turn,
  as text, with no caching across turns. Fine for short moots; a long one will want a window or
  Claude Code's session resume
- **The first real model call hasn't happened.** The pydantic-ai backend is tested on pydantic-ai's
  `TestModel` and `FunctionModel`; a call to Anthropic needs `ANTHROPIC_API_KEY` in the environment
  and `agent-commons run examples/skeptic/agent.yaml "Is the earth round?" --as host`
- **An MCP server over stdio in a spec.** pydantic-ai's `MCP` capability takes a `url`, and a
  `local` field whose spec form is a string; whether that string runs a command such as
  `pod-server <pod>` is untested. A context pod reached over stdio may need the `pod` backend, or a
  custom capability type
- **Message roles, settled for now.** The speaker on a `Message` was enough: the pydantic-ai backend
  tells the conversation from the agent's side (its turns as responses, the rest as named user
  messages) and says so in the instructions. A backend that needs a role hint hasn't appeared
- **Main isn't protected.** The rules in `CONTRIBUTING.md` are held by review until branch
  protection is switched on, which needs the first CI run so the check names exist
- **PyPI's trusted publisher isn't set up.** The release workflow is ready; PyPI has to be told
  the project (`agentcommons`), the repo, the workflow and the environment before the first tag
- **Trace ids, settled for pods.** `Turn` still reports no trace, and needn't: a turn run inside an
  OpenTelemetry span carries the span to the pod, whose own telemetry then names it as the parent
  (decision 0008). The claude and pydantic-ai backends don't carry it yet: pydantic-ai's spans
  follow the current one when `options.instrument` is on, and whether Claude Code takes a parent
  span from its environment is untested
