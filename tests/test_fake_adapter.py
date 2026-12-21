"""The fake adapter must record frame logs exactly like a real simulator would."""

import json
import subprocess
from pathlib import Path

import pytest
from fake_adapter import PLANS_URL, CsmsBehavior, FakeAdapter

from ocpp_test_suite.adapters import (
    Adapter,
    AdapterSetupError,
    CapabilityMissing,
    QuotaExceeded,
    StationSpec,
)

HOOK = Path(__file__).parent / "acceptance" / "hooks" / "fake_csms_call.sh"


def spec(ocpp="1.6", **kw):
    return StationSpec(
        csms_url=kw.get("csms_url", "wss://csms.example.test/ocpp"),
        cp_id="TEST01",
        ocpp=ocpp,
        password=kw.get("password"),
        security_profile=0,
        station={},
    )


async def opened(adapter, ocpp="1.6", **kw):
    return await adapter.open_station(spec(ocpp, **kw))


def decode(frame):
    return json.loads(frame.text)


def test_is_an_adapter():
    assert isinstance(FakeAdapter(), Adapter)
    assert FakeAdapter().name == "fake"


async def test_open_records_connected_event():
    adapter = FakeAdapter()
    handle = await opened(adapter)
    (frame,) = await adapter.frames(handle, 0)
    assert (frame.seq, frame.direction, frame.event, frame.text) == (1, "event", "connected", "")
    assert frame.detail == {"url": "wss://csms.example.test/ocpp/TEST01", "subprotocol": "ocpp1.6"}
    assert isinstance(frame.at, float)


@pytest.mark.parametrize(
    ("ocpp", "subprotocol"), [("1.6", "ocpp1.6"), ("2.0.1", "ocpp2.0.1"), ("2.1", "ocpp2.1")]
)
async def test_the_connected_event_names_the_subprotocol_of_the_version(ocpp, subprotocol):
    adapter = FakeAdapter()
    handle = await opened(adapter, ocpp)
    assert (await adapter.frames(handle, 0))[0].detail["subprotocol"] == subprotocol


async def test_send_records_call_and_callresult_with_sequential_seq():
    adapter = FakeAdapter()
    handle = await opened(adapter)
    uid = await adapter.send(handle, "Heartbeat", {})
    frames = await adapter.frames(handle, 0)
    assert [f.seq for f in frames] == [1, 2, 3]
    call, result = decode(frames[1]), decode(frames[2])
    assert call == [2, uid, "Heartbeat", {}]
    assert result[:2] == [3, uid]
    assert "currentTime" in result[2]
    assert [f.direction for f in frames[1:]] == ["to_csms", "from_csms"]
    # after_seq returns only newer frames
    assert [f.seq for f in await adapter.frames(handle, 2)] == [3]


@pytest.mark.parametrize(
    ("ocpp", "action", "payload", "key"),
    [
        ("1.6", "BootNotification", {"chargePointVendor": "V", "chargePointModel": "M"}, "status"),
        ("2.0.1", "BootNotification", {"reason": "PowerUp", "chargingStation": {}}, "status"),
        ("2.1", "BootNotification", {"reason": "PowerUp", "chargingStation": {}}, "status"),
        ("1.6", "Authorize", {"idTag": "VALID-TOKEN-1"}, "idTagInfo"),
        (
            "2.0.1",
            "Authorize",
            {"idToken": {"idToken": "VALID-TOKEN-1", "type": "ISO14443"}},
            "idTokenInfo",
        ),
        ("1.6", "StartTransaction", {"idTag": "VALID-TOKEN-1", "connectorId": 1}, "transactionId"),
    ],
)
async def test_csms_answers_known_actions(ocpp, action, payload, key):
    adapter = FakeAdapter()
    handle = await opened(adapter, ocpp)
    await adapter.send(handle, action, payload)
    result = decode((await adapter.frames(handle, 0))[-1])
    assert result[0] == 3 and key in result[2]


async def test_invalid_token_is_rejected():
    adapter = FakeAdapter()
    handle = await opened(adapter)
    await adapter.send(handle, "Authorize", {"idTag": "NOPE"})
    assert decode((await adapter.frames(handle, 0))[-1])[2]["idTagInfo"]["status"] == "Invalid"


async def test_boot_status_and_pending_count():
    adapter = FakeAdapter(CsmsBehavior(boot_status="Rejected", boot_pending_times=1))
    handle = await opened(adapter)
    for _ in range(2):
        await adapter.send(handle, "BootNotification", {})
    statuses = [
        decode(f)[2]["status"]
        for f in await adapter.frames(handle, 0)
        if f.direction == "from_csms"
    ]
    assert statuses == ["Pending", "Rejected"]


