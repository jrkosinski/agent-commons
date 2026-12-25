# Security

## Reporting a Vulnerability

Report it privately: the repository's Security tab has a "Report a vulnerability" button, which
opens an advisory only the maintainer can see. Don't open an issue or a pull request for it. Say
what's affected, how to reproduce it and what it lets someone do.

## What Counts

A backend runs an agent with whatever its spec grants, and what an agent does with a grant is the
spec's business. A vulnerability is a backend doing more than that, for example:

- An agent reaching files, tools or servers its spec doesn't grant
- A key from the environment written into a turn, an error or a trace

## Fixes

A fix goes into the next release; earlier versions don't get one.

## Keys

Keys belong in the environment, never in a spec. `CONTRIBUTING.md` says what to do when one reaches
a commit.
