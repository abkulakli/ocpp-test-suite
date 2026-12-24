"""The SimItNow adapter, driven against a mocked API (no real network)."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from dataclasses import replace

import httpx
import pytest
import respx

from ocpp_test_suite import adapters
from ocpp_test_suite._framelog import FrameLog
from ocpp_test_suite.adapters import (
    ALL_CAPABILITIES,
    Adapter,
    AdapterSetupError,
    QuotaExceeded,
    StationSpec,
)
from ocpp_test_suite.adapters.simitnow import SimItNowAdapter, check_reachable_url

BASE = "https://api.simitnow.com"
KEY = "sk-test-secret-key-123"
CSMS = "wss://csms.example.test/ocpp"
PLANS = "https://www.simitnow.com/#pricing"
SPEC = StationSpec(
    csms_url=CSMS,
    cp_id="CP-1",
    ocpp="1.6",
    password=None,
    security_profile=0,
    station={"vendor": "V", "model": "M", "serial": "S"},
)
STATION = f"{BASE}/v2/cs/CP-1"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("SIMITNOW_API_KEY", raising=False)
    monkeypatch.delenv("SIMITNOW_API_URL", raising=False)


@pytest.fixture
def api():
    with respx.mock(assert_all_called=False) as router:
        yield router


def make(**kwargs) -> SimItNowAdapter:
    kwargs.setdefault("api_key", KEY)
    kwargs.setdefault("poll_interval", 0)
    kwargs.setdefault("connect_timeout", 5)
    return SimItNowAdapter(**kwargs)


# --- record builders (the public frame-log shapes) -------------------------------------


def opened(cursor="1-0", ts="2026-11-29T10:13:20.000Z"):
    return {
        "cursor": cursor,
        "timestamp": ts,
        "kind": "connection",
        "event": "opened",
        "url": f"{CSMS}/CP-1",
        "subprotocol": "ocpp1.6",
    }


def frame(cursor, direction, raw, ts="2026-11-29T10:13:21.000Z"):
    return {
        "cursor": cursor,
        "timestamp": ts,
        "kind": "frame",
        "direction": direction,
        "raw": raw,
    }


def closed(cursor="9-0", code=1000, reason="bye"):
    return {
        "cursor": cursor,
        "timestamp": "2026-11-29T10:14:00.000Z",
        "kind": "connection",
        "event": "closed",
        "code": code,
        "reason": reason,
    }


def failed(cursor="2-0", reason="connection refused"):
    return {
        "cursor": cursor,
        "timestamp": "2026-11-29T10:13:21.000Z",
        "kind": "connection",
        "event": "failed",
        "reason": reason,
    }


def gap_record(cursor="5-0", reason="queue_full", skipped=7):
    return {
        "cursor": cursor,
        "timestamp": "2026-11-29T10:13:30.000Z",
        "kind": "gap",
        "reason": reason,
        "skipped": skipped,
    }


def page(records, *, more=False, cursor=None, gap=False):
    last = cursor or (records[-1]["cursor"] if records else "0-0")
    return httpx.Response(
        200,
        json={
            "frames": records,
            "hasMore": more,
            "nextCursor": last,
            "gap": gap,
            "retentionSeconds": 86400,
        },
    )


def log_page(records, request):
    """The page the API would answer: only what comes after the ``after`` cursor."""
    after = request.url.params.get("after")
    start = int(after.split("-")[0]) if after else 0
    return page(records[start:], cursor=f"{len(records)}-0")


def serve(api, cp_id, records):
    """Serve ``records`` (a list a test may extend later) like the API does."""
    api.get(f"{BASE}/v2/cs/{cp_id}/frames").mock(side_effect=lambda r: log_page(records, r))


async def open_ready(adapter, api, records=None, spec=SPEC):
    api.put(f"{BASE}/v2/cs/{spec.cp_id}").respond(201, json={"id": spec.cp_id})
    api.log = list(records or [opened()])  # the live log: a test may append to it
    serve(api, spec.cp_id, api.log)
    return await adapter.open_station(spec)


# --- construction and the API key -----------------------------------------------------


def test_adapter_shape():
    adapter = make()
    assert isinstance(adapter, Adapter)
    assert adapter.name == "simitnow"
    assert adapter.capabilities() == ALL_CAPABILITIES


def test_entry_point_loads_the_adapter(monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_KEY", KEY)
    assert isinstance(adapters.load_adapter("simitnow"), SimItNowAdapter)


async def test_no_key_no_request(api):
    route = api.route().mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(AdapterSetupError, match="SIMITNOW_API_KEY"):
        await SimItNowAdapter().open_station(SPEC)
    assert not route.called


async def test_empty_key_counts_as_missing(api, monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_KEY", "")
    route = api.route().mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(AdapterSetupError, match="SIMITNOW_API_KEY"):
        await SimItNowAdapter().open_station(SPEC)
    assert not route.called


async def test_key_is_read_from_the_environment_when_the_adapter_is_built(api, monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_KEY", KEY)
    route = api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([opened()]))
    await SimItNowAdapter().open_station(SPEC)
    assert route.calls.last.request.headers["SIMITNOW-API-KEY"] == KEY


async def test_bad_key(api):
    api.put(STATION).respond(401, json={"error": "Unauthorized"})
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert info.value.message == "SimItNow rejected the API key"


async def test_forbidden_key_is_the_same_error(api):
    api.put(STATION).respond(403, json={"error": "Forbidden"})
    with pytest.raises(AdapterSetupError, match="rejected the API key"):
        await make().open_station(SPEC)


# --- the pre-flight URL check ----------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "ws://localhost:9000/ocpp",
        "wss://LOCALHOST/ocpp",
        "wss://localhost./ocpp",
        "ws://127.0.0.1:9000/ocpp",
        "ws://127.5.5.5/ocpp",
        "ws://10.1.2.3/ocpp",
        "ws://192.168.1.20:8080/ocpp",
        "ws://172.16.0.1/ocpp",
        "ws://172.31.255.254/ocpp",
        "ws://[::1]:9000/ocpp",
        "ws://169.254.1.1/ocpp",
        "ws://0.0.0.0:9000/ocpp",
        "ws://csms/ocpp",
        "ws://csms.local/ocpp",
        "ws://app.localhost/ocpp",
        "ws://csms.corp.internal/ocpp",
    ],
)
def test_private_urls_flagged(url):
    message = check_reachable_url(url)
    assert message is not None
    assert url in message
    assert "tunnel" in message
    assert "--tunnel" in message


@pytest.mark.parametrize(
    "url",
    [
        "wss://csms.example.test/ocpp",
        "ws://93.184.216.34:9000/ocpp",
        "ws://172.15.0.1/ocpp",
        "ws://172.32.0.1/ocpp",
        "wss://[2001:4860:4860::8888]/ocpp",
    ],
)
def test_public_urls_pass(url):
    assert check_reachable_url(url) is None


@pytest.mark.parametrize("url", ["", "not a url", "ws://[::1/ocpp"])
def test_unparsable_urls_are_left_to_the_simulator(url):
    assert check_reachable_url(url) is None


async def test_private_url_fails_before_any_request(api):
    route = api.route().mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(AdapterSetupError, match="tunnel"):
        await make().open_station(replace(SPEC, csms_url="ws://10.0.0.5:9000/ocpp"))
    assert not route.called


async def test_missing_key_is_reported_before_the_url_check(api):
    route = api.route().mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(AdapterSetupError, match="SIMITNOW_API_KEY"):
        await SimItNowAdapter().open_station(replace(SPEC, csms_url="ws://localhost/ocpp"))
    assert not route.called


# --- opening a station ----------------------------------------------------------------


async def test_open_station_waits_for_connected(api):
    put = api.put(STATION).respond(201, json={"id": "CP-1"})
    polls = api.get(f"{STATION}/frames")
    polls.side_effect = [page([]), page([]), page([opened()])]
    handle = await make(connect_timeout=30).open_station(SPEC)
    assert handle == "CP-1"
    assert polls.call_count == 3
    body = json.loads(put.calls.last.request.content)
    assert body["frameLog"] is True
    assert body["protocol"] == "ocpp1.6"
    assert put.calls.last.request.headers["SIMITNOW-API-KEY"] == KEY


async def test_ocpp_201_protocol_name(api):
    put = api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([opened()]))
    await make().open_station(replace(SPEC, ocpp="2.0.1"))
    assert json.loads(put.calls.last.request.content)["protocol"] == "ocpp2.0.1"


async def test_ocpp_21_protocol_name(api):
    put = api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([opened()]))
    await make().open_station(replace(SPEC, ocpp="2.1"))
    assert json.loads(put.calls.last.request.content)["protocol"] == "ocpp2.1"


async def test_polled_records_stay_in_the_cache_and_count_in_seq(api):
    adapter = make()
    handle = await open_ready(adapter, api, [opened()])
    frames = await adapter.frames(handle, 0)
    assert [f.seq for f in frames] == [1]
    assert frames[0].event == "connected"


@pytest.mark.parametrize("url", ["wss://csms.example.test/ocpp", "wss://csms.example.test/ocpp/"])
async def test_csms_url_is_sent_as_given_and_the_cp_id_is_not_appended(api, url):
    # The API appends the charge point id itself, so the adapter must leave the URL alone.
    put = api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([opened()]))
    await make().open_station(replace(SPEC, csms_url=url))
    assert json.loads(put.calls.last.request.content)["csmsUrl"] == url


async def test_password_becomes_basic_auth(api):
    put = api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([opened()]))
    await make().open_station(replace(SPEC, password="pw", security_profile=2))
    body = json.loads(put.calls.last.request.content)
    assert body["security"] == {"basicAuth": {"password": "pw"}}


async def test_no_password_sends_no_security_block(api):
    put = api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([opened()]))
    await make().open_station(SPEC)
    assert "security" not in json.loads(put.calls.last.request.content)


async def test_security_profile_3_is_refused_before_any_request(api):
    route = api.route().mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(AdapterSetupError, match="client certificate"):
        await make().open_station(replace(SPEC, security_profile=3))
    assert not route.called


async def test_unreachable_csms_message(api):
    api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([]))
    delete = api.delete(STATION).respond(200, json={"id": "CP-1"})
    with pytest.raises(AdapterSetupError) as info:
        await make(connect_timeout=0.02).open_station(SPEC)
    assert CSMS in info.value.message
    assert "tunnel" in info.value.message
    assert delete.called  # nothing is left behind


async def test_timeout_message_states_the_wait(api):
    api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([]))
    api.delete(STATION).respond(200, json={"id": "CP-1"})
    with pytest.raises(AdapterSetupError, match="within 0.02 seconds"):
        await make(connect_timeout=0.02).open_station(SPEC)


async def test_failed_record_names_the_csms_and_the_reason_and_deletes(api):
    api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([failed(reason="connection refused")]))
    delete = api.delete(STATION).respond(200, json={"id": "CP-1"})
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert CSMS in info.value.message
    assert "connection refused" in info.value.message
    assert delete.called


async def test_failed_record_without_a_reason(api):
    api.put(STATION).respond(201, json={"id": "CP-1"})
    record = failed()
    del record["reason"]
    api.get(f"{STATION}/frames").mock(return_value=page([record]))
    api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError, match="no reason given"):
        await make().open_station(SPEC)


async def test_closed_before_opened_is_a_failed_open(api):
    api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(
        return_value=page([closed(code=1006, reason="handshake rejected")])
    )
    api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError, match="handshake rejected"):
        await make().open_station(SPEC)


async def test_a_gap_record_while_waiting_does_not_end_the_wait(api):
    put = api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([gap_record(), opened("6-0")]))
    assert await make().open_station(SPEC) == "CP-1"
    assert put.called


async def test_wait_failure_does_not_hide_a_failing_delete(api):
    api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([failed()]))
    api.delete(STATION).respond(500, json={"error": "boom"})
    with pytest.raises(AdapterSetupError, match="connection refused"):
        await make().open_station(SPEC)


async def test_error_while_waiting_deletes_the_station(api):
    api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").respond(404, json={"error": "Simulator CP-1 not found"})
    delete = api.delete(STATION).respond(404, json={})
    with pytest.raises(AdapterSetupError, match="read the frame log"):
        await make().open_station(SPEC)
    assert delete.called


async def test_create_400_leaves_nothing_behind_and_shows_the_message(api):
    api.put(STATION).respond(400, json={"error": "Unsupported protocol: ocpp9"})
    delete = api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError, match="Unsupported protocol: ocpp9"):
        await make().open_station(SPEC)
    assert not delete.called


async def test_create_409_means_a_station_with_that_id_exists(api):
    api.put(STATION).respond(409, json={"error": "Simulator CP-1 exists"})
    delete = api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert "CP-1" in info.value.message
    assert "already exists" in info.value.message
    assert not delete.called  # it may belong to someone else's run


async def test_create_error_without_a_json_body_deletes_the_station(api):
    # A gateway error can hide a create that went through.
    api.put(STATION).respond(502, text="Bad gateway")
    delete = api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError, match="HTTP 502"):
        await make().open_station(SPEC)
    assert delete.call_count == 1


async def test_create_error_with_a_json_list_body_deletes_the_station(api):
    api.put(STATION).respond(500, json=["nope"])
    delete = api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError, match="HTTP 500"):
        await make().open_station(SPEC)
    assert delete.call_count == 1


async def test_create_5xx_with_a_failing_delete_still_reports_the_create_error(api):
    api.put(STATION).respond(503, json={"error": "overloaded"})
    api.delete(STATION).mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(AdapterSetupError, match="overloaded"):
        await make().open_station(SPEC)


async def test_network_error_names_the_base_url_and_cleans_up(api):
    api.put(STATION).mock(side_effect=httpx.ConnectTimeout("slow"))
    delete = api.delete(STATION).mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert BASE in info.value.message
    assert delete.called  # the create may have gone through before the timeout


# --- quota and limits -------------------------------------------------------------------


async def test_quota_error_mapped(api):
    api.put(STATION).respond(
        429,
        json={
            "error": "quota_exceeded",
            "message": "Daily message quota exceeded for this API key.",
            "message_limit": 1,
            "message_count": 2,
        },
    )
    delete = api.delete(STATION).respond(200, json={})
    with pytest.raises(QuotaExceeded) as info:
        await make().open_station(SPEC)
    assert info.value.plans_url == PLANS
    assert "Daily message quota" in info.value.message
    assert not delete.called


async def test_quota_error_without_a_message_has_a_default(api):
    api.put(STATION).respond(429, json={"error": "quota_exceeded"})
    with pytest.raises(QuotaExceeded, match="allowance"):
        await make().open_station(SPEC)


async def test_frame_log_limit_is_not_a_quota_error(api):
    api.put(STATION).respond(
        429, json={"error": "frame_log_limit", "message": "The account records its maximum."}
    )
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert not isinstance(info.value, QuotaExceeded)
    assert "maximum number of stations" in info.value.message
    assert "portal" in info.value.message
    assert not any(ch.isdigit() for ch in info.value.message)  # no limit is quoted


async def test_other_429_is_a_plain_setup_error(api):
    api.put(STATION).respond(429, json={"error": "slow_down"})
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert not isinstance(info.value, QuotaExceeded)
    assert "429" in info.value.message


# --- the key never leaks ----------------------------------------------------------------


async def test_api_key_never_in_exception_text(api):
    request = httpx.Request("PUT", STATION, headers={"SIMITNOW-API-KEY": KEY})
    api.put(STATION).mock(side_effect=httpx.ConnectError(f"failed with {KEY}", request=request))
    api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    exc = info.value
    assert KEY not in str(exc)
    assert KEY not in repr(exc)
    assert KEY not in exc.message
    assert exc.__cause__ is None
    assert exc.__context__ is None  # the httpx error, whose request holds the key, is not kept


def _leaky_error():
    request = httpx.Request("GET", STATION, headers={"SIMITNOW-API-KEY": KEY})
    return httpx.ReadError(f"broken with {KEY}", request=request)


async def test_api_key_never_reachable_from_a_frames_error(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.get(f"{STATION}/frames").mock(side_effect=_leaky_error())
    with pytest.raises(AdapterSetupError) as info:
        await adapter.frames(handle, 1)
    assert KEY not in str(info.value) and KEY not in repr(info.value)
    assert info.value.__context__ is None and info.value.__cause__ is None


async def test_api_key_never_reachable_from_a_send_error(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/messages").mock(side_effect=_leaky_error())
    with pytest.raises(AdapterSetupError) as info:
        await adapter.send(handle, "Heartbeat", {})
    assert KEY not in str(info.value) and KEY not in repr(info.value)
    assert info.value.__context__ is None and info.value.__cause__ is None


async def test_api_key_echoed_by_the_server_is_scrubbed(api):
    api.put(STATION).respond(400, json={"error": f"bad header {KEY}"})
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert KEY not in info.value.message
    assert "bad header" in info.value.message


# --- base URL override ------------------------------------------------------------------


async def test_base_url_from_the_environment(api, monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_URL", "https://staging.example.test/")
    put = api.put("https://staging.example.test/v2/cs/CP-1").respond(201, json={})
    api.get("https://staging.example.test/v2/cs/CP-1/frames").mock(return_value=page([opened()]))
    await make().open_station(SPEC)
    assert put.called


async def test_constructor_base_url_wins_over_the_environment(api, monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_URL", "https://staging.example.test")
    put = api.put("https://other.example.test/v2/cs/CP-1").respond(201, json={})
    api.get("https://other.example.test/v2/cs/CP-1/frames").mock(return_value=page([opened()]))
    await make(base_url="https://other.example.test").open_station(SPEC)
    assert put.called


async def test_default_base_url(api):
    put = api.put(STATION).respond(201, json={})
    api.get(f"{STATION}/frames").mock(return_value=page([opened()]))
    await make().open_station(SPEC)
    assert put.called


async def test_a_given_http_client_is_used_and_left_open(api):
    put = api.put(STATION).respond(201, json={})
    api.get(f"{STATION}/frames").mock(return_value=page([opened()]))
    api.delete(STATION).respond(200, json={})
    async with httpx.AsyncClient() as client:
        adapter = make(http=client)
        handle = await adapter.open_station(SPEC)
        await adapter.close_station(handle)
        assert not client.is_closed
    assert put.called


# --- send, send_raw, frames -------------------------------------------------------------


async def test_send_and_frames_roundtrip(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    post = api.post(f"{STATION}/messages").respond(
        202, json={"messageId": "abc-1", "response": None}
    )
    message_id = await adapter.send(handle, "Heartbeat", {})
    assert message_id == "abc-1"
    assert json.loads(post.calls.last.request.content) == {
        "action": "Heartbeat",
        "payload": {},
        "timeoutSeconds": 0,
    }
    call = '[2,"abc-1","Heartbeat",{}]'
    result = '[3,"abc-1",{"currentTime":"2026-11-29T10:13:22Z"}]'
    api.get(f"{STATION}/frames").mock(
        return_value=page([frame("2-0", "sent", call), frame("3-0", "received", result)])
    )
    frames = await adapter.frames(handle, 1)
    assert [(f.seq, f.direction, f.text) for f in frames] == [
        (2, "to_csms", call),
        (3, "from_csms", result),
    ]
    assert frames[0].event is None and frames[0].detail is None
    assert frames[0].at == pytest.approx(1795947201.0, abs=1)


async def test_send_response_with_a_non_string_message_id(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/messages").respond(200, json={"messageId": None, "response": {}})
    with pytest.raises(AdapterSetupError, match="message id"):
        await adapter.send(handle, "Heartbeat", {})


async def test_send_raw(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    post = api.post(f"{STATION}/messages").respond(200, json={"messageId": None, "response": None})
    await adapter.send_raw(handle, "[2,")
    assert json.loads(post.calls.last.request.content) == {"raw": "[2,"}


async def test_send_when_not_connected(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/messages").respond(
        409, json={"error": "not_connected", "message": "Station CP-1 has no open connection."}
    )
    with pytest.raises(AdapterSetupError, match="station is not connected"):
        await adapter.send(handle, "Heartbeat", {})


async def test_send_while_the_station_is_still_connecting_is_retried(api):
    adapter = make(connect_timeout=1)
    handle = await open_ready(adapter, api)
    route = api.post(f"{STATION}/messages")
    connecting = httpx.Response(
        409,
        json={"error": "Station CP-1 is still connecting", "connectionStatus": "connecting"},
        headers={"Retry-After": "1"},
    )
    route.side_effect = [connecting, connecting, httpx.Response(202, json={"messageId": "m1"})]
    assert await adapter.send(handle, "Heartbeat", {}) == "m1"
    assert route.call_count == 3


async def test_send_that_stays_connecting_gives_up(api):
    adapter = make(connect_timeout=0.02)
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/messages").respond(
        409, json={"error": "Station CP-1 is still connecting", "connectionStatus": "connecting"}
    )
    with pytest.raises(AdapterSetupError, match="still connecting"):
        await adapter.send(handle, "Heartbeat", {})


async def test_send_other_409_is_a_plain_error(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/messages").respond(409, json={"error": "something_else"})
    with pytest.raises(AdapterSetupError, match="something_else"):
        await adapter.send(handle, "Heartbeat", {})


async def test_send_quota_error_mapped(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/messages").respond(
        429, json={"error": "quota_exceeded", "message": "Used up."}
    )
    with pytest.raises(QuotaExceeded) as info:
        await adapter.send(handle, "Heartbeat", {})
    assert info.value.plans_url == PLANS


async def test_send_with_a_rejected_key(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/messages").respond(401, json={})
    with pytest.raises(AdapterSetupError, match="rejected the API key"):
        await adapter.send(handle, "Heartbeat", {})


async def test_unknown_handle(api):
    with pytest.raises(AdapterSetupError, match="No open station 'nope'"):
        await make().frames("nope", 0)


# --- frame log paging and conversion ----------------------------------------------------


async def test_frames_pages_until_has_more_is_false_and_numbers_continuously(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    route = api.get(f"{STATION}/frames")
    route.side_effect = [
        page([frame("2-0", "sent", "a"), frame("3-0", "received", "b")], more=True),
        page([frame("4-0", "sent", "c")], more=False),
    ]
    before = route.call_count
    frames = await adapter.frames(handle, 0)
    assert [(f.seq, f.text) for f in frames] == [(1, ""), (2, "a"), (3, "b"), (4, "c")]
    first = route.calls[before].request.url.params
    second = route.calls[before + 1].request.url.params
    assert first["after"] == "1-0"  # the cursor of the opened record read while opening
    assert second["after"] == "3-0"
    assert first["limit"] == "1000"
    # A later read continues from the stored cursor and the counter.
    route.side_effect = [page([frame("5-0", "received", "d")])]
    again = await adapter.frames(handle, 4)
    assert [(f.seq, f.text) for f in again] == [(5, "d")]
    assert route.calls.last.request.url.params["after"] == "4-0"


async def test_first_read_sends_no_after_cursor(api):
    adapter = make()
    api.put(STATION).respond(201, json={})
    route = api.get(f"{STATION}/frames").mock(return_value=page([opened()]))
    await adapter.open_station(SPEC)
    assert "after" not in route.calls[0].request.url.params


async def test_after_seq_filters_the_cache(api):
    adapter = make()
    handle = await open_ready(adapter, api, [opened(), frame("2-0", "sent", "a")])
    assert [f.seq for f in await adapter.frames(handle, 0)] == [1, 2]
    assert [f.seq for f in await adapter.frames(handle, 1)] == [2]
    assert await adapter.frames(handle, 2) == []


async def test_idle_poll_keeps_the_cursor_and_adds_nothing(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    route = api.get(f"{STATION}/frames").mock(return_value=page([], cursor="1-0"))
    assert await adapter.frames(handle, 1) == []
    assert route.calls.last.request.url.params["after"] == "1-0"


async def test_has_more_with_a_stuck_cursor_does_not_loop_forever(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.get(f"{STATION}/frames").mock(return_value=page([], more=True, cursor="1-0"))
    assert await asyncio.wait_for(adapter.frames(handle, 1), 2) == []


async def test_response_without_a_cursor_stops_paging(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.get(f"{STATION}/frames").mock(
        return_value=httpx.Response(200, json={"frames": [], "hasMore": True})
    )
    assert await asyncio.wait_for(adapter.frames(handle, 1), 2) == []


async def test_every_record_kind_is_converted(api):
    adapter = make()
    records = [
        opened("1-0"),
        frame("2-0", "sent", '[2,"1","Heartbeat",{}]'),
        frame("3-0", "received", '[3,"1",{}]'),
        gap_record("4-0", reason="queue_full", skipped=7),
        closed("5-0", code=1001, reason="going away"),
        failed("6-0", reason="refused"),
    ]
    handle = await open_ready(adapter, api, records)
    frames = await adapter.frames(handle, 0)
    summary = [(f.seq, f.direction, f.event, f.detail) for f in frames]
    assert summary == [
        (1, "event", "connected", {"url": f"{CSMS}/CP-1", "subprotocol": "ocpp1.6"}),
        (2, "to_csms", None, None),
        (3, "from_csms", None, None),
        (4, "event", "gap", {"reason": "queue_full", "skipped": 7}),
        (5, "event", "closed", {"code": 1001, "reason": "going away"}),
        (6, "event", "closed", {"code": None, "reason": "refused"}),
    ]
    assert frames[0].text == ""
    assert frames[3].text == ""
    assert frames[1].text == '[2,"1","Heartbeat",{}]'


async def test_gap_flag_on_the_response_becomes_a_gap_event(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.get(f"{STATION}/frames").mock(return_value=page([frame("9-0", "sent", "x")], gap=True))
    frames = await adapter.frames(handle, 1)
    assert [(f.seq, f.direction, f.event, f.detail) for f in frames] == [
        (2, "event", "gap", {"reason": "cursor_expired", "skipped": None}),
        (3, "to_csms", None, None),
    ]


async def test_unknown_records_are_skipped_but_do_not_break_numbering(api):
    adapter = make()
    unknown = [
        {"cursor": "2-0", "timestamp": "2026-11-29T10:13:21Z", "kind": "telemetry"},
        {"cursor": "3-0", "timestamp": "2026-11-29T10:13:21Z", "kind": "connection",
         "event": "renegotiated"},
        frame("4-0", "sideways", "x"),
        {"cursor": "5-0", "timestamp": "2026-11-29T10:13:21Z", "kind": "frame",
         "direction": "sent", "raw": 5},
        "not a record",
        frame("6-0", "sent", "real"),
    ]  # fmt: skip
    handle = await open_ready(adapter, api, [opened()] + unknown)
    frames = await adapter.frames(handle, 0)
    assert [(f.seq, f.text) for f in frames] == [(1, ""), (2, "real")]


async def test_timestamp_becomes_unix_seconds(api):
    adapter = make()
    handle = await open_ready(adapter, api, [opened(ts="2026-11-29T10:13:20.500Z")])
    (event,) = await adapter.frames(handle, 0)
    assert event.at == pytest.approx(1795947200.5)


@pytest.mark.parametrize(
    ("stamp", "expected"),
    [
        ("2026-11-29T10:13:20.5Z", 1795947200.5),
        ("2026-11-29T10:13:20.123456789Z", 1795947200.123456),
        ("2026-11-29T10:13:20Z", 1795947200.0),
        ("2026-11-29T10:13:20+00:00", 1795947200.0),
        ("2026-11-29T12:13:20+02:00", 1795947200.0),
        ("2026-11-29T12:13:20.250+0200", 1795947200.25),
    ],
)
async def test_timestamp_forms_a_server_may_send_all_become_unix_seconds(api, stamp, expected):
    """Python 3.10 reads fewer ISO forms than 3.11, so the adapter must not lean on the stdlib."""
    adapter = make()
    handle = await open_ready(adapter, api, [opened(ts=stamp)])
    (event,) = await adapter.frames(handle, 0)
    assert event.at == pytest.approx(expected, abs=1e-5)


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Python 3.10 cannot read these forms")
@pytest.mark.parametrize(
    "stamp", ["2026-11-29T10:13Z", "20261129T101320Z", "2026-11-29T10:13:20+02:00:00"]
)
async def test_timestamp_forms_only_newer_pythons_read_keep_working_there(api, stamp):
    """The Z and fraction fix must not narrow what Python 3.11+ already accepted."""
    import time

    adapter = make()
    before = time.time()
    handle = await open_ready(adapter, api, [opened(ts=stamp)])
    (event,) = await adapter.frames(handle, 0)
    assert event.at < before - 3600, "a 2026 stamp is read, not replaced by the current time"


async def test_timestamp_without_a_zone_is_utc(api):
    adapter = make()
    handle = await open_ready(adapter, api, [opened(ts="2026-11-29T10:13:20")])
    (event,) = await adapter.frames(handle, 0)
    assert event.at == pytest.approx(1795947200.0)


@pytest.mark.parametrize("bad", [None, "yesterday", 12, "2026-13-45T10:13:20Z"])
async def test_unusable_timestamp_falls_back_to_now(api, bad):
    import time

    adapter = make()
    record = opened()
    record["timestamp"] = bad
    before = time.time()
    handle = await open_ready(adapter, api, [record])
    (event,) = await adapter.frames(handle, 0)
    assert before <= event.at <= time.time()


async def test_frames_when_logging_was_not_enabled(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.get(f"{STATION}/frames").respond(
        409, json={"error": "frame_log_not_enabled", "message": "Created without frameLog."}
    )
    with pytest.raises(AdapterSetupError, match="frame_log_not_enabled|frameLog"):
        await adapter.frames(handle, 1)


async def test_executor_frame_log_ignores_gap_events(api):
    # A gap event is neither a call nor a close; the executor's view must accept it.
    adapter = make()
    handle = await open_ready(adapter, api, [opened(), gap_record("2-0")])
    log = FrameLog(adapter, handle, "1.6", False)
    await log.pull()
    assert [f.event for f in log.frames] == ["connected", "gap"]
    assert log.problems == []
    assert log.stray_closes == []


# --- replies ----------------------------------------------------------------------------


async def test_set_reply_and_restore(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    put = api.put(f"{STATION}/replies/Reset").respond(200, json={"action": "Reset"})
    delete = api.delete(f"{STATION}/replies/Reset").respond(200, json={"action": "Reset"})
    await adapter.set_reply(handle, "Reset", {"status": "Rejected"})
    assert json.loads(put.calls.last.request.content) == {"result": {"status": "Rejected"}}
    await adapter.set_reply(handle, "Reset", None)
    assert delete.call_count == 1
    assert put.call_count == 1


async def test_set_reply_call_error(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    put = api.put(f"{STATION}/replies/ClearCache").respond(200, json={})
    await adapter.set_reply(handle, "ClearCache", None, "NotSupported")
    assert json.loads(put.calls.last.request.content) == {
        "error": {"code": "NotSupported", "description": "", "details": {}}
    }


async def test_set_reply_reply_wins_when_both_are_given(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    put = api.put(f"{STATION}/replies/Reset").respond(200, json={})
    await adapter.set_reply(handle, "Reset", {"status": "Accepted"}, "NotSupported")
    assert json.loads(put.calls.last.request.content) == {"result": {"status": "Accepted"}}


async def test_set_reply_error_shows_the_server_message(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.put(f"{STATION}/replies/Reset").respond(
        400,
        json={"error": "too_many_replies", "message": "A station can have only so many replies."},
    )
    with pytest.raises(AdapterSetupError, match="only so many replies"):
        await adapter.set_reply(handle, "Reset", {"status": "Accepted"})


# --- network control --------------------------------------------------------------------


class ReconnectingStation:
    """A fake simulator whose reconnect takes a few polls, as a real WebSocket handshake does."""

    def __init__(self, api, outcome, *, polls=3):
        self.api, self.outcome, self.polls = api, outcome, polls
        self.up = True
        self.connect_called = False
        self.polls_after_connect = 0
        api.post(f"{STATION}/network/disconnect").mock(side_effect=self._disconnect)
        api.post(f"{STATION}/network/connect").mock(side_effect=self._connect)
        api.get(f"{STATION}/frames").mock(side_effect=self._frames)
        self.messages = api.post(f"{STATION}/messages").mock(side_effect=self._message)

    def _disconnect(self, request):
        self.up = False
        self.api.log.append(closed("2-0", code=1000, reason="network down"))
        return httpx.Response(200, json={})

    def _connect(self, request):
        self.connect_called = True
        return httpx.Response(200, json={})

    def _frames(self, request):
        if self.connect_called:
            self.polls_after_connect += 1
            if self.polls_after_connect == self.polls:
                self.api.log.extend(self.outcome)
                self.up = any(r.get("event") == "opened" for r in self.outcome)
        return log_page(self.api.log, request)

    def _message(self, request):
        if not self.up:
            return httpx.Response(409, json={"error": "not_connected"})
        return httpx.Response(202, json={"messageId": "m1", "response": None})


async def test_reconnect_then_send_like_the_reconnect_reboot_scenario(api):
    # Shipped order: disconnect, reconnect, then an immediate send. The send must not meet a
    # station that is still handshaking.
    adapter = make(poll_interval=0.001)
    handle = await open_ready(adapter, api)
    station = ReconnectingStation(api, [opened("3-0")])
    await adapter.disconnect(handle)
    await adapter.reconnect(handle)
    assert station.up
    assert await adapter.send(handle, "BootNotification", {}) == "m1"
    assert station.messages.call_count == 1  # no not_connected answer on the way
    events = [f.event for f in await adapter.frames(handle, 0) if f.direction == "event"]
    assert events == ["connected", "closed", "connected"]


async def test_reconnect_ignores_the_close_of_the_earlier_connection(api):
    # The close record of the disconnect can show up after the reconnect call.
    adapter = make(poll_interval=0.001)
    handle = await open_ready(adapter, api)
    ReconnectingStation(api, [closed("3-0", code=1000, reason="late"), opened("4-0")])
    await adapter.reconnect(handle)


async def test_reconnect_that_fails_names_the_reason(api):
    adapter = make(poll_interval=0.001)
    handle = await open_ready(adapter, api)
    ReconnectingStation(api, [failed("3-0", reason="connection refused")])
    with pytest.raises(AdapterSetupError) as info:
        await adapter.reconnect(handle)
    assert "connection refused" in info.value.message
    assert CSMS in info.value.message
    assert "reconnect" in info.value.message


async def test_reconnect_that_never_connects_times_out(api):
    adapter = make(poll_interval=0.001, connect_timeout=0.05)
    handle = await open_ready(adapter, api)
    ReconnectingStation(api, [])
    with pytest.raises(AdapterSetupError, match="did not reconnect.*within 0.05 seconds"):
        await adapter.reconnect(handle)


async def test_disconnect_and_reconnect(api):
    adapter = make(poll_interval=0.001)
    handle = await open_ready(adapter, api)
    ReconnectingStation(api, [opened("3-0")])
    await adapter.disconnect(handle)
    await adapter.reconnect(handle)


async def test_disconnect_when_already_down_is_fine(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/network/disconnect").respond(
        409, json={"error": "Simulator CP-1 is already disconnected"}
    )
    await adapter.disconnect(handle)


async def test_reconnect_when_already_up_does_not_wait(api):
    adapter = make(connect_timeout=0.05)
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/network/connect").respond(
        409, json={"error": "Simulator CP-1 is already connected"}
    )
    await adapter.reconnect(handle)  # no new connected event will ever come


CONNECTING = {"error": "Station CP-1 is still connecting", "connectionStatus": "connecting"}


async def test_disconnect_of_a_connecting_station_is_retried(api):
    adapter = make(poll_interval=0.001)
    handle = await open_ready(adapter, api)
    route = api.post(f"{STATION}/network/disconnect")
    route.side_effect = [
        httpx.Response(409, json=CONNECTING),
        httpx.Response(409, json=CONNECTING),
        httpx.Response(200, json={}),
    ]
    await adapter.disconnect(handle)
    assert route.call_count == 3


async def test_network_call_that_stays_connecting_gives_up(api):
    adapter = make(poll_interval=0.001, connect_timeout=0.02)
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/network/disconnect").respond(409, json=CONNECTING)
    with pytest.raises(AdapterSetupError, match="still connecting"):
        await adapter.disconnect(handle)


async def test_network_409_with_another_meaning_is_an_error(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/network/disconnect").respond(409, json={"error": "something_else"})
    with pytest.raises(AdapterSetupError, match="something_else"):
        await adapter.disconnect(handle)


async def test_disconnect_server_error_is_reported(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.post(f"{STATION}/network/disconnect").respond(500, json={"error": "boom"})
    with pytest.raises(AdapterSetupError, match="boom"):
        await adapter.disconnect(handle)


# --- cancellation, an id that is not free yet, bad URLs -----------------------------------


async def test_cancelled_open_deletes_the_station(api):
    api.put(STATION).respond(201, json={})
    polls = api.get(f"{STATION}/frames").mock(return_value=page([]))
    delete = api.delete(STATION).respond(200, json={})
    adapter = make(poll_interval=0.01, connect_timeout=30)
    task = asyncio.ensure_future(adapter.open_station(SPEC))
    while polls.call_count < 2:
        await asyncio.sleep(0.005)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert delete.call_count == 1
    assert adapter._stations == {}
    assert adapter._owned is None


async def test_cancelled_open_still_cancels_when_the_delete_fails(api):
    api.put(STATION).respond(201, json={})
    polls = api.get(f"{STATION}/frames").mock(return_value=page([]))
    api.delete(STATION).mock(side_effect=httpx.ConnectError("down"))
    adapter = make(poll_interval=0.01, connect_timeout=30)
    task = asyncio.ensure_future(adapter.open_station(SPEC))
    while polls.call_count < 1:
        await asyncio.sleep(0.005)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_create_409_right_after_our_own_delete_is_retried(api):
    adapter = make(poll_interval=0.001)
    handle = await open_ready(adapter, api)
    api.delete(STATION).respond(200, json={})
    await adapter.close_station(handle)
    put = api.put(STATION)
    before = put.call_count
    put.side_effect = [
        httpx.Response(409, json={"error": "Simulator CP-1 exists"}),
        httpx.Response(409, json={"error": "Simulator CP-1 exists"}),
        httpx.Response(201, json={"id": "CP-1"}),
    ]
    serve(api, "CP-1", [opened()])
    assert await adapter.open_station(SPEC) == "CP-1"
    assert put.call_count - before == 3


async def test_create_409_that_never_frees_is_reported_after_the_retries(api):
    adapter = make(poll_interval=0.001, settle_timeout=0.05)
    handle = await open_ready(adapter, api)
    api.delete(STATION).respond(200, json={})
    await adapter.close_station(handle)
    put = api.put(STATION).respond(409, json={"error": "Simulator CP-1 exists"})
    before = put.call_count
    with pytest.raises(AdapterSetupError, match="already exists"):
        await adapter.open_station(SPEC)
    assert put.call_count - before > 1


async def test_create_409_for_an_id_we_did_not_delete_is_not_retried(api):
    put = api.put(STATION).respond(409, json={"error": "Simulator CP-1 exists"})
    with pytest.raises(AdapterSetupError, match="already exists"):
        await make(settle_timeout=5).open_station(SPEC)
    assert put.call_count == 1


async def test_station_deleted_after_a_failed_wait_counts_as_released(api):
    adapter = make(poll_interval=0.001)
    api.put(STATION).respond(201, json={})
    api.get(f"{STATION}/frames").mock(return_value=page([failed()]))
    api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError):
        await adapter.open_station(SPEC)
    put = api.put(STATION)
    before = put.call_count
    put.side_effect = [httpx.Response(409, json={}), httpx.Response(201, json={})]
    serve(api, "CP-1", [opened()])
    await adapter.open_station(SPEC)
    assert put.call_count - before == 2


REFUSED = "server rejected WebSocket connection: HTTP 401"


async def _released_adapter(api, **kwargs):
    """An adapter that has already opened and closed CP-1, as it has between two scenarios."""
    adapter = make(**kwargs)
    api.delete(STATION).respond(200, json={})
    await open_ready(adapter, api)
    await adapter.close_station("CP-1")
    return adapter


@pytest.mark.parametrize("status", [401, 403, 429, 503])
async def test_a_handshake_refusal_right_after_the_id_was_released_is_retried(api, status):
    adapter = await _released_adapter(api, settle_timeout=5)
    put = api.put(STATION)
    before = put.call_count
    refused = REFUSED.replace("401", str(status))
    api.get(f"{STATION}/frames").mock(
        side_effect=[page([failed(reason=refused)]), page([opened()])]
    )
    assert await adapter.open_station(SPEC) == "CP-1"
    assert put.call_count - before == 2
    assert api.delete(STATION).call_count == 2  # the refused attempt's station was removed


async def test_the_retry_is_bounded_by_the_settle_timeout(api):
    adapter = await _released_adapter(api, settle_timeout=0.5, poll_interval=0.01)
    api.get(f"{STATION}/frames").mock(return_value=page([failed(reason=REFUSED)]))
    put = api.put(STATION)
    before = put.call_count
    with pytest.raises(AdapterSetupError, match="HTTP 401"):
        await adapter.open_station(SPEC)
    assert put.call_count - before >= 2, "a refusal inside the settle window is retried first"


async def test_a_first_refusal_is_not_retried(api):
    put = api.put(STATION).respond(201, json={"id": "CP-1"})
    api.get(f"{STATION}/frames").mock(return_value=page([failed(reason=REFUSED)]))
    api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError, match="HTTP 401"):
        await make(settle_timeout=5).open_station(SPEC)
    assert put.call_count == 1


@pytest.mark.parametrize(
    "reason", ["connection refused", "server rejected WebSocket connection: HTTP 404"]
)
async def test_other_failures_are_not_retried_even_for_a_released_id(api, reason):
    adapter = await _released_adapter(api, settle_timeout=5)
    put = api.put(STATION)
    before = put.call_count
    api.get(f"{STATION}/frames").mock(return_value=page([failed(reason=reason)]))
    with pytest.raises(AdapterSetupError, match=reason.split(": ")[-1]):
        await adapter.open_station(SPEC)
    assert put.call_count - before == 1


async def test_timeout_says_the_api_timed_out(api):
    api.put(STATION).mock(side_effect=httpx.ReadTimeout("slow"))
    delete = api.delete(STATION).respond(200, json={})
    with pytest.raises(AdapterSetupError) as info:
        await make().open_station(SPEC)
    assert "timed out" in info.value.message
    assert "Cannot reach" not in info.value.message
    assert BASE in info.value.message
    assert delete.called  # the create may have arrived before the timeout


@pytest.mark.parametrize("url", ["not a url", "ftp://x.test", "http://", "http://[::1"])
def test_malformed_api_url_from_the_environment_is_a_setup_error(monkeypatch, url):
    monkeypatch.setenv("SIMITNOW_API_URL", url)
    with pytest.raises(AdapterSetupError, match="SIMITNOW_API_URL"):
        SimItNowAdapter(api_key=KEY)


def test_malformed_api_url_from_the_constructor_is_a_setup_error():
    with pytest.raises(AdapterSetupError, match="SIMITNOW_API_URL"):
        SimItNowAdapter(base_url="ftp://x.test", api_key=KEY)


async def test_a_url_httpx_rejects_at_request_time_is_a_setup_error(api):
    adapter = make(base_url="https://exa\x01mple.test")
    with pytest.raises(AdapterSetupError, match="SIMITNOW_API_URL"):
        await adapter.open_station(SPEC)


# --- closing ----------------------------------------------------------------------------


async def test_close_station_deletes(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    delete = api.delete(STATION).respond(200, json={"id": "CP-1"})
    await adapter.close_station(handle)
    assert delete.call_count == 1
    assert delete.calls.last.request.headers["SIMITNOW-API-KEY"] == KEY
    with pytest.raises(AdapterSetupError, match="No open station"):
        await adapter.frames(handle, 0)


async def test_close_station_tolerates_a_station_that_is_already_gone(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.delete(STATION).respond(404, json={"error": "Simulator CP-1 not found"})
    await adapter.close_station(handle)


async def test_close_station_reports_other_errors_but_forgets_the_station(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.delete(STATION).respond(500, json={"error": "boom"})
    with pytest.raises(AdapterSetupError, match="boom"):
        await adapter.close_station(handle)
    with pytest.raises(AdapterSetupError, match="No open station"):
        await adapter.frames(handle, 0)


async def test_the_same_cp_id_can_be_opened_again_after_closing(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.delete(STATION).respond(200, json={})
    await adapter.close_station(handle)
    handle = await open_ready(adapter, api, [opened("7-0")])
    frames = await adapter.frames(handle, 0)
    assert [f.seq for f in frames] == [1]  # numbering starts again for a new station


async def test_own_http_client_is_closed_when_the_last_station_closes(api):
    adapter = make()
    handle = await open_ready(adapter, api)
    api.delete(STATION).respond(200, json={})
    await adapter.close_station(handle)
    assert adapter._owned is None


async def test_own_http_client_stays_while_another_station_is_open(api):
    adapter = make()
    first = await open_ready(adapter, api)
    other = replace(SPEC, cp_id="CP-2")
    second = await open_ready(adapter, api, spec=other)
    api.delete(STATION).respond(200, json={})
    await adapter.close_station(first)
    assert adapter._owned is not None
    api.delete(f"{BASE}/v2/cs/CP-2").respond(200, json={})
    await adapter.close_station(second)
    assert adapter._owned is None


async def test_cp_id_is_quoted_in_the_path(api):
    adapter = make()
    spec = replace(SPEC, cp_id="CP 1/x")
    put = api.put(f"{BASE}/v2/cs/CP%201%2Fx").respond(201, json={})
    api.get(f"{BASE}/v2/cs/CP%201%2Fx/frames").mock(return_value=page([opened()]))
    await adapter.open_station(spec)
    assert put.called


async def test_error_text_without_a_key_is_passed_through(api):
    # Closing a station on an adapter that never had a key: the server's text is kept as is.
    api.delete(STATION).respond(500, json={"error": "boom"})
    with pytest.raises(AdapterSetupError, match="boom"):
        await SimItNowAdapter().close_station("CP-1")


def test_check_ready_reports_a_missing_key_without_any_request(api):
    route = api.route().mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(AdapterSetupError, match="SIMITNOW_API_KEY"):
        make(api_key="").check_ready()
    assert not route.called


def test_check_ready_passes_with_a_key():
    assert make().check_ready() is None


# --- a refusal on reconnect -----------------------------------------------------------------


class RefusingStation:
    """A station whose handshake the CSMS refuses for a while, as the simulator behaves.

    Each attempt logs the next of ``outcomes``; the last one repeats. After a failed attempt the
    station sleeps ``backoff`` seconds and then tries again by itself; ``disconnect`` and
    ``connect`` do not cut that sleep short. ``drop`` is what the announced disconnect logs.
    """

    def __init__(self, api, outcomes, *, backoff=0.02, drop=None):
        self.api, self.outcomes, self.backoff = api, list(outcomes), backoff
        self.drop = [closed("2-0", code=1006, reason="")] if drop is None else drop
        self.calls: list[str] = []
        self.next_attempt: float | None = None
        api.post(f"{STATION}/network/disconnect").mock(side_effect=self._disconnect)
        api.post(f"{STATION}/network/connect").mock(side_effect=self._connect)
        api.get(f"{STATION}/frames").mock(side_effect=self._frames)

    def _disconnect(self, request):
        self.calls.append("disconnect")
        self.api.log.extend(self.drop)
        self.drop = []
        return httpx.Response(200, json={})

    def _connect(self, request):
        self.calls.append("connect")
        if self.next_attempt is None:
            self._attempt()
        return httpx.Response(200, json={})

    def _attempt(self):
        more = len(self.outcomes) > 1
        records = self.outcomes.pop(0) if more else self.outcomes[0]
        self.api.log.extend(records)
        up = any(r.get("event") == "opened" for r in records)
        self.next_attempt = None if up else time.monotonic() + self.backoff

    def _frames(self, request):
        if self.next_attempt is not None and time.monotonic() >= self.next_attempt:
            self._attempt()
        return log_page(self.api.log, request)


async def _dropped(api, outcomes, *, backoff=0.02, drop=None, **kwargs):
    kwargs.setdefault("poll_interval", 0.001)
    adapter = make(**kwargs)
    handle = await open_ready(adapter, api)
    station = RefusingStation(api, outcomes, backoff=backoff, drop=drop)
    await adapter.disconnect(handle)
    return adapter, handle, station


async def _executor_log(adapter, handle):
    """The executor's log as it stands after its ``disconnect`` step."""
    log = FrameLog(adapter, handle, "1.6", False)
    log.close_credit = 1
    await log.pull()
    return log