async def test_invalid_heartbeat_payload():
    adapter = FakeAdapter(CsmsBehavior(invalid_heartbeat_payload=True))
    handle = await opened(adapter)
    await adapter.send(handle, "Heartbeat", {})
    assert decode((await adapter.frames(handle, 0))[-1])[2] == {"currentTime": 12345}


@pytest.mark.parametrize(
    ("mode", "expect"),
    [("NotImplemented", "NotImplemented"), ("wrong_code", "InternalError")],
)
async def test_unknown_action_replies(mode, expect):
    adapter = FakeAdapter(CsmsBehavior(unknown_action_reply=mode))
    handle = await opened(adapter)
    await adapter.send_raw(handle, '[2,"u1","NoSuchAction",{}]')
    err = decode((await adapter.frames(handle, 0))[-1])
    assert err[:3] == [4, "u1", expect]


async def test_unknown_action_close_records_closed_event():
    adapter = FakeAdapter(CsmsBehavior(unknown_action_reply="close"))
    handle = await opened(adapter)
    await adapter.send_raw(handle, '[2,"u1","NoSuchAction",{}]')
    last = (await adapter.frames(handle, 0))[-1]
    assert (last.direction, last.event) == ("event", "closed")
    assert set(last.detail) == {"code", "reason"}
    with pytest.raises(AdapterSetupError):
        await adapter.send(handle, "Heartbeat", {})


@pytest.mark.parametrize(
    ("ocpp", "mode", "code"),
    [
        ("1.6", "FormatViolation", "FormationViolation"),
        ("2.0.1", "FormatViolation", "FormatViolation"),
    ],
)
async def test_malformed_frame_replies_with_version_code(ocpp, mode, code):
    adapter = FakeAdapter(CsmsBehavior(malformed_reply=mode))
    handle = await opened(adapter, ocpp)
    await adapter.send_raw(handle, '[2,"u1","Heartbeat"')
    assert decode((await adapter.frames(handle, 0))[-1])[2] == code


async def test_malformed_frame_none_and_close():
    quiet = FakeAdapter(CsmsBehavior(malformed_reply="none"))
    handle = await opened(quiet)
    await quiet.send_raw(handle, "not json")
    assert [f.direction for f in await quiet.frames(handle, 0)] == ["event", "to_csms"]
    closing = FakeAdapter(CsmsBehavior(malformed_reply="close"))
    handle = await opened(closing)
    await closing.send_raw(handle, "not json")
    assert (await closing.frames(handle, 0))[-1].event == "closed"


async def test_unsolicited_call_comes_before_the_boot_answer():
    adapter = FakeAdapter(CsmsBehavior(send_unsolicited_get_configuration=True))
    handle = await opened(adapter)
    uid = await adapter.send(handle, "BootNotification", {})
    msgs = [(f.direction, decode(f)) for f in await adapter.frames(handle, 1)]
    assert msgs[0][1][:3] == [2, uid, "BootNotification"]
    assert msgs[1][0] == "from_csms" and msgs[1][1][2] == "GetConfiguration"
    assert msgs[2][0] == "to_csms" and msgs[2][1][0] == 3
    assert msgs[3][0] == "from_csms" and msgs[3][1][:2] == [3, uid]


async def test_log_lag_hides_frames_until_due():
    adapter = FakeAdapter(CsmsBehavior(log_lag_s=0.3))
    handle = await opened(adapter)
    assert await adapter.frames(handle, 0) == []
    import asyncio

    await asyncio.sleep(0.35)
    assert len(await adapter.frames(handle, 0)) == 1


async def test_reply_delay_stamps_the_reply_late():
    adapter = FakeAdapter(CsmsBehavior(reply_delay_s=0.3))
    handle = await opened(adapter)
    await adapter.send(handle, "Heartbeat", {})
    assert [f.direction for f in await adapter.frames(handle, 0)] == ["event", "to_csms"]
    import asyncio

    await asyncio.sleep(0.35)
    frames = await adapter.frames(handle, 0)
    assert frames[-1].direction == "from_csms"
    assert frames[-1].at - frames[1].at >= 0.3


async def test_quota_exceeded_after_n_frames():
    adapter = FakeAdapter(CsmsBehavior(quota_after_frames=4))
    handle = await opened(adapter)
    await adapter.send(handle, "Heartbeat", {})  # 2 frames
    await adapter.send(handle, "Heartbeat", {})  # 4 frames
    with pytest.raises(QuotaExceeded) as info:
        await adapter.send(handle, "Heartbeat", {})
    assert info.value.plans_url == PLANS_URL


async def test_unreachable_csms():
    adapter = FakeAdapter(CsmsBehavior(reachable=False))
    with pytest.raises(AdapterSetupError, match="csms.example.test"):
        await opened(adapter)


