# 0011: A Person Takes a Turn at the Terminal

Decided 2026-12-15.

## Decision

The `human` backend seats a person in a conversation. Their turn is typed on standard input and
ended by a blank line; what they're shown (their brief once, then what was said since they last
spoke, then the ask) goes to standard error. A blank line on its own is a pass, a turn with nothing
said. The end of input with nothing typed means the person has gone: the turn fails, and so does
each later one of theirs, without asking. What was typed before the ask is thrown away. With no
terminal on standard input or standard error, the check and the run raise `BackendUnavailable`.

## Why

- John's ask, 14 December: a person could join the conversation. The terminal comes first, since a
  moot already runs in one and prints its turns there
- John's call, 15 December: an empty turn is a pass, which never costs the person their seat. The
  end of input is the person gone, so it fails, and a program counting failures (a moot's
  `failures_in_a_row`) takes the seat away as it would an agent's. At a terminal, Ctrl-D ends one
  read only, so the backend remembers it: otherwise the person would be asked again, turn after
  turn, until the count ran out
- Input waiting when the ask is shown was typed before the person saw what they were answering: an
  Enter pressed to see whether the program is alive, or the rest of a paste after its first blank
  line. Read as the turn, it would be a pass or a turn they never chose (the review of PR #10)
- Standard error for what the person reads keeps standard output for the calling program:
  `agent-commons run` prints the turn there, and a moot prints its turns there. Standard error has
  to be a terminal too, or the person is asked where they can't see it and the program waits on
  them with nothing on screen
- An agent's message is shown with its control characters taken out and its later lines indented,
  so it can't forge another speaker's line or send the terminal its own codes, as the claude and pod
  backends escape their message tags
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
- The backend finds the person's last turn in the messages by their name. The one thing it keeps
  is who has gone, by name, for as long as it lives, which for the registry's is the program's run
- A pass reaches the other agents as an empty message from the person
- Later, a person could take their turn somewhere other than the terminal (the Pod Console, a chat
  app), through the same backend reading another input
