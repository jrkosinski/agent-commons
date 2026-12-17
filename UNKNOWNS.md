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
- **Message roles, settled for now.** The speaker on a `Message` was enough: the pydantic-ai backend
  tells the conversation from the agent's side (its turns as responses, the rest as named user
  messages) and says so in the instructions. A backend that needs a role hint hasn't appeared
- **Main isn't protected.** The rules in `CONTRIBUTING.md` are held by review until branch
  protection is switched on, which needs the first CI run so the check names exist
- **PyPI's trusted publisher isn't set up.** The release workflow is ready; PyPI has to be told
  the project (`agentcommons`), the repo, the workflow and the environment before the first tag
- **Trace ids, settled for pods and Claude Code.** `Turn` still reports no trace, and needn't: a
  turn run inside an OpenTelemetry span gives the span to the pod (decision 0008) or to Claude Code
  (decision 0010), whose own telemetry then names it as the parent. The pydantic-ai backend doesn't
  pass it on yet: pydantic-ai's spans follow the current one when `options.instrument` is on, and
  the stdio servers it starts get mcp's safe environment, with no trace in it

## 2026-12-13

- **A pod under Claude Code goes under the turn.** A pod granted to a claude participant gets the
  turn's span in its `env`, as a pod reads it, beside Claude Code's spans rather than under the tool
  call that asked it: that span is Claude Code's, and its docs give one to the Bash commands and
  hooks it runs, not to its stdio servers. A pod would need to read Claude Code's W3C variables, and
  Claude Code to give its servers its own span

## 2026-12-15

- **What a model makes of a pass.** A person's pass reaches the next agent as an empty message
  from them. Nothing has checked whether Claude Code or a pydantic-ai model reads it as a pass, or
  takes it as a cue to speak for them
- **A person's turn has no timeout.** A moot with a person in it waits on them; whether it needs a
  limit, and what happens at it, waits for a moot that's run with someone in it
- **Typing is the terminal's own.** Lines are read as the terminal gives them, so the person has
  backspace and nothing more: no arrow keys, no history, and nothing to fix a line already sent
- **A turn is one paragraph.** A blank line ends the turn, so a pasted text of several paragraphs
  goes in up to its first blank line, and the rest is thrown away at the next ask. A turn of more
  than one paragraph needs another way to end it

## 2026-12-17

- **A pass by the clock looks like a chosen one.** `options.wait` gives a moot the limit the
  2026-12-15 entry left open (decision 0012). A turn that passes when the wait runs out is the same
  empty turn as a blank line, in the transcript too; whether a moot needs to tell them apart waits
  for one that does
- **The clock starts at the ask.** What was said since the person last spoke is shown first, and
  they read it on the clock: a long stretch of conversation leaves less of the wait to start in
- **A wait on Windows.** Python's `select` watches only sockets there, and the check refuses a wait.
  Nothing has run on Windows to see it
- **A long first line can be lost.** The clock stops at the first line sent, and the terminal sends
  none until Enter: a person who starts a long first line late loses it when the wait runs out. The
  ask says to send a first line; whether people do, or a clock that stops at the first key is
  needed, waits for a moot with a wait in it
