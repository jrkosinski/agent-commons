# 0014: Outside Contributors

Decided 2026-12-25.

## Decision

The maintainer keeps the records. A contributor's pull request says what it decided and what it
left open, and the maintainer writes the decision record and the `UNKNOWNS.md` entry from that; a
contributor may propose one. The maintainer also edits a contribution's prose to the house style,
before or after the merge, and `CONTRIBUTING.md` states only the rules a change runs into most.

A first-time contributor's workflow runs wait for the maintainer's approval, GitHub's default for a
public repo, and `CONTRIBUTING.md` says so.

Issues come through a bug form or a proposal form, or a blank issue for anything else. A
vulnerability is reported privately, through GitHub's private vulnerability reporting, as
`SECURITY.md` says. The code of conduct is the Contributor Covenant 2.1.

## Why

- The records and the voice were written for two readers, the maintainer and Claude. Asking a
  stranger for a numbered decision record in a voice they've never read stops a small fix at the
  door
- A pull request's checks that wait on an approval look stuck to someone who doesn't know about the
  approval. Saying it costs a sentence
- The approval keeps a stranger's first push from running in the repo's workflows unseen. Once a
  contributor has had a pull request merged, their runs start on their own
- A proposal form puts a change that's out of scope in front of the maintainer before its code
  exists
- Blank issues stay on: a question or a docs problem fits neither form, and Discussions is off
- GitHub adds the "Report a security vulnerability" row to the new-issue page itself when private
  reporting is on; a contact link of our own would show it twice
- The Contributor Covenant is the one most contributors have already read