@pytest.mark.parametrize(
    "refusal",
    [failed("3-0", reason=REFUSED), closed("3-0", code=1006, reason=REFUSED)],
    ids=["failed", "closed-with-code"],
)
async def test_a_refused_reconnect_waits_for_the_stations_own_next_attempt(api, refusal):
    # The backoff outlasts the settle timeout: the connect wait is what bounds it.
    adapter, handle, station = await _dropped(
        api, [[refusal], [opened("4-0")]], backoff=0.1, settle_timeout=0.01
    )
    log = await _executor_log(adapter, handle)
    await adapter.reconnect(handle)
    assert station.calls == ["disconnect", "connect"], "nothing can hurry the station"
    await log.pull()
    assert [f.event for f in log.frames] == ["connected", "closed", "connected"]
    assert log.stray_closes == [] and log.close_credit == 0


async def test_a_late_drop_record_still_uses_up_the_disconnects_credit(api):
    # The drop closes without a Close frame (1006) and its record can arrive late. Were it
    # removed with the refusals, the next unexpected close would go unnoticed.
    late = closed("2-0", code=1006, reason="")
    adapter, handle, _ = await _dropped(
        api, [[late, failed("3-0", reason=REFUSED)], [opened("4-0")]], drop=[]
    )
    log = await _executor_log(adapter, handle)
    await adapter.reconnect(handle)
    api.log.append(closed("5-0", code=1008, reason="policy"))
    await log.pull()
    assert [f.detail["code"] for f in log.stray_closes] == [1008]


async def test_a_lasting_refusal_ends_with_the_refusal_as_the_reason(api):
    # The station is still asleep when the connect wait ends.
    adapter, handle, _ = await _dropped(
        api, [[failed("3-0", reason=REFUSED)]], backoff=60, connect_timeout=0.3
    )
    with pytest.raises(AdapterSetupError, match="could not reconnect.*HTTP 401") as info:
        await adapter.reconnect(handle)
    assert KEY not in info.value.message


async def test_another_reconnect_failure_is_not_waited_out(api):
    adapter, handle, station = await _dropped(api, [[failed("3-0", reason="HTTP 404")]])
    with pytest.raises(AdapterSetupError, match="could not reconnect.*HTTP 404"):
        await adapter.reconnect(handle)
    assert station.calls == ["disconnect", "connect"]
