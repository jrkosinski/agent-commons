# Contributing

Issues and pull requests are welcome. This page says how a change gets in, what the checks
enforce, and what review looks for. The setup commands are in the README's Development section;
the first commit after `pre-commit install` builds gitleaks, the secret scan, with a Go toolchain
pre-commit downloads for it, which takes a minute, once.

## How a Change Gets In

- A branch and a pull request for each change, with one commit that says what changed and why
- CI passes: the lock file matches `pyproject.toml`; every pre-commit hook passes; the secret scan
  finds nothing in the history; the wheel builds and ships its types; and the tests pass on every
  supported Python version, with branch coverage above the floor in `pyproject.toml`
- A change a user would notice gets a line under `## [Unreleased]` in `CHANGELOG.md`
- A decision about the architecture, the tooling or the process gets a short dated record in
  `docs/decisions/`, numbered after the last one
- Anything a change leaves open, or found and didn't settle, goes in `UNKNOWNS.md` under the date

GitHub enforces the pull request and CI: main takes a change only through a pull request, and only
once CI's checks have passed on a branch that's up to date with main. The rules are in
`.github/rulesets/`, and `docs/decisions/0013` says why.

## What the Checks Enforce

**The package stays small.** It reads a spec, finds a backend and runs a turn. Serving, scheduling
and platform concerns belong to the packages that use it (`docs/decisions/0001`).

**Types are strict.** mypy runs in strict mode over `src`, `tests` and `scripts`.

**Tests can't open a network connection.** pytest blocks sockets in the test process. A test can
lift that with `@pytest.mark.enable_socket`, and a subprocess isn't covered, which is why review
holds the rule below as well.

## What Review Looks For

- **No test calls a model.** A test that needs a backend uses a fake, as `tests/conftest.py` does.
  A backend's own tests use recorded responses
- **No socket marker without a reason** in the pull request
- **A new backend comes with its entry point** in `pyproject.toml`, a row in the README's table,
  and a docstring that shows a spec using it

## Tools and Their Versions

The Python tools are pinned in `uv.lock`, each at a release at least a week old when it's added, and
so is every package it brings in, as Dependabot waits a week before proposing one.
`uv lock --upgrade-package <package>==<version>` moves one that came in too new. One that everyone
runs is a dev dependency (`uv add --dev <tool>`). One that a single job or hook needs gets its own
group (`uv add --group <group> <tool>`), and its hook runs it with `uv run --frozen --isolated
--only-group <group> <tool>`, as the `workflows` hooks do.

The rest are pinned where they're used: the hook repos to commits in `.pre-commit-config.yaml`,
gitleaks's Go version in `language_version` beside it, uv by `required-version` in
`pyproject.toml`, and the GitHub Actions to commit hashes in the workflows. Decision 0002 has the
reasons. Dependabot proposes the updates for all of them but the Go version.

## Secrets

Keys belong in the environment, never in a file or a spec. A backend that needs one reads it from
the environment and says which variable in its docstring.

- **Caught at commit time.** The hook stops the commit, and the key never reaches the history.
  Unstage it, move it to the environment, and commit again. Don't add it to `.gitleaksignore`: the
  fingerprint printed at commit time names no commit, and as an ignore entry it would skip every
  later match of that rule at that file and line
- **Found in the history.** Revoke the key first: removing it from the code leaves it in the
  history, where anyone who saw the commit still has it. Then add the fingerprint the history scan
  printed, which names the commit, to `.gitleaksignore`

## Releases

The maintainer releases, by tagging a version on main. The README's Releasing section has the
steps.
