# 0013: Main and the Release Tags Are Protected

Decided 2026-12-25.

## Decision

Main takes a change only through a pull request, and a pull request merges only when CI's checks
have passed on a branch that's up to date with main. Nobody pushes to main directly, force-pushes it
or deletes it, and the owner is held to the same rules: there's no bypass. A pull request needs no
approving review.

Only a repo admin can create, move or delete a tag that starts with `v`, the tags the release
workflow publishes from. The `pypi` environment, the one PyPI's trusted publishing trusts, deploys
only from those tags.

The rules are GitHub rulesets, kept as JSON in `.github/rulesets/`. `tests/test_repo_rules.py`
holds them to the workflows: every CI job, with its matrix filled in, is a required check, and the
tag rule covers every tag pattern the release workflow runs on.

## Why

- The same rules as ai-voice-learner's decision 0025, taken over before the repo invites outside
  contributors (25 December 2026)
- Until now "a pull request for each change" and "CI passes" were rules review held. A failing
  check didn't block a merge, and a push to main ran CI only after it had landed
- The checks have to pass on the branch as it would merge. A branch behind main was tested against
  an older main; it takes main in and passes again before it merges
- The owner is the only maintainer, and GitHub doesn't let an author approve their own pull request.
  A required approval would block every merge, or need a bypass that would let a merge skip the
  checks too. The review is the one posted on the pull request
- With no bypass, getting around a rule means changing the ruleset: a deliberate step in the
  settings, where a bypass is a checkbox at merge time
- The required checks are pinned to the GitHub Actions app. Another app posting a status with the
  same name doesn't pass them
- The tag rule and the environment rule cover different gaps. The tag rule stops a writer who isn't
  an admin from making a release tag. The environment rule stops a workflow run from any branch, or
  from a tag outside the pattern, from getting a PyPI token. Decision 0003 relied on the owner being
  the only one with write access; these hold when that changes
- Rulesets cover tags as well as branches; one mechanism holds both rules, and GitHub imports and
  exports them as the JSON kept here

## Consequences

- A pull request behind main can't merge until it's brought up to date, with `gh pr update-branch`
  or a rebase, and CI has run again. Dependabot's pull requests each need it after the one before
  merges
- A change to the CI jobs changes the checks GitHub expects, and the test fails until the ruleset
  matches. A job or a Python version added is required once the ruleset is applied again, after the
  merge. A job renamed, or a version taken out, leaves a required check that nothing reports: the
  new ruleset is applied before that pull request can merge, and other open pull requests take main
  in to report the new names
- A pull request rule GitHub adds later takes its default until the file names it; the file names
  every one GitHub reported when the rules were applied
- Review reads the files; GitHub enforces what was last applied
- A release tag on the wrong commit that hasn't published is still deleted and pushed again by the
  owner, as decision 0003 has it

## Applying the Rules

The first time:

```sh
repo=repos/jrkosinski/agent-commons
gh api -X POST "$repo/rulesets" --input .github/rulesets/main.json
gh api -X POST "$repo/rulesets" --input .github/rulesets/release-tags.json
gh api -X PUT "$repo/environments/pypi" \
  -F "deployment_branch_policy[protected_branches]=false" \
  -F "deployment_branch_policy[custom_branch_policies]=true"
gh api -X POST "$repo/environments/pypi/deployment-branch-policies" -f name='v*' -f type=tag
```

After a change to a file, replace the ruleset by its id; posting the file again makes a second one:

```sh
repo=repos/jrkosinski/agent-commons
gh api "$repo/rulesets" --jq '.[] | "\(.id) \(.name)"'
gh api -X PUT "$repo/rulesets/<main's id>" --input .github/rulesets/main.json
gh api -X PUT "$repo/rulesets/<release tags' id>" --input .github/rulesets/release-tags.json
```

`gh api "$repo/rules/branches/main"` lists the rules GitHub applies to main.
