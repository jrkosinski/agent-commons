# 0004: The Distribution Is `agentcommons`, the Repo Is `agent-commons`

Decided 2026-12-12. Replaced by 0015 on 2026-12-26: PyPI refused `agentcommons`.

## Decision

The repo, the project and the import are `agent-commons`, Agent Commons and `agent_commons`. The
package on PyPI is `agentcommons`.

## Why

PyPI normalizes `agent-commons`, `agent_commons` and `agent.commons` to one name, and that name
was taken before this project existed. `agentcommons` is a different name under PyPI's rules and
was free. A suffix (`agent-commons-py`) would have said less.

## Consequences

- `pip install agentcommons`, then `import agent_commons`. The README says so near the top
- The release workflow, the version test and PyPI's trusted publisher all use `agentcommons`
