# 0010: Claude Code Joins the Turn's Trace Through TRACEPARENT

Decided 2026-12-13.

## Decision

The claude backend gives Claude Code the current span as `TRACEPARENT` and `TRACESTATE`, in W3C's
form, as decision 0008 has a backend pass a trace on. The flags are the span's: an unsampled span
goes as unsampled.

Each stdio server in Claude Code's config gets the current span as a pod reads it, `POD_TRACE_ID`
and `POD_PARENT_SPAN`, as the pod backend's own server does.

No backend passes on a trace from this process's environment. The claude and pod backends both
drop `TRACEPARENT`, `TRACESTATE`, `POD_TRACE_ID` and `POD_PARENT_SPAN` from what the child inherits,
and set only the current span's. A spec can't set any of them where a child would read it.

A program chooses the trace it starts in: `agent-commons run` takes `TRACEPARENT` and `TRACESTATE`
from its environment as the parent of its turn, read as W3C has them, when the program has no span
of its own. A span it has comes first (14 December, from the review of agent-entmoot PR #6, whose
command had the same fault). They're W3C's names, and Claude Code writes them as W3C does, so
`OTEL_PROPAGATORS` doesn't change how they're read; `BAGGAGE` is left alone, since no backend
passes it on as part of a trace (the review of PR #9).

## Why

- Claude Code reads its parent from them. Its docs (monitoring, Traces) say `-p` and Agent SDK
  sessions read `TRACEPARENT` and `TRACESTATE` when each interaction span starts; interactive ones
  ignore them. The backend runs `claude -p`
- Pods got their own variables because that's what context-pods reads. Claude Code reads W3C's, and
  OpenTelemetry's propagator writes them, trace state included
- A trace left in this process's environment isn't the turn's. Claude Code sets `TRACEPARENT` on
  every Bash command it runs while tracing is on, so a program started from one has it, and a
  program run under a pod has the pod's variables. The claude backend passed its environment whole,
  and the pod backend dropped only context-pods' variables
- An unsampled span stays unsampled. Claude Code then records no spans of its own, but its events
  still name the trace and its interaction span. A backend can't tell a span made up for its ids
  from one a sampler left out, and forcing the flag would override the sampler. A caller that makes
  up ids and wants what it calls to record marks them sampled
- A stdio server under Claude Code is started by Claude Code, whose docs give its own span to the
  Bash commands and hooks it runs and not to its servers. The turn's span is the nearest the
  backend has, and a pod's telemetry then joins the moot's trace beside Claude Code's spans
- A program knows it was started for this run, and a backend inside a long-running one can't tell
  whether a variable in its environment is the turn's. Under Claude Code's Bash tool, the command's
  span is the parent `run` would want

## Consequences

- The live check (13 December, one Haiku turn inside a sampled span of a made-up trace, Claude
  Code's tracing sent to a stand-in collector over OTLP/HTTP): its `claude_code.interaction` span
  named the turn's span as its parent, its model calls sat under it, and every event had the trace
  id. A second turn, unsampled, sent no spans, and its events had the trace id and the
  interaction's span id
- A third turn granted the personal-context pod over stdio: the pod's telemetry for its ask named
  the turn's trace, and the turn's span as its parent
- Claude Code's telemetry is its own to switch on (`CLAUDE_CODE_ENABLE_TELEMETRY`, and
  `CLAUDE_CODE_ENHANCED_TELEMETRY_BETA` with `OTEL_TRACES_EXPORTER` for spans), in this process's
  environment, which the backend passes on
- `--restricted` doesn't switch Claude Code's telemetry off
- A program that holds conversations itself, agent-entmoot's command among them, makes the same
  choice for its own trace
