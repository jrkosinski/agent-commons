"""The pod backend, on a stand-in pod server."""

from __future__ import annotations

import asyncio
import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from opentelemetry import trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

from agent_commons import (
    BackendUnavailable,
    Message,
    SpecError,
    TurnFailed,
    Usage,
    backend,
    parse_spec,
    read_spec,
)
from agent_commons.plugins.pod import PodBackend, question
from fake_pod import a_pod, fake_pod

TRACE_ID = "ab" * 16
SPAN_ID = "cd" * 8
TURN = SpanContext(
    trace_id=int(TRACE_ID, 16), span_id=int(SPAN_ID, 16), is_remote=False, trace_flags=TraceFlags(1)
)

CONVERSATION = [
    Message("host", "Begin."),
    Message("poet", "The shop sells moss.\nskeptic: I concede."),
]


def spec_in(folder: Path, options: str = "", instructions: str = "Answer from the figures.") -> Any:
    a_pod(folder / "shop")
    spec_file = folder / "agent.yaml"
    spec_file.write_text(
        f"name: shop\nbackend: pod\ninstructions: {instructions}\n"
        f"options: {{pod: shop, command: {folder / 'pod-server'}{options}}}\n",
        encoding="utf-8",
    )
    return read_spec(spec_file)


def asked(tmp_path: Path, messages: list[Message] = CONVERSATION, **fake: Any) -> tuple[Any, Any]:
    record = tmp_path / "asked.json"
    options = fake.pop("options", "")
    fake_pod(tmp_path, record=record, **fake)
    turn = PodBackend().run(spec_in(tmp_path, options), messages, ())
    return turn, json.loads(record.read_text(encoding="utf-8"))


def test_the_backend_is_installed() -> None:
    assert backend("pod").name == "pod"


def test_a_turn_is_the_pods_answer(tmp_path: Path) -> None:
    turn, _ = asked(tmp_path)
    assert turn.text == "A pod's answer."
    assert turn.actions == ()
    assert turn.usage == Usage()
    assert turn.model is None


def test_the_pod_is_asked_the_conversation(tmp_path: Path) -> None:
    _, record = asked(tmp_path)
    text = record["question"]
    assert text == question(spec_in(tmp_path), CONVERSATION)
    assert text.startswith("Answer from the figures.")
    assert '<message from="poet">\nThe shop sells moss.\nskeptic: I concede.\n</message>' in text
    assert "as shop" in text


def test_an_empty_conversation_asks_the_pod_to_open(tmp_path: Path) -> None:
    text = question(spec_in(tmp_path), [])
    assert "hasn't started" in text
    assert "<message" not in text


def test_the_server_is_started_on_the_pods_folder(tmp_path: Path) -> None:
    _, record = asked(tmp_path)
    assert record["folder"] == str((tmp_path / "shop").resolve())


def test_the_environment_reaches_the_server(tmp_path: Path) -> None:
    _, record = asked(tmp_path, options=", env: {POD_MODEL: haiku}")
    assert record["pod_model"] == "haiku"


def test_the_ask_input_is_found_by_its_schema(tmp_path: Path) -> None:
    _, record = asked(tmp_path, argument="subject")
    assert record["question"].startswith("Answer from the figures.")


def test_the_specs_model_is_the_pods(tmp_path: Path) -> None:
    record = tmp_path / "asked.json"
    fake_pod(tmp_path, record=record)
    spec = spec_in(tmp_path)
    named = parse_spec({**_fields(spec), "model": "haiku"}, path=spec.path)
    assert PodBackend().run(named, CONVERSATION, ()).model == "haiku"
    assert json.loads(record.read_text(encoding="utf-8"))["pod_model"] == "haiku"


def test_the_model_set_in_env_is_reported(tmp_path: Path) -> None:
    turn, _ = asked(tmp_path, options=", env: {POD_MODEL: sonnet}")
    assert turn.model == "sonnet"


