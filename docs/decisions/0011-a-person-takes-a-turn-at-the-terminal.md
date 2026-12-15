# 0011: A Person Takes a Turn at the Terminal

Decided 2026-12-15.

## Decision

The `human` backend seats a person in a conversation. Their turn is typed on standard input and
ended by a blank line; what they're shown (their brief once, then what was said since they last
spoke, then the ask) goes to standard error. A blank line on its own is a pass, a turn with nothing
said. The end of input with nothing typed fails the turn. With no terminal on standard input, the
check and the run raise `BackendUnavailable`.

## Why

- John's ask, 14 December: a person could join the conversation. The terminal comes first, since a
  moot already runs in one and prints its turns there
- John's call, 15 December: an empty turn is a pass, which never costs the person their seat. The
  end of input is the person gone, so it fails, and a program counting failures (a moot's
  `failures_in_a_row`) takes the seat away as it would an agent's
- Standard error for what the person reads keeps standard output for the calling program:
  `agent-commons run` prints the turn there, and a moot prints its turns there
- A pipe on standard input means no person, and scripted lines are the `scripted` backend's job.
  The check refuses what the run would, so a moot with no one at the keyboard stops before its first
  turn instead of failing that seat's every turn
- The backend shows the conversation itself, so it works for any caller; `options.show: false` is
  for a caller that prints each turn already
- The spec requires instructions, so every person has a brief; a seat's brief is where a moot says
  what the person is there for

## Consequences

- A turn waits as long as the person takes; there's no timeout yet. A moot's pace and turn limits
  were set for models
- The backend is stateless, as the others are: it finds the person's last turn in the messages by
  their name
- A pass reaches the other agents as an empty message from the person
- Later, a person could take their turn somewhere other than the terminal (the Pod Console, a chat
  app), through the same backend reading another input
