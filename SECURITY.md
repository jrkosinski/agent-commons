# Security

## Reporting a Vulnerability

Report it privately: the repository's Security tab has a "Report a vulnerability" button, which
opens an advisory only you and the maintainer can see. Don't open an issue or a pull request for it.
Say what's affected, how to reproduce it and what it lets someone do.

## What Counts

A backend runs an agent with whatever its spec and the caller grant it (the `tools` passed to
`run` are granted beyond the spec's own), and what an agent does with a grant is the business of
whoever granted it. A vulnerability is anything that lets someone do more than that, for example:

- An agent reaching files, tools or servers that neither its spec nor the caller grants
- The package itself writing a key from the environment into a turn, an error or a trace, where no
  agent's action put it
- A spec that does something when it's only loaded
- The `human` backend letting what another speaker said take over the terminal
- The release workflow publishing from anywhere but a release tag

## Fixes

A fix goes into the next release; earlier versions don't get one.

## Keys

Keys belong in the environment, never in a spec. `CONTRIBUTING.md` says what to do when one reaches
a commit.
