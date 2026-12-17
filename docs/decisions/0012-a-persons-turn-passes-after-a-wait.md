# 0012: A Person's Turn Passes After a Wait

Decided 2026-12-17.

## Decision

`options.wait` on a `human` spec gives the person that many seconds to send their first line. With
no line by then, the turn passes, the person is told, and a line half typed is thrown away. The
clock stops at the first line. Left out, the turn waits as long as it takes, as before. A wait
that isn't a number above zero and up to `MAX_WAIT` is a `SpecError`; where `select` can't watch
standard input, the check and the run raise `BackendUnavailable`.

## Why

- John's ask, 17 December: the person in a moot could be optional, their turn skipped when they
  don't take it in time
- A turn that runs out is a pass, as a blank line on its own is: it never counts as a failure, and
  the person keeps their seat and is asked again at their next turn
- The terminal hands input over a line at a time, at Enter; until then the program sees no keys. A
  clock running through the whole turn would cut a person off in the middle of any line; stopped at
  the first, it lets a person who has sent one finish. The ask says "send your first line", the
  thing the clock waits for (the review of PR #11)
- The half-typed line is thrown away when the time runs out. Left in the terminal, it would go to
  whatever reads it next, the shell once the moot ends
- `select` watches the stream without reading from it. A thread reading a line in the background
  would go on reading after the turn passed, and take the first line of the person's next turn
- The check refuses a wait it can't keep, and a moot learns that before its first turn. `select`
  can't take a timeout of centuries, and an integer too big for a float can't become one: a wait
  past `MAX_WAIT` is refused with the other bad waits (the review of PR #11)

## Consequences

- A pass by the clock and a pass the person chose are the same empty turn
- The clock starts at the ask, after the conversation is shown; the person reads it on the clock
- On Windows a person can take a seat, but not with a wait
- A person still typing their first line when the wait runs out loses it. A clock that stopped at
  the first key would take the terminal out of line mode, and the backend would have to do the
  line editing the terminal does now