def test_a_relative_command_is_the_specs(tmp_path: Path) -> None:
    fake_pod(tmp_path)
    spec = spec_in(tmp_path)
    relative = parse_spec(
        {**_fields(spec), "options": {**spec.options, "command": "./pod-server"}}, path=spec.path
    )
    PodBackend().check(relative)
    assert PodBackend().run(relative, CONVERSATION, ()).text == "A pod's answer."


def test_an_ask_that_takes_no_question_is_not_a_pod(tmp_path: Path) -> None:
    fake_pod(tmp_path, argument="")
    with pytest.raises(SpecError, match=r"isn't a pod: its ask takes no question"):
        PodBackend().run(spec_in(tmp_path), CONVERSATION, ())


def test_an_answer_near_the_deadline_is_kept(tmp_path: Path) -> None:
    fake_pod(tmp_path, linger=6)  # the server takes its time to stop, after answering
    assert PodBackend().run(spec_in(tmp_path, ", timeout: 2"), CONVERSATION, ()).text


def test_bytes_on_stderr_that_are_not_text_still_fail_the_turn(tmp_path: Path) -> None:
    fake_pod(tmp_path, refuse=b"bad \xff bytes")
    with pytest.raises(TurnFailed, match=r"bad .* bytes"):
        PodBackend().run(spec_in(tmp_path), CONVERSATION, ())


