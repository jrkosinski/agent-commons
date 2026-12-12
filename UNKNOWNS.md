# Unknowns

What building this uncovered and didn't settle, by date. An entry leaves once a decision record or
a change answers it.

## 2026-12-13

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

## 2026-12-12

- **Main isn't protected.** The rules in `CONTRIBUTING.md` are held by review until branch
  protection is switched on, which needs the first CI run so the check names exist
- **PyPI's trusted publisher isn't set up.** The release workflow is ready; PyPI has to be told
  the project (`agentcommons`), the repo, the workflow and the environment before the first tag
- **The `claude` backend's dependency.** The headless Claude Code command builder it wants exists
  in context-pods (`context_pods.claude`), which brings Postgres and SQL dependencies with it. Copy
  the small module, or make context-pods an optional extra
- **Trace ids.** `Turn` reports no trace. The conversation platform assigns spans itself; a
  backend that produces its own trace (a pod's `ask` does) has nowhere to put it yet
