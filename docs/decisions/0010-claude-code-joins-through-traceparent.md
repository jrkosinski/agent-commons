# 0010: Claude Code Joins the Turn's Trace Through TRACEPARENT

Decided 2026-12-13.

## Decision

The claude backend gives Claude Code the current span as `TRACEPARENT` and `TRACESTATE`, in W3C's
form, as decision 0008 has a backend pass a trace on. The flags are the span's: an unsampled span
goes as unsampled.

No backend passes on a trace from this process's environment. The claude and pod backends both
drop `TRACEPARENT`, `TRACESTATE`, `POD_TRACE_ID` and `POD_PARENT_SPAN` from what the child inherits,
and set only the current span's.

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
  still name the trace and its interaction span, which is what joins them to the moot's transcript.
  Marking it sampled would record spans for a trace the caller isn't recording

## Consequences

- The live check (13 December, one Haiku turn inside a sampled span of a made-up trace, Claude
  Code's tracing sent to a stand-in collector over OTLP/HTTP): its `claude_code.interaction` span
  named the turn's span as its parent, its model calls sat under it, and every event had the trace
  id. A second turn, unsampled, sent no spans, and its events had the trace id and the
  interaction's span id
- Claude Code's telemetry is its own to switch on (`CLAUDE_CODE_ENABLE_TELEMETRY`, and
  `CLAUDE_CODE_ENHANCED_TELEMETRY_BETA` with `OTEL_TRACES_EXPORTER` for spans), in this process's
  environment, which the backend passes on
- `--restricted` doesn't switch Claude Code's telemetry off