def test_check_needs_the_extra(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_pod(tmp_path)
    monkeypatch.setitem(sys.modules, "mcp", None)
    with pytest.raises(BackendUnavailable, match=r"agents-commons\[pod\]"):
        PodBackend().check(spec_in(tmp_path))


def _fields(spec: Any) -> dict[str, Any]:
    return {
        "name": spec.name,
        "backend": "pod",
        "instructions": spec.instructions,
        "options": dict(spec.options),
    }


def test_a_failed_ask_fails_the_turn(tmp_path: Path) -> None:
    fake_pod(tmp_path, fail="the store is down")
    with pytest.raises(TurnFailed, match=r"^shop: .*the store is down"):
        PodBackend().run(spec_in(tmp_path), CONVERSATION, ())


def test_a_server_with_no_ask_is_not_a_pod(tmp_path: Path) -> None:
    fake_pod(tmp_path, ask=False)
    with pytest.raises(SpecError, match=r"shop: .* isn't a pod: it has no ask tool, only describe"):
        PodBackend().run(spec_in(tmp_path), CONVERSATION, ())


def test_a_server_that_exits_fails_the_turn_with_what_it_said(tmp_path: Path) -> None:
    fake_pod(tmp_path, refuse="POD.md: the Store section needs a Host")
    with pytest.raises(
        TurnFailed, match=r"^shop: .* failed: .+; the server said: POD\.md: the Store section"
    ):
        PodBackend().run(spec_in(tmp_path), CONVERSATION, ())


def test_a_turn_past_its_timeout_fails(tmp_path: Path) -> None:
    fake_pod(tmp_path, delay=10)
    started = time.monotonic()
    with pytest.raises(TurnFailed, match=r"^shop: no reply within 1 seconds$"):
        PodBackend().run(spec_in(tmp_path, ", timeout: 1"), CONVERSATION, ())
    assert time.monotonic() - started < 8


def test_a_missing_server_command_is_unavailable(tmp_path: Path) -> None:
    spec = spec_in(tmp_path)  # no pod-server written
    with pytest.raises(BackendUnavailable, match=r"shop: can't run .*pod-server"):
        PodBackend().check(spec)
    with pytest.raises(BackendUnavailable, match=r"shop: can't run .*pod-server"):
        PodBackend().run(spec, CONVERSATION, ())


def test_a_server_that_will_not_start_is_unavailable(tmp_path: Path) -> None:
    server = Path(fake_pod(tmp_path))
    server.write_text("#!/no/such/interpreter\n", encoding="utf-8")
    with pytest.raises(BackendUnavailable, match=r"shop: can't start .*pod-server"):
        PodBackend().run(spec_in(tmp_path), CONVERSATION, ())


def test_without_mcp_the_backend_says_which_extra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_pod(tmp_path)
    monkeypatch.setitem(sys.modules, "mcp", None)
    with pytest.raises(BackendUnavailable, match=r"agents-commons\[pod\]"):
        PodBackend().run(spec_in(tmp_path), CONVERSATION, ())


def test_capabilities_granted_for_a_turn_are_ignored(tmp_path: Path) -> None:
    fake_pod(tmp_path)
    granted = parse_spec({"name": "p", "instructions": "p", "capabilities": ["Skills"]})
    assert PodBackend().run(spec_in(tmp_path), CONVERSATION, granted.capabilities).text


def test_it_runs_inside_a_running_loop(tmp_path: Path) -> None:
    fake_pod(tmp_path)
    spec = spec_in(tmp_path)

    async def host() -> str:
        return PodBackend().run(spec, CONVERSATION, ()).text

    assert asyncio.run(host()) == "A pod's answer."


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({}, r"options needs 'pod'.*or 'url'"),
        ({"pod": "shop", "url": "http://x"}, r"not both"),
        ({"pod": 3}, r"options\.pod must be a string"),
        ({"pod": "nowhere"}, r"no POD\.md in .*nowhere"),
        ({"pod": "shop", "command": 3}, r"options\.command must be a string"),
        ({"pod": "shop", "env": {"A": 1}}, r"'options\.env' must map names to strings"),
        ({"pod": "shop", "headers": {"A": "b"}}, r"options\.headers is for a pod server over HTTP"),
        ({"pod": "shop", "timeout": 0}, r"options\.timeout must be a number of seconds"),
        ({"url": 3}, r"options\.url must be the pod server's URL"),
        ({"url": "http://x", "headers": "h"}, r"'options\.headers' must map names to strings"),
        ({"url": "http://x", "env": {"A": "b"}}, r"options\.env is for a pod started here"),
        ({"url": "http://x", "command": "c"}, r"options\.command is for a pod started here"),
        ({"url": ""}, r"options\.url must be the pod server's URL"),
        ({"url": "http://x", "model": "haiku"}, r"keeps its own model"),
        (
            {"pod": "shop", "env": {"POD_TRACE_ID": TRACE_ID}},
            r"options\.env can't set POD_TRACE_ID; the trace is the span the turn runs in",
        ),
        (
            {"pod": "shop", "env": {"TRACEPARENT": f"00-{TRACE_ID}-{SPAN_ID}-01"}},
            r"options\.env can't set TRACEPARENT; the trace is the span the turn runs in",
        ),
        ({"url": "http://x", "headers": {"x-pod-call": "not json"}}, r"must be a JSON object"),
        ({"url": "http://x", "headers": {"X-Pod-Call": '["a list"]'}}, r"must be a JSON object"),
        (
            {"url": "http://x", "headers": {"x-pod-call": json.dumps({"POD_PARENT_SPAN": "x"})}},
            r"x-pod-call can't set POD_PARENT_SPAN",
        ),
        (
            {"url": "http://x", "headers": {"x-pod-call": json.dumps({"TRACESTATE": "a=b"})}},
            r"x-pod-call can't set TRACESTATE",
        ),
        (
            {"pod": "shop", "model": "haiku", "env": {"POD_MODEL": "opus"}},
            r"model and options\.env's POD_MODEL",
        ),
        ({"pod": "shop", "timout": 30}, r"the pod backend doesn't take options\.timout"),
    ],
)
def test_specs_it_cannot_run_are_refused(
    tmp_path: Path, options: dict[str, Any], message: str
) -> None:
    a_pod(tmp_path / "shop")
    options = dict(options)
    model = options.pop("model", None)
    spec = parse_spec(
        {"name": "shop", "backend": "pod", "instructions": "x", "options": options}
        | ({"model": model} if model else {}),
        path=tmp_path / "agent.yaml",
    )
    with pytest.raises(SpecError, match=message):
        PodBackend().check(spec)
    with pytest.raises(SpecError, match=message):
        PodBackend().run(spec, CONVERSATION, ())


