"""The `agent-commons` command: check specs, list backends, run one turn."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from .agent import agent_from
from .registry import BackendUnavailable, TurnFailed, UnknownBackend, backends, check_spec
from .spec import SpecError, read_spec
from .turn import Message


def _check(paths: Sequence[str]) -> int:
    failed = 0
    for path in paths:
        try:
            spec = read_spec(path)
            check_spec(spec)
        except (SpecError, UnknownBackend, BackendUnavailable) as error:
            print(f"{path}: {error}", file=sys.stderr)
            failed += 1
            continue
        model = f" on {spec.model}" if spec.model else ""
        print(f"{path}: {spec.name}, backend {spec.backend}{model}")
    return 1 if failed else 0


def _backends() -> int:
    for name, installed in sorted(backends().items()):
        print(f"{name}\t{type(installed).__module__}.{type(installed).__qualname__}")
    return 0


def _run(path: str, prompt: str, speaker: str) -> int:
    try:
        agent = agent_from(read_spec(path))
    except (SpecError, UnknownBackend) as error:
        print(f"{path}: {error}", file=sys.stderr)
        return 1
    try:
        turn = agent.run([Message(speaker, prompt)])
    except (SpecError, BackendUnavailable, TurnFailed) as error:
        print(f"{path}: {error}", file=sys.stderr)
        return 1
    print(turn.text)
    return 0


def parser() -> argparse.ArgumentParser:
    """The command line."""
    top = argparse.ArgumentParser(prog="agent-commons", description=__doc__)
    commands = top.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="read specs and say whether each can run")
    check.add_argument("spec", nargs="+", help="spec files")
    commands.add_parser("backends", help="list the installed backends")
    run = commands.add_parser("run", help="give an agent one message and print its reply")
    run.add_argument("spec", help="the agent's spec file")
    run.add_argument("prompt", help="what to say to it")
    run.add_argument("--as", dest="speaker", default="user", help="who says it (default: user)")
    return top


def started_in() -> otel_context.Context:
    """The context a turn runs in: the program's, or the trace its environment names.

    A span the program already has is kept. Without one, TRACEPARENT and TRACESTATE are read as W3C
    has them, whatever OTEL_PROPAGATORS says, since those are W3C's names and Claude Code writes
    them: a Bash command it runs while its tracing is on has them, and a turn run from one goes
    under that command's span.
    """
    current = otel_context.get_current()
    carrier = {k.lower(): os.environ[k] for k in ("TRACEPARENT", "TRACESTATE") if k in os.environ}
    if not carrier or trace.get_current_span(current).get_span_context().is_valid:
        return current
    return TraceContextTextMapPropagator().extract(carrier, context=current)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line. Returns the exit code."""
    args = parser().parse_args(argv)
    if args.command == "check":
        return _check(args.spec)
    if args.command == "backends":
        return _backends()
    token = otel_context.attach(started_in())
    try:
        return _run(args.spec, args.prompt, args.speaker)
    finally:
        otel_context.detach(token)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
