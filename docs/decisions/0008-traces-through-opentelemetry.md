# 0008: A Turn's Trace Travels as OpenTelemetry's Current Span

Decided 2026-12-12.

## Decision

agent-commons depends on `opentelemetry-api`, the API alone. A backend that can pass a trace on
reads OpenTelemetry's current span when its turn runs and gives the span's ids to whatever it
calls. `Turn` has no trace field: the caller already knows the span it ran the turn in.

The `pod` backend is the first. It gives a pod's server the span's trace id and span id as
`POD_TRACE_ID` and `POD_PARENT_SPAN` over stdio, or in the `x-pod-call` header over HTTP: what
context-pods reads now, so context-pods doesn't change.

## Why

- John's call, 12 December: the OpenTelemetry API over a context variable of this package's own.
  It does nothing until a program installs an SDK, pydantic-ai already speaks it, and anything
  else that speaks it joins the same trace
- John's call, 12 December: pods join through what they read today, not a W3C `traceparent` they'd
  have to learn first
- A span is in a context variable, and a backend's work run on a worker thread would lose it, so
  that work now takes the caller's trace with it. Only the trace: another context variable can
  hold something tied to the caller's loop
- The trace is the span's alone. A spec can't set `POD_TRACE_ID` or `POD_PARENT_SPAN`, and a pod
  started here doesn't inherit them from this process, where they could be left over from a pod
  this program runs under or a shell that exported them
- An unsampled span's ids go too. With no SDK installed every span is unsampled, and its ids are
  still what ties the pod's telemetry to the caller's own record of the turn

## Consequences

- The live check (12 December, the personal-context pod on Haiku, inside a span of a made-up
  trace) put that trace id on every event of the pod's telemetry, and the pod's span named the
  caller's as its parent
- A program that opens no span passes nothing on, and the pod starts a trace of its own, as before
