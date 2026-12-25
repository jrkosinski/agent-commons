## What and Why

<!-- What the change does, and what it's for. Link the issue it settles. -->

## How It Was Tested

<!-- The tests added or changed, and anything run by hand, with which backend. -->

## Checklist

- [ ] No test calls a model: a test that needs a backend uses a fake, and a backend's own tests use
      recorded responses
- [ ] Any `@pytest.mark.enable_socket` marker has its reason here
- [ ] A change a user would notice has a line under `## [Unreleased]` in `CHANGELOG.md`
- [ ] A new backend has its entry point in `pyproject.toml`, a row in the README's table and a
      docstring that shows a spec using it

## Decided and Left Open

<!-- What the change decided, and what it leaves open. The maintainer writes the decision records
and UNKNOWNS.md entries from this. -->
