# 0003: A Version Tag Publishes, Through Trusted Publishing

Decided 2026-12-12.

## Decision

Pushing a tag `vX.Y.Z` publishes that version. The release workflow runs CI on the tagged commit,
checks that the commit is on main, checks the tag against the version in `pyproject.toml` and the
notes in `CHANGELOG.md`, builds the sdist and the wheel, checks their metadata, publishes them to
PyPI, and creates the GitHub release. Nothing waits for an approval.

PyPI accepts the upload through trusted publishing: the publish job proves to PyPI which repo,
workflow and environment it runs in, and gets a short-lived token for that upload. No PyPI token is
stored anywhere. The upload comes with attestations that tie each file to this workflow run.

The jobs are split by what they're allowed to do. Only the publish job can ask for a PyPI token,
and only the GitHub release job can write to the repo; the job that runs project code can do
neither. The build job uploads the files it built before any third-party tool runs in it, and the
publish job uploads those files unchanged.

## Why

- A stored token can leak and works until someone revokes it. A trusted-publishing token is minted
  per run, for one repo and one workflow
- The checks stop the release mistakes that are easiest to make: a tag on a commit that isn't on
  main, a tag that disagrees with the package, and a release with no notes. A test fails in CI
  whenever the current version has no changelog section, before anyone tags it
- CI runs again on the tagged commit. A tag can point at a commit that never ran CI
- Only the owner has write access to the repo, which pushing a tag needs, and CI has to pass first.
  An approval click would add a step to every release without stopping anything those don't

## Consequences

- PyPI has to know the publisher before the first release: the project name, the repo, the
  workflow file (`release.yml`) and the environment (`pypi`). Renaming the workflow file or the
  environment breaks publishing until PyPI is told
- A version can't be published twice. A broken release is fixed by releasing the next version, and
  a failed release run is retried with "Re-run failed jobs", which leaves the finished upload alone
