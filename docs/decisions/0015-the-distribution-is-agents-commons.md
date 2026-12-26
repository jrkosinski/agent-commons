# 0015: The Distribution Is `agents-commons`

Decided 2026-12-26. Replaces 0004.

## Decision

The package on PyPI is `agents-commons`. The repo, the project and the import stay `agent-commons`,
Agent Commons and `agent_commons`, and the command stays `agent-commons`.

## Why

- PyPI refused `agentcommons` when the trusted publisher was registered: "This project name is too
  similar to an existing project". Decision 0004 had it wrong. PyPI compares names with the
  separators taken out as well, and `agentcommons` is then the same as `agent-commons`, which
  another project holds
- `agents-commons` is still a different name with its separators taken out, and it was free on
  26 December 2026. It's John's choice, and the closest free name to the repo's
- The import didn't need to change. The other project's package installs a module named `commons`
  (its 0.5.0 wheel, read on 26 December 2026), and the two can be installed side by side
- Nothing had been published under the old name. The first release's publish job failed at PyPI,
  before any file was uploaded

## Consequences

- `pip install agents-commons`, then `import agent_commons`. The README says so near the top
- The release workflow, the version lookup, the extras named in the backends' messages and PyPI's
  trusted publisher all use `agents-commons`
- The `v0.1.0` tag was made on a commit that still builds `agentcommons`. It's deleted and pushed
  again on the commit that has this name, as decision 0013 allows for a tag that hasn't published
- A project that depends on the package by its old name from git, council-of-the-wise for one,
  names the new one when it moves its pin
