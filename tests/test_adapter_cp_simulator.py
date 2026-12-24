"""The ocpp-cp-simulator adapter, driven against a mocked control endpoint (no real network).

The mock speaks the simulator's MCP endpoint: JSON-RPC 2.0 over ``POST /mcp``, a tool call
answered with one text content item that holds the tool's JSON result.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
import respx

from ocpp_test_suite import adapters
from ocpp_test_suite._framelog import FrameLog
from ocpp_test_suite.adapters import (
    ALL_CAPABILITIES,
    Adapter,
    AdapterSetupError,
    StationSpec,
)
from ocpp_test_suite.adapters.cp_simulator import CpSimulatorAdapter

BASE = "http://127.0.0.1:9700"
MCP = f"{BASE}/mcp"
CSMS = "ws://csms.internal:8080/ocpp"
SPEC = StationSpec(
    csms_url=CSMS,
    cp_id="CP-1",
    ocpp="1.6",
    password=None,
    security_profile=0,
    station={"vendor": "V", "model": "M", "serial": "S"},
)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in ("OCPP_CP_SIMULATOR_URL", "OCPP_CP_SIMULATOR_USER", "OCPP_CP_SIMULATOR_PASSWORD"):
        monkeypatch.delenv(name, raising=False)


class Daemon:
    """A fake control endpoint: records every tool call and answers from ``results``."""

    def __init__(self, router):
        self.calls: list[tuple[str, dict]] = []
        self.results: dict[str, object] = {}
        self.logs: list[dict] = []
        self.tool_errors: dict[str, str] = {}
        #: Errors served once each, in order, before the call is answered normally.
        self.error_queue: dict[str, list[str]] = {}
        self.rpc_methods: list[str] = []
        self.sse = False
        self.wrap: str | None = None
        self.scenarios: list[dict] = [{"scenarioId": "essential-cp-behavior-c1", "active": False}]
        self.session: str | None = None
        self.session_seen: list[str | None] = []
        self.after: dict[str, list[dict]] = {}
        #: Log entries added by successive calls of a tool, one list per call.
        self.after_queue: dict[str, list[list[dict]]] = {}
        router.post(MCP).mock(side_effect=self._answer)

    def _reply(self, request, payload: dict) -> httpx.Response:
        headers = {"mcp-session-id": self.session} if self.session else {}
        if self.sse:
            body = f"event: message\ndata: {json.dumps(payload)}\n\n"
            return httpx.Response(
                200, text=body, headers={"content-type": "text/event-stream", **headers}
            )
        return httpx.Response(200, json=payload, headers=headers)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.rpc_methods.append(body["method"])
        self.session_seen.append(request.headers.get("mcp-session-id"))
        if body["method"] == "initialize":
            result = {"serverInfo": {"name": "ocpp-cp-simulator"}, "capabilities": {}}
            return self._reply(request, {"jsonrpc": "2.0", "id": body["id"], "result": result})
        if body["method"].startswith("notifications/"):
            return httpx.Response(202)
        name, args = body["params"]["name"], body["params"]["arguments"]
        self.calls.append((name, args))
        if name == "cp_delete":
            self.logs = []  # the daemon keeps a log per station and drops it with the station
        self.logs.extend(self.after.get(name, []))
        if self.after_queue.get(name):
            self.logs.extend(self.after_queue[name].pop(0))
        key = f"{name}:{args.get('method')}" if name == "call_method" else name
        if self.error_queue.get(name):
            self.tool_errors[name] = self.error_queue[name].pop(0)
            queued = True
        else:
            queued = False
        key = key if key in self.tool_errors else name
        if key in self.tool_errors:
            content = {"content": [{"type": "text", "text": self.tool_errors[key]}]}
            if queued:
                del self.tool_errors[name]
            content["isError"] = True
            return self._reply(request, {"jsonrpc": "2.0", "id": body["id"], "result": content})
        if name == "get_logs":
            result: object = {self.wrap: self.logs} if self.wrap else self.logs
        elif name == "call_method" and args["method"] == "list_scenarios":
            result = self.scenarios
        else:
            result = self.results.get(name, {})
        text = json.dumps(result)
        content = {"content": [{"type": "text", "text": text}], "isError": False}
        return self._reply(request, {"jsonrpc": "2.0", "id": body["id"], "result": content})

    def called(self, name: str) -> list[dict]:
        return [args for tool, args in self.calls if tool == name]


@pytest.fixture
def api():
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def daemon(api):
    return Daemon(api)


def entry(message, kind="WebSocket", ts="2026-12-15T10:00:00.000Z", level=1):
    return {"timestamp": ts, "level": level, "type": kind, "message": message}


def make(**kwargs) -> CpSimulatorAdapter:
    kwargs.setdefault("poll_interval", 0)
    kwargs.setdefault("connect_timeout", 1)
    return CpSimulatorAdapter(**kwargs)


def connected_log() -> list[dict]:
    return [
        entry("WebSocket connected successfully", "WebSocket"),
        entry('Sent: [2,"b1","BootNotification",{}]'),
        entry('Received: [3,"b1",{"status":"Accepted"}]'),
    ]


# --- contract ----------------------------------------------------------------------------


def test_the_adapter_satisfies_the_contract_and_declares_every_capability():
    adapter = make()
    assert isinstance(adapter, Adapter)
    assert adapter.name == "ocpp-cp-simulator"
    assert adapter.capabilities() == ALL_CAPABILITIES


def test_the_adapter_is_registered_under_its_entry_point_name():
    assert "ocpp-cp-simulator" in adapters.installed_adapter_names()
    assert isinstance(adapters.load_adapter("ocpp-cp-simulator"), CpSimulatorAdapter)


# --- configuration -----------------------------------------------------------------------


async def test_the_default_endpoint_is_the_local_daemon(daemon):
    daemon.logs = connected_log()
    adapter = make()
    await adapter.open_station(SPEC)
    assert daemon.calls[0][0] == "cp_create"


async def test_the_url_comes_from_the_environment(api, monkeypatch):
    monkeypatch.setenv("OCPP_CP_SIMULATOR_URL", "http://sim.internal:9999/")
    router = api.post("http://sim.internal:9999/mcp").mock(
        return_value=httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 1, "result": {"content": [], "isError": False}},
        )
    )
    adapter = make(connect_timeout=0.05)
    with pytest.raises(AdapterSetupError):
        await adapter.open_station(SPEC)
    assert router.called


@pytest.mark.parametrize("url", ["", "ftp://x", "not a url", "http://"])
def test_a_bad_url_is_a_setup_error(url):
    with pytest.raises(AdapterSetupError, match="OCPP_CP_SIMULATOR_URL"):
        make(base_url=url or "nothing")


async def test_basic_auth_is_sent_when_user_and_password_are_set(api, monkeypatch):
    monkeypatch.setenv("OCPP_CP_SIMULATOR_USER", "alice")
    monkeypatch.setenv("OCPP_CP_SIMULATOR_PASSWORD", "s3cret-pw")
    seen = []

    def answer(request):
        seen.append(request.headers.get("authorization"))
        return httpx.Response(401)

    api.post(MCP).mock(side_effect=answer)
    adapter = make()
    with pytest.raises(AdapterSetupError) as info:
        await adapter.open_station(SPEC)
    assert seen and seen[0].startswith("Basic ")
    assert "rejected" in info.value.message


# --- opening -----------------------------------------------------------------------------


async def test_open_creates_and_connects_the_station(daemon):
    daemon.logs = connected_log()
    handle = await make().open_station(SPEC)
    assert handle == "CP-1"
    create = daemon.called("cp_create")[0]
    assert create["cpId"] == "CP-1"
    assert create["wsUrl"] == CSMS
    assert create["ocppVersion"] == "OCPP-1.6J"
    assert create["vendor"] == "V" and create["model"] == "M"
    assert daemon.called("cp_connect") == [{"cpId": "CP-1"}]
    assert daemon.rpc_methods[0] == "initialize"


async def test_open_maps_the_ocpp_version(daemon):
    daemon.logs = connected_log()
    await make().open_station(StationSpec(CSMS, "CP-2", "2.0.1", None, 0, {}))
    assert daemon.called("cp_create")[0]["ocppVersion"] == "OCPP-2.0.1"


async def test_open_maps_ocpp_21_to_the_daemons_version_name(daemon):
    daemon.logs = connected_log()
    await make().open_station(StationSpec(CSMS, "CP-3", "2.1", None, 0, {}))
    assert daemon.called("cp_create")[0]["ocppVersion"] == "OCPP-2.1"


async def test_a_password_becomes_basic_auth_of_the_station(daemon):
    daemon.logs = connected_log()
    spec = StationSpec(CSMS, "CP-1", "1.6", "pw", 1, {})
    await make().open_station(spec)
    assert daemon.called("cp_create")[0]["basicAuth"] == {"username": "CP-1", "password": "pw"}


async def test_security_profile_3_is_refused_before_any_request(daemon):
    spec = StationSpec(CSMS, "CP-1", "1.6", None, 3, {})
    with pytest.raises(AdapterSetupError, match="[Cc]ertificate"):
        await make().open_station(spec)
    assert daemon.calls == []


async def test_open_fails_when_the_csms_closes_before_any_answer(daemon):
    daemon.logs = [
        entry("WebSocket closed: code=1006, reason=connection refused, wasClean=false", "WebSocket")
    ]
    with pytest.raises(AdapterSetupError, match="CSMS"):
        await make().open_station(SPEC)
    assert daemon.called("cp_delete") == [{"cpId": "CP-1", "stopTransactions": False}]


async def test_open_times_out_when_nothing_happens(daemon):
    daemon.logs = []
    with pytest.raises(AdapterSetupError, match="did not connect"):
        await make(connect_timeout=0.05).open_station(SPEC)
    assert daemon.called("cp_delete")


async def test_a_tool_error_on_create_names_the_reason(daemon):
    daemon.tool_errors["cp_create"] = "invalid_params: wsUrl is not a WebSocket URL"
    with pytest.raises(AdapterSetupError, match="wsUrl is not a WebSocket URL"):
        await make().open_station(SPEC)


async def test_an_unreachable_daemon_is_a_setup_error_with_the_url(api):
    api.post(MCP).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert BASE in info.value.message
    assert "OCPP_CP_SIMULATOR_URL" in info.value.message


async def test_a_daemon_without_mcp_is_explained(api):
    api.post(MCP).mock(return_value=httpx.Response(404))
    with pytest.raises(AdapterSetupError, match="MCP"):
        await make().open_station(SPEC)


async def test_a_timeout_is_a_setup_error(api):
    api.post(MCP).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(AdapterSetupError, match="timed out"):
        await make().open_station(SPEC)


async def test_a_json_rpc_error_is_a_setup_error(api):
    api.post(MCP).mock(
        return_value=httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "no"}}
        )
    )
    with pytest.raises(AdapterSetupError, match="no"):
        await make().open_station(SPEC)


async def test_a_server_sent_event_answer_is_read(daemon):
    daemon.sse = True
    daemon.logs = connected_log()
    assert await make().open_station(SPEC) == "CP-1"


async def test_a_non_json_answer_is_a_setup_error(api):
    api.post(MCP).mock(return_value=httpx.Response(200, text="<html>nope</html>"))
    with pytest.raises(AdapterSetupError, match="not understand"):
        await make().open_station(SPEC)


# --- sending -----------------------------------------------------------------------------


async def opened(daemon, **kwargs):
    daemon.logs = connected_log()
    adapter = make(**kwargs)
    return adapter, await adapter.open_station(SPEC)


async def test_send_sends_the_payload_as_given_without_applying_the_answer(daemon):
    adapter, handle = await opened(daemon)
    daemon.results["send_ocpp_call"] = {"kind": "callResult", "messageId": "m-1", "payload": {}}
    message_id = await adapter.send(handle, "Heartbeat", {"x": 1})
    assert message_id == "m-1"
    assert daemon.called("send_ocpp_call") == [
        {
            "cpId": "CP-1",
            "action": "Heartbeat",
            "payload": {"x": 1},
            "skipValidation": True,
            "applyResponse": False,
        }
    ]


async def test_send_without_a_message_id_is_a_setup_error(daemon):
    adapter, handle = await opened(daemon)
    daemon.results["send_ocpp_call"] = {"kind": "callResult"}
    with pytest.raises(AdapterSetupError, match="message id"):
        await adapter.send(handle, "Heartbeat", {})


async def test_send_that_the_daemon_refuses_names_the_reason(daemon):
    adapter, handle = await opened(daemon)
    daemon.tool_errors["send_ocpp_call"] = "invalid_params: station has not booted"
    with pytest.raises(AdapterSetupError, match="has not booted"):
        await adapter.send(handle, "Heartbeat", {})


async def test_send_raw_writes_the_text_and_does_not_wait_for_an_answer(daemon):
    adapter, handle = await opened(daemon)
    await adapter.send_raw(handle, "[2,")
    assert daemon.called("send_raw_frame") == [
        {"cpId": "CP-1", "frame": "[2,", "waitMs": 0, "collectMs": 0}
    ]


async def test_an_unknown_handle_is_a_setup_error(daemon):
    with pytest.raises(AdapterSetupError, match="No open station"):
        await make().send("nope", "Heartbeat", {})


# --- replies -----------------------------------------------------------------------------


async def test_set_reply_with_a_result_arms_a_persistent_call_result(daemon):
    adapter, handle = await opened(daemon)
    await adapter.set_reply(handle, "Reset", {"status": "Rejected"})
    assert daemon.called("set_response_override") == [
        {
            "cpId": "CP-1",
            "action": "Reset",
            "mode": "callResult",
            "payload": {"status": "Rejected"},
            "persistent": True,
        }
    ]


async def test_set_reply_with_a_call_error_arms_a_persistent_call_error(daemon):
    adapter, handle = await opened(daemon)
    await adapter.set_reply(handle, "Reset", None, "NotSupported")
    assert daemon.called("set_response_override") == [
        {
            "cpId": "CP-1",
            "action": "Reset",
            "mode": "callError",
            "errorCode": "NotSupported",
            "errorDescription": "",
            "errorDetails": {},
            "persistent": True,
        }
    ]


async def test_set_reply_with_nothing_restores_the_default(daemon):
    adapter, handle = await opened(daemon)
    await adapter.set_reply(handle, "Reset", None, None)
    assert daemon.called("clear_response_overrides") == [{"cpId": "CP-1", "action": "Reset"}]


# --- network control ---------------------------------------------------------------------


async def test_disconnect_asks_the_daemon_to_disconnect(daemon):
    adapter, handle = await opened(daemon)
    await adapter.disconnect(handle)
    assert daemon.called("cp_disconnect") == [{"cpId": "CP-1", "stopTransactions": False}]


async def test_reconnect_connects_and_waits_for_the_next_connection(daemon):
    adapter, handle = await opened(daemon)
    await adapter.disconnect(handle)
    daemon.after["cp_connect"] = [
        entry("WebSocket closed: code=1000, reason=none, wasClean=true, cause=manual", "WebSocket"),
        entry("WebSocket connected successfully", "WebSocket"),
    ]
    await adapter.reconnect(handle)
    assert len(daemon.called("cp_connect")) == 2


async def test_reconnect_that_never_comes_back_is_a_setup_error(daemon):
    adapter, handle = await opened(daemon, connect_timeout=0.05)
    with pytest.raises(AdapterSetupError, match="did not reconnect"):
        await adapter.reconnect(handle)


async def test_close_station_deletes_it_and_forgets_the_handle(daemon):
    adapter, handle = await opened(daemon)
    await adapter.close_station(handle)
    assert daemon.called("cp_delete") == [{"cpId": "CP-1", "stopTransactions": False}]
    with pytest.raises(AdapterSetupError, match="No open station"):
        await adapter.send(handle, "Heartbeat", {})


async def test_close_station_tolerates_a_station_that_is_already_gone(daemon):
    adapter, handle = await opened(daemon)
    daemon.tool_errors["cp_delete"] = "not_found: no such charge point"
    await adapter.close_station(handle)


# --- frames ------------------------------------------------------------------------------


async def test_frames_become_directed_frames_and_events_in_order(daemon):
    adapter, handle = await opened(daemon)
    got = await adapter.frames(handle, 0)
    assert [(f.seq, f.direction, f.event) for f in got] == [
        (1, "event", "connected"),
        (2, "to_csms", None),
        (3, "from_csms", None),
    ]
    assert got[1].text == '[2,"b1","BootNotification",{}]'
    assert got[2].text == '[3,"b1",{"status":"Accepted"}]'


async def test_frames_after_a_sequence_number_returns_only_newer_ones(daemon):
    adapter, handle = await opened(daemon)
    assert [f.seq for f in await adapter.frames(handle, 2)] == [3]


async def test_a_new_poll_adds_only_new_entries(daemon):
    adapter, handle = await opened(daemon)
    await adapter.frames(handle, 0)
    daemon.logs = [*daemon.logs, entry('Sent: [2,"h1","Heartbeat",{}]', ts="2026-12-15T10:00:01Z")]
    got = await adapter.frames(handle, 3)
    assert [(f.seq, f.text) for f in got] == [(4, '[2,"h1","Heartbeat",{}]')]
    assert await adapter.frames(handle, 4) == []


async def test_a_log_that_scrolled_past_the_window_is_marked_with_a_gap(daemon):
    adapter, handle = await opened(daemon)
    await adapter.frames(handle, 0)
    daemon.logs = [entry('Sent: [2,"z","Heartbeat",{}]'), entry('Received: [3,"z",{}]')]
    got = await adapter.frames(handle, 3)
    assert [(f.direction, f.event) for f in got] == [
        ("event", "gap"),
        ("to_csms", None),
        ("from_csms", None),
    ]


async def test_a_close_is_an_event_with_its_code_and_reason(daemon):
    adapter, handle = await opened(daemon)
    daemon.logs = [
        *daemon.logs,
        entry("WebSocket closed: code=1011, reason=boom, wasClean=false", "WebSocket"),
    ]
    got = await adapter.frames(handle, 3)
    assert got[0].event == "closed"
    assert got[0].detail == {"code": 1011, "reason": "boom"}


async def test_other_log_lines_are_not_frames(daemon):
    adapter, handle = await opened(daemon)
    daemon.logs = [
        *daemon.logs,
        entry("Heartbeat timer started", "Heartbeat"),
        entry("Connector 1 status Available", "Status"),
        entry("Sending BootNotification", "OCPP"),
    ]
    assert await adapter.frames(handle, 3) == []


async def test_a_timestamp_becomes_unix_seconds(daemon):
    adapter, handle = await opened(daemon)
    got = await adapter.frames(handle, 0)
    assert got[0].at == pytest.approx(1797328800.0)


async def test_an_entry_without_a_readable_shape_is_skipped(daemon):
    adapter, handle = await opened(daemon)
    daemon.logs = [*daemon.logs, "junk", {"message": 5}, {"type": "OCPP", "message": None}]
    assert await adapter.frames(handle, 3) == []


# --- review findings: scrubbing, stale ids, log windows, sessions ------------------------


async def test_a_daemon_that_echoes_the_station_password_in_an_error_does_not_leak_it(daemon):
    daemon.tool_errors["cp_create"] = "invalid_params: basicAuth.password pw-123 is too short"
    spec = StationSpec(CSMS, "CP-1", "1.6", "pw-123", 1, {})
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(spec)
    assert "pw-123" not in info.value.message
    assert "***" in info.value.message


async def test_a_daemon_that_echoes_the_daemon_password_in_an_error_does_not_leak_it(
    daemon, monkeypatch
):
    monkeypatch.setenv("OCPP_CP_SIMULATOR_USER", "alice")
    monkeypatch.setenv("OCPP_CP_SIMULATOR_PASSWORD", "daemon-pw")
    daemon.tool_errors["cp_create"] = "internal: header Basic alice:daemon-pw rejected"
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert "daemon-pw" not in info.value.message


async def test_a_station_left_from_an_earlier_run_is_explained(daemon):
    daemon.tool_errors["cp_create"] = "invalid_params: charge point CP-1 already exists"
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert "already exists" in info.value.message
    assert "--cp-id" in info.value.message


async def test_a_reconnect_attempt_the_csms_closed_without_a_code_fails(daemon):
    adapter, handle = await opened(daemon)
    await adapter.disconnect(handle)
    daemon.after["cp_connect"] = [
        entry("WebSocket closed: reason=handshake refused, wasClean=false", "WebSocket")
    ]
    with pytest.raises(AdapterSetupError, match="closed the connection"):
        await adapter.reconnect(handle)


async def test_an_empty_log_after_entries_were_seen_adds_nothing(daemon):
    adapter, handle = await opened(daemon)
    await adapter.frames(handle, 0)
    daemon.logs = []
    assert await adapter.frames(handle, 3) == []


async def test_a_repeated_line_after_the_last_seen_one_is_still_new(daemon):
    adapter, handle = await opened(daemon)
    daemon.logs = [entry(f'Sent: [2,"m{n}","Heartbeat",{{}}]') for n in range(1, 6)]
    await adapter.frames(handle, 0)
    mark = len(adapter._stations["CP-1"].frames)
    again = [entry('Sent: [2,"m6","Heartbeat",{}]'), daemon.logs[-1]]
    daemon.logs = [*daemon.logs, *again]
    got = await adapter.frames(handle, mark)
    assert [f.text for f in got] == ['[2,"m6","Heartbeat",{}]', '[2,"m5","Heartbeat",{}]']


async def test_the_log_is_read_as_the_newest_window_oldest_first(daemon):
    adapter, handle = await opened(daemon)
    await adapter.frames(handle, 0)
    last = daemon.called("get_logs")[-1]
    assert last == {"cpId": "CP-1", "limit": 1000, "order": "asc"}


async def test_the_session_id_is_echoed_and_initialize_is_sent_once(daemon):
    daemon.session = "sess-1"
    adapter, handle = await opened(daemon)
    await adapter.send_raw(handle, "x")
    assert daemon.rpc_methods.count("initialize") == 1
    assert "notifications/initialized" in daemon.rpc_methods
    later = daemon.session_seen[daemon.rpc_methods.index("tools/call") :]
    assert later and all(seen == "sess-1" for seen in later)


# --- what the real daemon does (checked against a running daemon) -------------------------


async def test_the_scenario_the_daemon_seeds_is_removed_before_the_station_connects(daemon):
    daemon.logs = connected_log()
    await make().open_station(SPEC)
    names = [(n, a.get("method")) for n, a in daemon.calls]
    assert names.index(("call_method", "remove_scenario")) < names.index(("cp_connect", None))
    removal = [a for n, a in daemon.calls if a.get("method") == "remove_scenario"][0]
    assert removal["params"] == {"connector": 1, "scenarioId": "essential-cp-behavior-c1"}


async def test_a_daemon_with_no_seeded_scenario_is_fine(daemon):
    daemon.logs = connected_log()
    daemon.scenarios = []
    assert await make().open_station(SPEC) == "CP-1"
    assert not [a for n, a in daemon.calls if a.get("method") == "remove_scenario"]


async def test_a_scenario_that_cannot_be_removed_does_not_stop_the_open(daemon):
    daemon.logs = connected_log()
    daemon.tool_errors["call_method:remove_scenario"] = "invalid_params: nothing to remove"
    assert await make().open_station(SPEC) == "CP-1"


async def test_a_daemon_that_cannot_list_scenarios_is_fine(daemon):
    daemon.logs = connected_log()
    daemon.tool_errors["call_method:list_scenarios"] = "unknown_method: list_scenarios"
    assert await make().open_station(SPEC) == "CP-1"


async def test_the_close_reason_stops_at_the_next_field(daemon):
    adapter, handle = await opened(daemon)
    daemon.logs = [
        *daemon.logs,
        entry("WebSocket closed: code=1000, reason=none, wasClean=true, cause=manual"),
    ]
    got = await adapter.frames(handle, 3)
    assert got[0].detail == {"code": 1000, "reason": "none"}


async def test_frame_lines_of_either_log_type_are_frames(daemon):
    adapter, handle = await opened(daemon)
    daemon.logs = [*daemon.logs, entry('Sent: [2,"o1","Heartbeat",{}]', kind="OCPP")]
    assert [f.text for f in await adapter.frames(handle, 3)] == ['[2,"o1","Heartbeat",{}]']


# --- review B: cleanup on a lost create, non-JSON logs, statuses, URL credentials -----------


async def test_a_create_whose_answer_was_lost_is_deleted_again(api):
    answers = iter([httpx.ReadTimeout("slow")])
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["method"] == "initialize":
            ok = {"jsonrpc": "2.0", "id": body["id"], "result": {}}
            return httpx.Response(200, json=ok)
        if body["method"].startswith("notifications/"):
            return httpx.Response(202)
        name = body["params"]["name"]
        seen.append(name)
        if name == "cp_create":
            raise next(answers)
        content = {"content": [{"type": "text", "text": "{}"}], "isError": False}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": content})

    api.post(MCP).mock(side_effect=answer)
    with pytest.raises(AdapterSetupError, match="timed out"):
        await make().open_station(SPEC)
    assert seen == ["cp_create", "cp_delete"]


async def test_a_create_the_daemon_refused_is_not_deleted(daemon):
    daemon.tool_errors["cp_create"] = "invalid_params: bad wsUrl"
    with pytest.raises(AdapterSetupError):
        await make().open_station(SPEC)
    assert daemon.called("cp_delete") == []


async def test_a_log_answer_that_is_not_json_is_an_error_not_an_empty_log(api):

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["method"] in ("initialize",):
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {}})
        if body["method"].startswith("notifications/"):
            return httpx.Response(202)
        name = body["params"]["name"]
        text = "this is not json" if name == "get_logs" else "{}"
        content = {"content": [{"type": "text", "text": text}], "isError": False}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": content})

    api.post(MCP).mock(side_effect=answer)
    with pytest.raises(AdapterSetupError, match="not understand"):
        await make().open_station(SPEC)


@pytest.mark.parametrize("status", [400, 500, 502, 503])
async def test_another_http_error_names_its_status(api, status):
    api.post(MCP).mock(return_value=httpx.Response(status))
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert f"HTTP {status}" in info.value.message


@pytest.mark.parametrize("url", ["http://alice:pw@127.0.0.1:9700", "http://alice@127.0.0.1:9700"])
def test_a_url_with_credentials_is_refused_without_echoing_them(url):
    with pytest.raises(AdapterSetupError) as info:
        make(base_url=url)
    assert "alice" not in info.value.message and "pw" not in info.value.message
    assert "OCPP_CP_SIMULATOR_USER" in info.value.message


async def test_an_error_that_merely_contains_exist_is_not_blamed_on_a_stale_station(daemon):
    daemon.tool_errors["cp_create"] = "invalid_params: the directory does not exist"
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert "left over" not in info.value.message


# --- the last conditions the pin run found without a red test ------------------------------


async def test_the_private_client_is_kept_while_a_station_is_open_and_closed_after(daemon):
    adapter, handle = await opened(daemon)
    await adapter._release_client()
    assert adapter._owned is not None, "a station is still open: the client must stay"
    await adapter.close_station(handle)
    assert adapter._owned is None


@pytest.mark.parametrize("key", ["logs", "entries"])
async def test_a_log_answer_wrapped_in_an_object_is_read(daemon, key):
    adapter, handle = await opened(daemon)
    daemon.logs = [*daemon.logs, entry('Sent: [2,"w1","Heartbeat",{}]')]
    daemon.wrap = key
    got = await adapter.frames(handle, 3)
    assert [f.text for f in got] == ['[2,"w1","Heartbeat",{}]']


async def test_a_close_with_no_reason_still_names_one(daemon):
    daemon.logs = [entry("WebSocket closed: code=1006", "WebSocket")]
    with pytest.raises(AdapterSetupError, match="no reason given"):
        await make().open_station(SPEC)


# --- a station id the CSMS has not yet released -------------------------------------------

REFUSED = "connect_failed: Connection failed: code=1002 reason=Expected 101 status code"


async def released(daemon, **kwargs) -> CpSimulatorAdapter:
    """An adapter that has opened and closed CP-1, as it has between two scenarios."""
    daemon.logs = connected_log()
    adapter = make(**kwargs)
    await adapter.close_station(await adapter.open_station(SPEC))
    return adapter


async def test_a_refused_connect_right_after_the_id_was_released_is_retried(daemon):
    adapter = await released(daemon, settle_timeout=5)
    creates = len(daemon.called("cp_create"))
    daemon.error_queue["cp_connect"] = [REFUSED, REFUSED]
    daemon.after["cp_connect"] = connected_log()
    assert await adapter.open_station(SPEC) == "CP-1"
    assert len(daemon.called("cp_create")) - creates == 3
    # every refused attempt's station is removed before the next one is created
    assert len(daemon.called("cp_delete")) == 3


async def test_a_handshake_close_event_right_after_the_id_was_released_is_retried(daemon):
    adapter = await released(daemon, settle_timeout=5)
    creates = len(daemon.called("cp_create"))
    refusal = entry(
        "WebSocket closed: code=1006, reason=server rejected WebSocket connection: HTTP 401"
    )
    daemon.after_queue["cp_connect"] = [[refusal], connected_log()]
    assert await adapter.open_station(SPEC) == "CP-1"
    assert len(daemon.called("cp_create")) - creates == 2


async def test_the_connect_retry_is_bounded_by_the_settle_timeout(daemon):
    adapter = await released(daemon, settle_timeout=0.5, poll_interval=0.01)
    daemon.tool_errors["cp_connect"] = REFUSED
    creates = len(daemon.called("cp_create"))
    with pytest.raises(AdapterSetupError, match="Expected 101"):
        await adapter.open_station(SPEC)
    assert len(daemon.called("cp_create")) - creates >= 2


def test_the_default_settle_time_outlasts_a_csms_that_takes_five_seconds_to_notice():
    assert CpSimulatorAdapter()._settle_timeout >= 10


async def test_a_first_refused_connect_is_not_retried(daemon):
    daemon.tool_errors["cp_connect"] = REFUSED
    with pytest.raises(AdapterSetupError, match="Expected 101"):
        await make(settle_timeout=5).open_station(SPEC)
    assert len(daemon.called("cp_create")) == 1


async def test_other_connect_failures_are_not_retried_even_for_a_released_id(daemon):
    adapter = await released(daemon, settle_timeout=5)
    creates = len(daemon.called("cp_create"))
    daemon.tool_errors["cp_connect"] = "connect_failed: Connection failed: code=1006 reason=refused"
    with pytest.raises(AdapterSetupError, match="refused"):
        await adapter.open_station(SPEC)
    assert len(daemon.called("cp_create")) - creates == 1


async def test_a_station_deleted_after_a_failed_open_counts_as_released(daemon):
    daemon.tool_errors["cp_connect"] = "connect_failed: nope"
    adapter = make(settle_timeout=5)
    with pytest.raises(AdapterSetupError):
        await adapter.open_station(SPEC)
    del daemon.tool_errors["cp_connect"]
    daemon.after["cp_connect"] = connected_log()
    daemon.error_queue["cp_connect"] = [REFUSED]
    assert await adapter.open_station(SPEC) == "CP-1"


# --- the daemon's request limit -------------------------------------------------------------


def limit(daemon, api, *refusals):
    """Answer the next requests with ``refusals`` before the daemon answers normally."""
    queue = list(refusals)
    bodies: list[bytes] = []

    def answer(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content)
        return queue.pop(0) if queue else daemon._answer(request)

    api.post(MCP).mock(side_effect=answer)
    return bodies


def too_many(**headers):
    return httpx.Response(429, text="rate limit exceeded", headers=headers)


@pytest.fixture
def sleeps(monkeypatch):
    """Record the waits instead of spending them."""
    waited: list[float] = []

    async def sleep(seconds):
        waited.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    return waited


async def test_a_request_the_limit_refused_is_repeated_until_accepted(daemon, api):
    daemon.logs = connected_log()
    bodies = limit(daemon, api, too_many(), too_many())
    assert await make(rate_limit_wait=0.001).open_station(SPEC) == "CP-1"
    assert bodies[0] == bodies[1] == bodies[2], "the same request is repeated"
    assert len(daemon.called("cp_create")) == 1


async def test_a_limit_that_does_not_lift_ends_with_a_clear_error(api):
    route = api.post(MCP).mock(return_value=too_many())
    adapter = make(rate_limit_wait=0.01, rate_limit_timeout=0.5)
    with pytest.raises(AdapterSetupError, match="kept refusing.*request limit"):
        await adapter.open_station(SPEC)
    assert route.call_count > 1


@pytest.mark.parametrize(
    ("header", "expected"),
    [("2", 2.0), ("0.5", 0.5), ("0", 1.0), ("-3", 1.0), ("nan", 1.0), ("soon", 1.0)],
)
async def test_a_numeric_retry_after_sets_the_wait(daemon, api, sleeps, header, expected):
    daemon.logs = connected_log()
    limit(daemon, api, too_many(**{"Retry-After": header}))
    await make().open_station(SPEC)
    assert sleeps == [expected]


async def test_a_retry_after_beyond_the_limit_is_not_waited_for(api, sleeps):
    route = api.post(MCP).mock(return_value=too_many(**{"Retry-After": "3600"}))
    with pytest.raises(AdapterSetupError, match="request limit"):
        await make().open_station(SPEC)
    assert sleeps == [] and route.call_count == 1


@pytest.mark.parametrize("status", [400, 401, 404, 409, 422, 500, 503])
async def test_other_statuses_are_not_repeated(api, status):
    route = api.post(MCP).mock(return_value=httpx.Response(status))
    with pytest.raises(AdapterSetupError):
        await make().open_station(SPEC)
    assert route.call_count == 1


async def test_a_limit_during_the_connect_wait_does_not_hide_the_connection(daemon, api):
    # The waits run past the connect deadline; the log is still read before the deadline counts.
    daemon.logs = connected_log()
    queue = [too_many(), too_many()]

    def answer(request: httpx.Request) -> httpx.Response:
        if b"get_logs" in request.content and queue:
            return queue.pop(0)
        return daemon._answer(request)

    api.post(MCP).mock(side_effect=answer)
    adapter = make(connect_timeout=0.01, rate_limit_wait=0.02)
    assert await adapter.open_station(SPEC) == "CP-1"


# --- a refusal on reconnect -----------------------------------------------------------------

LOG_REFUSAL = "WebSocket closed: code=1002, reason=Expected 101 status code, wasClean=false"
DROPPED = "WebSocket closed: code=1000, reason=none, wasClean=true, cause=manual"


async def dropped(daemon, **kwargs):
    """A station that was accepted and then disconnected on purpose."""
    adapter, handle = await opened(daemon, **kwargs)
    daemon.after["cp_disconnect"] = [entry(DROPPED)]
    await adapter.disconnect(handle)
    return adapter, handle


@pytest.mark.parametrize("as_tool_error", [True, False])
async def test_a_refused_reconnect_is_retried_and_leaves_no_stray_close(daemon, as_tool_error):
    adapter, handle = await dropped(daemon, settle_timeout=5)
    if as_tool_error:
        daemon.error_queue["cp_connect"] = [REFUSED]
    daemon.after_queue["cp_connect"] = [
        [entry(LOG_REFUSAL)],
        [entry("WebSocket connected successfully")],
    ]
    connects = len(daemon.called("cp_connect"))
    await adapter.reconnect(handle)
    assert len(daemon.called("cp_connect")) - connects == 2
    assert len(daemon.called("cp_create")) == 1, "the station is kept"
    events = [f for f in await adapter.frames(handle, 0) if f.direction == "event"]
    assert [f.event for f in events] == ["connected", "closed", "connected"]
    assert events[1].detail["code"] == 1000


async def test_a_reconnect_that_stays_refused_is_bounded_by_the_settle_timeout(daemon):
    adapter, handle = await dropped(daemon, settle_timeout=0.5)
    daemon.tool_errors["cp_connect"] = REFUSED
    connects = len(daemon.called("cp_connect"))
    with pytest.raises(AdapterSetupError, match="could not run cp_connect.*Expected 101"):
        await asyncio.wait_for(adapter.reconnect(handle), 5)
    assert len(daemon.called("cp_connect")) - connects >= 2


async def test_a_reconnect_refused_in_the_log_for_good_names_the_csms(daemon):
    adapter, handle = await dropped(daemon, settle_timeout=0.5)
    daemon.after["cp_connect"] = [entry(LOG_REFUSAL)]
    with pytest.raises(AdapterSetupError, match="closed the connection.*Expected 101"):
        await asyncio.wait_for(adapter.reconnect(handle), 5)


async def test_a_close_without_a_code_after_a_refusal_is_left_out_with_it(daemon):
    adapter, handle = await dropped(daemon, settle_timeout=5)
    daemon.after_queue["cp_connect"] = [
        [entry(LOG_REFUSAL), entry("WebSocket closed: reason=none, wasClean=false")],
        [entry("WebSocket connected successfully")],
    ]
    await adapter.reconnect(handle)
    events = [f for f in await adapter.frames(handle, 0) if f.direction == "event"]
    assert [f.event for f in events] == ["connected", "closed", "connected"]
    assert events[1].detail["code"] == 1000


async def test_another_reconnect_failure_is_not_retried(daemon):
    adapter, handle = await dropped(daemon, settle_timeout=5)
    daemon.tool_errors["cp_connect"] = "connect_failed: Connection failed: code=1006 reason=refused"
    connects = len(daemon.called("cp_connect"))
    with pytest.raises(AdapterSetupError, match="reason=refused"):
        await adapter.reconnect(handle)
    assert len(daemon.called("cp_connect")) - connects == 1


async def test_a_close_reason_that_echoes_the_password_does_not_leak_it(daemon):
    daemon.logs = [entry("WebSocket closed: code=1006, reason=bad password hunter2-pw")]
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(StationSpec(CSMS, "CP-1", "1.6", "hunter2-pw", 1, {}))
    assert "hunter2-pw" not in info.value.message


async def test_a_late_drop_record_still_uses_up_the_disconnects_credit(daemon):
    adapter, handle = await opened(daemon, settle_timeout=5)
    await adapter.disconnect(handle)
    log = FrameLog(adapter, handle, "1.6", False)
    log.close_credit = 1
    await log.pull()
    late = entry("WebSocket closed: code=1006, reason=, wasClean=false")
    daemon.after_queue["cp_connect"] = [
        [late, entry(LOG_REFUSAL)],
        [entry("WebSocket connected successfully")],
    ]
    await adapter.reconnect(handle)
    daemon.logs.append(entry("WebSocket closed: code=1008, reason=policy, wasClean=true"))
    await log.pull()
    assert [f.detail["code"] for f in log.stray_closes] == [1008]