async def test_missing_capability_raises():
    adapter = FakeAdapter(capabilities={"send", "frames"})
    assert adapter.capabilities() == {"send", "frames"}
    handle = await opened(adapter)
    with pytest.raises(CapabilityMissing) as info:
        await adapter.send_raw(handle, "x")
    assert info.value.capability == "send_raw"


async def test_disconnect_and_reconnect_events():
    adapter = FakeAdapter()
    handle = await opened(adapter)
    await adapter.disconnect(handle)
    await adapter.reconnect(handle)
    events = [f.event for f in await adapter.frames(handle, 0)]
    assert events == ["connected", "closed", "connected"]


async def test_close_station_records_close():
    adapter = FakeAdapter()
    handle = await opened(adapter)
    await adapter.close_station(handle)
    assert adapter.closed == [handle]


async def test_leak_secrets_puts_credentials_in_the_log(monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_KEY", "sk-leak-1")
    adapter = FakeAdapter(CsmsBehavior(leak_secrets=True))
    handle = await opened(adapter, password="pw-leak-2")
    detail = (await adapter.frames(handle, 0))[0].detail
    assert "pw-leak-2" in detail["url"]
    assert "sk-leak-1" in detail["authorization"]


async def test_set_reply_override_and_restore(tmp_path):
    adapter = FakeAdapter(queue_dir=tmp_path)
    handle = await opened(adapter)
    await adapter.set_reply(handle, "Reset", {"status": "Rejected"})
    queue(tmp_path, "Reset", "Hard")
    results = [decode(f) for f in await adapter.frames(handle, 0) if f.text]
    assert results[0][2:] == ["Reset", {"type": "Hard"}]
    assert results[1][2] == {"status": "Rejected"}
    await adapter.set_reply(handle, "Reset", None)
    queue(tmp_path, "Reset", "Soft")
    results = [decode(f) for f in await adapter.frames(handle, 3) if f.text]
    assert results[1][2] == {"status": "Accepted"}
    await adapter.set_reply(handle, "Reset", None, call_error="NotSupported")
    queue(tmp_path, "Reset", "Soft")
    results = [decode(f) for f in await adapter.frames(handle, 5) if f.text]
    assert results[1][:3] == [4, results[0][1], "NotSupported"]


def queue(tmp_path, action, param="", **env):
    base = {"OCPP_CP_ID": "TEST01", "FAKE_CSMS_QUEUE": str(tmp_path), "PATH": "/usr/bin:/bin"}
    subprocess.run(["sh", str(HOOK), action, param], env={**base, **env}, check=True)


@pytest.mark.parametrize(
    ("ocpp", "action", "param", "answer_key"),
    [
        ("1.6", "RemoteStartTransaction", "", "status"),
        ("1.6", "RemoteStopTransaction", "", "status"),
        ("1.6", "Reset", "Soft", "status"),
        ("1.6", "GetConfiguration", "", "configurationKey"),
        ("1.6", "ChangeConfiguration", "", "status"),
        ("2.0.1", "RequestStartTransaction", "", "status"),
        ("2.0.1", "RequestStopTransaction", "", "status"),
        ("2.0.1", "Reset", "OnIdle", "status"),
        ("2.0.1", "GetVariables", "", "getVariableResult"),
        ("2.0.1", "SetVariables", "", "setVariableResult"),
        ("2.1", "RequestStartTransaction", "", "status"),
        ("2.1", "GetVariables", "", "getVariableResult"),
    ],
)
async def test_hook_queue_triggers_csms_call_and_station_answer(
    tmp_path, ocpp, action, param, answer_key
):
    adapter = FakeAdapter(queue_dir=tmp_path)
    handle = await opened(adapter, ocpp)
    assert [f.seq for f in await adapter.frames(handle, 0)] == [1]
    queue(tmp_path, action, param, OCPP_ID_TOKEN="VALID-TOKEN-1")
    frames = [f for f in await adapter.frames(handle, 1)]
    call, answer = decode(frames[0]), decode(frames[1])
    assert (frames[0].direction, call[0], call[2]) == ("from_csms", 2, action)
    assert (frames[1].direction, answer[:2]) == ("to_csms", [3, call[1]])
    assert answer_key in answer[2]


async def test_trigger_message_makes_the_station_send_status_notification(tmp_path):
    adapter = FakeAdapter(queue_dir=tmp_path)
    handle = await opened(adapter)
    queue(tmp_path, "TriggerMessage", "StatusNotification")
    decoded = [decode(f) for f in await adapter.frames(handle, 1)]
    assert [m[2] for m in decoded if m[0] == 2] == ["TriggerMessage", "StatusNotification"]
    assert decoded[-1][0] == 3  # the CSMS answered the StatusNotification


async def test_script_callable_runs_after_connect():
    seen = []

    async def script(station):
        seen.append(station.connected)
        station.reply_for = lambda action, payload: {"currentTime": "x"}

    adapter = FakeAdapter(script)
    handle = await opened(adapter)
    await adapter.send(handle, "Heartbeat", {})
    assert seen == [True]
    assert decode((await adapter.frames(handle, 0))[-1])[2] == {"currentTime": "x"}


def test_hook_script_writes_one_json_line(tmp_path):
    queue(tmp_path, "Reset", "Hard", OCPP_ID_TOKEN="T", OCPP_EVSE_ID="2")
    line = json.loads((tmp_path / "TEST01.jsonl").read_text())
    assert line["action"] == "Reset" and line["param"] == "Hard"
    assert line["id_token"] == "T" and line["evse_id"] == "2"


async def test_new_station_with_same_cp_id_does_not_replay_old_hook_commands(tmp_path):
    adapter = FakeAdapter(queue_dir=tmp_path)
    first = await opened(adapter)
    queue(tmp_path, "Reset", "Hard")
    assert len([f for f in await adapter.frames(first, 0) if f.text]) == 2  # call + answer
    await adapter.close_station(first)
    second = await opened(adapter)
    assert [f.seq for f in await adapter.frames(second, 0)] == [1]  # connected only, no replay
    queue(tmp_path, "Reset", "Soft")
    calls = [decode(f) for f in await adapter.frames(second, 1) if f.direction == "from_csms"]
    assert [c[3] for c in calls] == [{"type": "Soft"}]


async def test_commands_queued_before_the_first_read_are_still_delivered(tmp_path):
    adapter = FakeAdapter(queue_dir=tmp_path)
    handle = await opened(adapter)
    queue(tmp_path, "Reset", "Soft")
    queue(tmp_path, "Reset", "Hard")
    calls = [decode(f)[3] for f in await adapter.frames(handle, 1) if f.direction == "from_csms"]
    assert calls == [{"type": "Soft"}, {"type": "Hard"}]


async def test_no_reply_to_keeps_the_csms_silent_for_that_action():
    adapter = FakeAdapter(CsmsBehavior(no_reply_to="Heartbeat"))
    handle = await opened(adapter)
    await adapter.send(handle, "Heartbeat", {})
    await adapter.send(handle, "StatusNotification", {})
    directions = [
        (f.direction, decode(f)[2] if f.text else None) for f in await adapter.frames(handle, 1)
    ]
    assert directions == [
        ("to_csms", "Heartbeat"),
        ("to_csms", "StatusNotification"),
        ("from_csms", {}),
    ]


async def test_reply_stamp_late_is_visible_at_once_but_stamped_later():
    behavior = CsmsBehavior(reply_stamp_late_s=10.0, late_reply_to="Heartbeat")
    adapter = FakeAdapter(behavior)
    handle = await opened(adapter)
    await adapter.send(handle, "Heartbeat", {})
    await adapter.send(handle, "StatusNotification", {})
    frames = await adapter.frames(handle, 0)
    assert [f.direction for f in frames[1:]] == ["to_csms", "from_csms", "to_csms", "from_csms"]
    assert frames[2].at - frames[1].at >= 10.0  # the Heartbeat answer is stamped late
    assert frames[4].at - frames[3].at < 1.0  # other answers are not


async def test_malformed_wrong_code_and_credentials_in_call_errors(monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_KEY", "sk-leak-1")
    adapter = FakeAdapter(CsmsBehavior(malformed_reply="wrong_code", leak_secrets=True))
    handle = await opened(adapter, password="pw-leak-2")
    await adapter.send_raw(handle, "not json")
    err = decode((await adapter.frames(handle, 0))[-1])
    assert err[2] == "InternalError"
    assert "pw-leak-2" in err[3] and "sk-leak-1" in err[3]


async def test_quota_after_stations_trips_on_open_not_before():
    adapter = FakeAdapter(CsmsBehavior(quota_after_stations=2))
    for _ in range(2):
        await opened(adapter)
    with pytest.raises(QuotaExceeded):
        await opened(adapter)
    assert len(adapter.opened) == 2 and adapter.open_attempts == 3


async def test_quota_after_zero_frames_refuses_the_first_open():
    adapter = FakeAdapter(CsmsBehavior(quota_after_frames=0))
    with pytest.raises(QuotaExceeded):
        await opened(adapter)
    assert adapter.opened == []


async def test_specs_open_tracking_and_call_counts():
    adapter = FakeAdapter()
    first = await opened(adapter, password="pw")
    assert adapter.specs[0].password == "pw" and adapter.open_now == {first}
    await adapter.send(first, "Heartbeat", {})
    await adapter.send(first, "Heartbeat", {})
    assert adapter.calls("Heartbeat") == 2 and adapter.calls("Authorize") == 0
    second = await opened(adapter)
    assert adapter.max_open == 2
    await adapter.close_station(first)
    await adapter.close_station(second)
    assert adapter.open_now == set() and adapter.closed == [first, second]
