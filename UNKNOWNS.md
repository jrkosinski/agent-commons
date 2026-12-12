# Unknowns

What building this uncovered and didn't settle, by date. An entry leaves once a decision record or
a change answers it.

## 2026-12-12

- **Main isn't protected.** The rules in `CONTRIBUTING.md` are held by review until branch
  protection is switched on, which needs the first CI run so the check names exist
- **PyPI's trusted publisher isn't set up.** The release workflow is ready; PyPI has to be told
  the project (`agentcommons`), the repo, the workflow and the environment before the first tag
- **The `claude` backend's dependency.** The headless Claude Code command builder it wants exists
  in context-pods (`context_pods.claude`), which brings Postgres and SQL dependencies with it. Copy
  the small module, or make context-pods an optional extra
- **Message roles.** `Message` has a speaker and no role. Each backend maps speakers to roles; the
  first model-calling backend will say whether that's enough or a role hint belongs on the message
- **Trace ids.** `Turn` reports no trace. The conversation platform assigns spans itself; a
  backend that produces its own trace (a pod's `ask` does) has nowhere to put it yet