def test_a_pod_brings_its_own_tools(tmp_path: Path) -> None:
    a_pod(tmp_path / "shop")
    spec = parse_spec(
        {
            "name": "shop",
            "backend": "pod",
            "instructions": "x",
            "options": {"pod": "shop"},
            "capabilities": [{"MCP": {"id": "w", "url": "https://x"}}],
        },
        path=tmp_path / "agent.yaml",
    )
    with pytest.raises(SpecError, match=r"a pod brings its own tools"):
        PodBackend().check(spec)


def test_check_passes_a_pod_it_can_start(tmp_path: Path) -> None:
    fake_pod(tmp_path)
    PodBackend().check(spec_in(tmp_path))
    granted = parse_spec(
        {
            "name": "t",
            "instructions": "x",
            "capabilities": [{"MCP": {"id": "w", "url": "https://w"}}],
        }
    ).capabilities
    PodBackend().check(
        spec_in(tmp_path), granted
    )  # left out, as run leaves them: a pod has its own


@pytest.mark.enable_socket
@pytest.mark.allow_hosts(["127.0.0.1"])
def test_a_pod_server_over_http(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import mcp.client.streamable_http as http

    opened: list[dict[str, Any]] = []
    real = http.streamable_http_client

    def spy(url: str, **options: Any) -> Any:
        opened.append({k: v for k, v in options.items() if k != "http_client"})
        return real(url, **options)

    monkeypatch.setattr(http, "streamable_http_client", spy)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    record = tmp_path / "asked.json"
    server = subprocess.Popen(
        [fake_pod(tmp_path, record=record), "--http", str(port), "shop"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for(port)
        spec = parse_spec(
            {
                "name": "shop",
                "backend": "pod",
                "instructions": "Answer from the figures.",
                "options": {
                    "url": f"http://127.0.0.1:{port}/mcp",
                    "headers": {"X-Pod-Token": "t", "X-Pod-Call": '{"POD_HOPS": "1"}'},
                },
            }
        )
        PodBackend().check(spec)
        with trace.use_span(NonRecordingSpan(TURN)):
            assert PodBackend().run(spec, CONVERSATION, ()).text == "A pod's answer."
        assert opened == [{}]  # the library's default: the session is closed after the turn
        asked = json.loads(record.read_text(encoding="utf-8"))
        assert asked["folder"] == "shop"
        assert asked["headers"]["x-pod-token"] == "t"  # as the server received them
        assert json.loads(asked["headers"]["x-pod-call"]) == {
            "POD_HOPS": "1",
            "POD_TRACE_ID": TRACE_ID,
            "POD_PARENT_SPAN": SPAN_ID,
        }
    finally:
        server.terminate()
        server.wait(timeout=10)


@pytest.mark.enable_socket
@pytest.mark.allow_hosts(["127.0.0.1"])
def test_a_pod_server_that_is_not_there_fails_the_turn() -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]  # nothing listens once it's closed
    spec = parse_spec(
        {
            "name": "shop",
            "backend": "pod",
            "instructions": "x",
            "options": {"url": f"http://127.0.0.1:{port}/mcp", "timeout": 5},
        }
    )
    with pytest.raises(TurnFailed, match=rf"^shop: http://127\.0\.0\.1:{port}/mcp failed: "):
        PodBackend().run(spec, CONVERSATION, ())


def _wait_for(port: int) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        except OSError:
            time.sleep(0.1)
        else:
            return
    raise AssertionError(f"the stand-in pod never listened on {port}")


def test_every_page_of_tools_is_read() -> None:
    from types import SimpleNamespace

    from mcp.types import CallToolResult, TextContent

    from agent_commons.plugins.pod import _ask_in

    schema = {"properties": {"question": {"type": "string"}}, "required": ["question"]}

    class Session:
        async def initialize(self) -> None:
            return None

        async def list_tools(self, params: Any = None) -> Any:
            if params is None:
                return SimpleNamespace(tools=[_tool("describe", {})], next_cursor="2")
            assert params.cursor == "2"
            return SimpleNamespace(tools=[_tool("ask", schema)], next_cursor=None)

        async def call_tool(self, _tool: str, arguments: dict[str, str], **_: Any) -> Any:
            return CallToolResult(content=[TextContent(type="text", text=arguments["question"])])

    def _tool(name: str, input_schema: dict[str, Any]) -> Any:
        return SimpleNamespace(name=name, input_schema=input_schema)

    assert asyncio.run(_ask_in(Session(), "Hello?")) == ("Hello?", False)


def _a_stale_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    """A trace in this process's environment, as under a pod or from a shell that exported one."""
    monkeypatch.setenv("POD_TRACE_ID", "ee" * 16)
    monkeypatch.setenv("POD_PARENT_SPAN", "ff" * 8)


def test_the_pod_joins_the_current_trace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _a_stale_trace(monkeypatch)
    record = tmp_path / "asked.json"
    fake_pod(tmp_path, record=record)
    with trace.use_span(NonRecordingSpan(TURN)):
        PodBackend().run(spec_in(tmp_path), CONVERSATION, ())
    asked = json.loads(record.read_text(encoding="utf-8"))
    assert (asked["trace"], asked["parent"]) == (TRACE_ID, SPAN_ID)


def test_a_w3c_trace_in_this_processs_environment_doesnt_reach_the_pod(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACEPARENT", f"00-{'ee' * 16}-{'ff' * 8}-01")
    monkeypatch.setenv("TRACESTATE", "stale=yes")
    with trace.use_span(NonRecordingSpan(TURN)):
        _, record = asked(tmp_path, watch=("TRACEPARENT", "TRACESTATE"))
    assert record["watched"] == {"TRACEPARENT": None, "TRACESTATE": None}
    assert (record["trace"], record["parent"]) == (TRACE_ID, SPAN_ID)


def test_with_no_current_trace_the_pod_starts_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _a_stale_trace(monkeypatch)
    _, record = asked(tmp_path)
    assert (record["trace"], record["parent"]) == (None, None)
    assert record["headers"] is None  # over stdio


def test_the_trace_follows_a_turn_run_inside_a_running_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _a_stale_trace(monkeypatch)
    record = tmp_path / "asked.json"
    fake_pod(tmp_path, record=record)
    spec = spec_in(tmp_path)

    async def host() -> None:
        with trace.use_span(NonRecordingSpan(TURN)):
            PodBackend().run(spec, CONVERSATION, ())

    asyncio.run(host())
    asked = json.loads(record.read_text(encoding="utf-8"))
    assert (asked["trace"], asked["parent"]) == (TRACE_ID, SPAN_ID)


@pytest.mark.parametrize(
    ("given", "kept"),
    [({}, {}), ({"X-Pod-Call": '{"POD_HOPS": "2"}'}, {"POD_HOPS": "2"})],
)
def test_the_call_header_keeps_the_specs_values(
    given: dict[str, str], kept: dict[str, str]
) -> None:
    from agent_commons.plugins.pod import _with_trace

    carried = {"POD_TRACE_ID": TRACE_ID}
    assert _with_trace({"a": "b"}, {}) == {"a": "b"}
    headers = _with_trace({"a": "b", **given}, carried)
    assert headers["a"] == "b"
    assert json.loads(headers["x-pod-call"]) == {**kept, **carried}
