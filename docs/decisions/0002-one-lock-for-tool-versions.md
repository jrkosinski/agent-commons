# 0002: One Lock for Tool Versions

Decided 2026-12-12.

## Decision

The development tools (ruff, mypy, pytest, pre-commit, twine, actionlint) are dependencies in
`pyproject.toml`, locked in `uv.lock`, and the pre-commit hooks run them with `uv run --frozen`.
The hook repos pre-commit itself fetches (its file checks, gitleaks) are pinned to commits. The
GitHub Actions are pinned to commit hashes. uv is pinned by `required-version`.

## Why

- One place says which version of each tool runs, locally and in CI, and `uv lock --check` fails
  CI when it drifts from `pyproject.toml`
- A tag or a branch name can be moved; a commit hash can't. The hooks and the actions run code on
  every commit, and pinning them to hashes means the code that ran is the code that was reviewed
- Dependabot updates all of them, each in its own weekly group, and after a week's cooldown, so a
  release that's pulled or patched in its first days never arrives

## Consequences

- Adding a tool is `uv add --dev`, or `uv add --group <group>` for one that a single hook or job
  needs, with the hook running `uv run --frozen --isolated --only-group <group>`
- The Go version gitleaks builds with is the one pin Dependabot doesn't move; it changes when a
  gitleaks bump raises its `go.mod`
