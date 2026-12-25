# Contributing

Issues and pull requests are welcome. This page says what's in scope, how a change gets in, what
the checks enforce and what review looks for. The setup commands are in the README's Development section;
the first commit after `pre-commit install` builds gitleaks, the secret scan, with a Go toolchain
pre-commit downloads for it, which takes a minute, once.

Working on the code needs no Claude login and no model key. The tests run every backend as a fake
or on recorded responses, and a contributor can try the backends this far without one:

- `scripted` and `human` need nothing (`uv run agent-commons run examples/greeter/agent.yaml
  "welcome" --as host`)
- `pydantic-ai` runs on its offline model (`model: test`), or on a provider's key from the
  environment
- `claude` needs Claude Code installed and logged in
- `pod` needs context-pods, which isn't public yet

## What's In Scope

The package reads a spec, finds a backend and runs a turn: one spec, one interface, and the
backends as plugins. Serving, scheduling and platform concerns belong to the packages that use it
(`docs/decisions/0001`); council-of-the-wise, which schedules conversations among agents, is one. A
new backend can live in a package of its own and register through the `agent_commons.backends`
entry point, which needs nothing from this repo.

For anything bigger than a fix, open a proposal issue before the code. A change that's out of scope
is cheaper to turn down there than at review.

## How a Change Gets In

- A branch and a pull request for each change, with one commit that says what changed and why
- CI passes: the lock file matches `pyproject.toml`; every pre-commit hook passes; the secret scan
  finds nothing in the history; the wheel builds and ships its types; and the tests pass on every
  supported Python version, with branch coverage above the floor in `pyproject.toml`
- A change a user would notice gets a line under `## [Unreleased]` in `CHANGELOG.md`

GitHub enforces the pull request and CI: main takes a change only through a pull request, and only
once CI's checks have passed on a branch that's up to date with main. The rules are in
`.github/rulesets/`, and `docs/decisions/0013` says why.

A first pull request's checks don't start by themselves. GitHub holds a first-time contributor's
run until the maintainer approves it, and the checks show as waiting until then.

The maintainer keeps the records. A decision about the architecture, the tooling or the process
becomes a short dated record in `docs/decisions/`, and what a change leaves open goes in
`UNKNOWNS.md` under the date. Both are written from the pull request's description, which is why it
should say what the change decided and what it left open. A contributor may propose a record in the
pull request, and doesn't have to.

## Prose

The README, the changelog, the decision records and the docstrings are written in one house style.
The rules a change runs into most:

- No em-dashes, in any form: a comma, a colon, parentheses or a new sentence does the job
- Title Case for headings, sentence case everywhere else
- American spelling, and contractions (it's, doesn't)
- Say the thing: "A spec without `backend` runs on pydantic-ai", not "It's worth noting that a spec
  without `backend` runs on pydantic-ai"
- No end punctuation on bullets

Prose won't hold up a pull request. The maintainer edits it to fit, before or after the merge.

## What the Checks Enforce

**Types are strict.** mypy runs in strict mode over `src`, `tests` and `scripts`.

**Tests can't open a network connection.** pytest blocks sockets in the test process. A test can
lift that with `@pytest.mark.enable_socket`, and a subprocess isn't covered, which is why review
holds the rule below as well.

## What Review Looks For

The pull request template asks for each of these.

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

A vulnerability is reported privately, as `SECURITY.md` says, never in an issue.

## Conduct

`CODE_OF_CONDUCT.md` covers the issues, the pull requests and anywhere else the project is
discussed.

## Releases

The maintainer releases, by tagging a version on main. The README's Releasing section has the
steps.
