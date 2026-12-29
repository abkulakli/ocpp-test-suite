"""Scenario executor over the fake adapter: log-based checks, boot handling and hooks."""

from __future__ import annotations

import json
import re
import shlex
import time
from pathlib import Path

import pytest
from fake_adapter import CsmsBehavior, FakeAdapter

from ocpp_test_suite.adapters import (
    ALL_CAPABILITIES,
    AdapterSetupError,
    QuotaExceeded,
    SetupError,
    StationSpec,
)
from ocpp_test_suite.executor import BootNotAccepted, ScenarioResult, Timing, run_scenario
from ocpp_test_suite.model import (
    Await,
    Capture,
    Disconnect,
    Expect,
    Reconnect,
    Scenario,
    Send,
    SendRaw,
    SetReply,
    Sleep,
    Trigger,
)
from ocpp_test_suite.profile import Profile

FAST = Timing(poll_interval=0.01, grace=0.3, boot_interval_bounds=(0.0, 0.05))
HOOK = Path(__file__).parent / "acceptance" / "hooks" / "fake_csms_call.sh"
SECONDS = re.compile(r"\d+(\.\d+)?\s*s\b")

BOOT = {"chargePointVendor": "V", "chargePointModel": "M"}


def scenario(*steps, requires=(), needs=ALL_CAPABILITIES, ocpp="1.6") -> Scenario:
    return Scenario(
        id="v16.core.test",
        title="A test",
        ocpp=ocpp,
        spec_refs=("1.6:4.1",),
        summary="s",
        tags=(),
        requires=tuple(requires),
        needs=frozenset(needs),
        steps=tuple(steps),
        source=Path("test.yaml"),
    )


def spec(cp_id="CP1") -> StationSpec:
    return StationSpec("wss://csms.example.test/ocpp", cp_id, "1.6", None, 0, {})


def boot(**kwargs) -> Send:
    return Send("BootNotification", BOOT, setup=True, **kwargs)


async def run(
    *steps,
    behavior=None,
    profile=None,
    lenient=False,
    adapter=None,
    requires=(),
    needs=ALL_CAPABILITIES,
    timing=FAST,
) -> tuple[ScenarioResult, FakeAdapter]:
    adapter = adapter or FakeAdapter(behavior or CsmsBehavior())
    result = await run_scenario(
        scenario(*steps, requires=requires, needs=needs),
        adapter,
        spec(),
        profile or Profile(),
        lenient,
        timing=timing,
    )
    return result, adapter


async def test_send_match_pass_and_mismatch_fail():
    ok, adapter = await run(Send("Heartbeat", expect=Expect(match={}, within=1)))
    assert ok.status == "pass" and ok.reason == "", ok
    assert [f.direction for f in ok.frames if f.direction != "event"] == ["to_csms", "from_csms"]
    assert ok.spec_refs == ("1.6:4.1",) and ok.scenario_id == "v16.core.test"
    assert ok.title == "A test" and ok.duration_s >= 0
    assert adapter.closed == ["fake-station-1"]

    good, _ = await run(Send("BootNotification", BOOT, Expect(match={"status": "Accepted"})))
    assert good.status == "pass"
    bad, _ = await run(
        Send("BootNotification", BOOT, Expect(match={"status": "Rejected"})),
    )
    assert bad.status == "fail"
    assert "status" in bad.reason and "Accepted" in bad.reason


async def test_send_timeout_names_action():
    result, _ = await run(
        Send("Heartbeat", expect=Expect(within=0.3)), behavior=CsmsBehavior(no_reply_to="Heartbeat")
    )
    assert result.status == "fail"
    assert "Heartbeat" in result.reason and SECONDS.search(result.reason), result.reason


async def test_default_timeout_comes_from_the_profile():
    result, _ = await run(
        Send("Heartbeat"),
        behavior=CsmsBehavior(no_reply_to="Heartbeat"),
        profile=Profile(default_timeout=0.25),
    )
    assert result.status == "fail" and "0.25s" in result.reason, result.reason


async def test_late_response_reported_as_late():
    behavior = CsmsBehavior(reply_stamp_late_s=60.0, late_reply_to="Heartbeat")
    started = time.monotonic()
    result, _ = await run(Send("Heartbeat", expect=Expect(within=1)), behavior=behavior)
    assert result.status == "fail" and "late by" in result.reason, result.reason
    assert re.search(r"late by 5\d{4} ms", result.reason), result.reason
    assert time.monotonic() - started < 1, "a visible late reply must fail without waiting"


async def test_log_lag_tolerated():
    result, _ = await run(
        Send("Heartbeat", expect=Expect(within=1)), behavior=CsmsBehavior(log_lag_s=0.15)
    )
    assert result.status == "pass", result.reason


async def test_unsolicited_calls_ignored_for_matching():
    result, _ = await run(
        Send("BootNotification", BOOT, Expect(match={"status": "Accepted"})),
        Send("Heartbeat"),
        behavior=CsmsBehavior(send_unsolicited_get_configuration=True),
    )
    assert result.status == "pass", result.reason
    assert any("GetConfiguration" in f.text for f in result.frames if f.direction == "from_csms")


async def test_call_error_expectation():
    behavior = CsmsBehavior()
    right, _ = await run(
        Send("NoSuchAction", expect=Expect(call_error=("NotImplemented", "NotSupported"))),
        behavior=behavior,
    )
    assert right.status == "pass", right.reason
    wrong_code, _ = await run(
        Send("NoSuchAction", expect=Expect(call_error=("ProtocolError",))), behavior=behavior
    )
    assert wrong_code.status == "fail" and "NotImplemented" in wrong_code.reason
    unexpected, _ = await run(Send("NoSuchAction"), behavior=behavior)
    assert unexpected.status == "fail" and "NotImplemented" in unexpected.reason
    result_instead, _ = await run(Send("Heartbeat", expect=Expect(call_error=("InternalError",))))
    assert result_instead.status == "fail" and "CallResult" in result_instead.reason


async def test_close_instead_of_answer_fails_or_warns():
    behavior = CsmsBehavior(unknown_action_reply="close")
    failing, _ = await run(Send("NoSuchAction"), behavior=behavior)
    assert failing.status == "fail" and "1002" in failing.reason, failing.reason
    warning, _ = await run(
        Send("NoSuchAction", expect=Expect(close_is_warn=True)), behavior=behavior
    )
    assert warning.status == "warn" and "1002" in warning.reason


async def test_schema_error_strict_and_lenient():
    behavior = CsmsBehavior(invalid_heartbeat_payload=True)
    strict, _ = await run(Send("Heartbeat"), behavior=behavior)
    assert strict.status == "fail"
    assert "currentTime" in strict.reason and "Heartbeat" in strict.reason, strict.reason
    assert any(f.text == '{"currentTime":12345}' or "12345" in f.text for f in strict.frames)
    lenient, _ = await run(Send("Heartbeat"), behavior=behavior, lenient=True)
    assert lenient.status == "warn" and "currentTime" in lenient.reason


async def test_invalid_request_payload_is_a_schema_failure():
    result, _ = await run(Send("BootNotification", {"chargePointVendor": "V"}))
    assert result.status == "fail" and "chargePointModel" in result.reason, result.reason


async def test_schema_check_skips_actions_without_a_schema():
    result, _ = await run(
        Send("NoSuchAction", expect=Expect(call_error=("NotImplemented",))),
    )
    assert result.status == "pass", result.reason


async def test_malformed_frame_from_csms_fails():
    async def script(station):
        station.emit("from_csms", "not json at all")

    result, _ = await run(Sleep(0.05), adapter=FakeAdapter(script))
    assert result.status == "fail" and "malformed" in result.reason.lower(), result.reason


async def test_set_reply_then_await_and_capture(tmp_path):
    adapter = FakeAdapter(queue_dir=tmp_path)
    profile = Profile(
        id_tokens={"valid": "VALID-TOKEN-1"},
        hooks={
            "remote_start": f"FAKE_CSMS_QUEUE={shlex.quote(str(tmp_path))} sh {HOOK} "
            "RemoteStartTransaction"
        },
        default_timeout=1,
    )
    result, _ = await run(
        SetReply("RemoteStartTransaction", reply={"status": "Accepted"}),
        Trigger("remote_start"),
        Await("RemoteStartTransaction", 1, match={"connectorId": 1}),
        Capture({"tag": "$.idTag"}),
        Send(
            "Authorize",
            {"idTag": "{{tag}}"},
            Expect(match={"idTagInfo": {"status": "Accepted"}}),
        ),
        adapter=adapter,
        profile=profile,
        requires=("hooks.remote_start",),
    )
    assert result.status == "pass", result.reason
    assert adapter.stations["fake-station-1"].overrides == {
        "RemoteStartTransaction": ({"status": "Accepted"}, None)
    }


async def test_await_after_a_trigger_ignores_calls_that_arrived_before_it(tmp_path):
    # The CSMS calls GetConfiguration on its own while it answers the boot. That call must not
    # satisfy the await of a scenario whose hook never makes the CSMS call again.
    behavior = CsmsBehavior(send_unsolicited_get_configuration=True)
    idle = Profile(hooks={"h": "true"}, default_timeout=1)
    ignored, _ = await run(
        boot(),
        Trigger("h"),
        Await("GetConfiguration", 0.3),
        behavior=behavior,
        profile=idle,
    )
    assert ignored.status == "fail", ignored
    assert "did not call GetConfiguration" in ignored.reason, ignored.reason

    # Without a trigger the earlier call still counts, as before.
    plain, _ = await run(boot(), Await("GetConfiguration", 0.3), behavior=behavior)
    assert plain.status == "pass", plain.reason

    # With a hook that makes the CSMS call, the new call is the one that is taken.
    hook = f"FAKE_CSMS_QUEUE={shlex.quote(str(tmp_path))} sh {HOOK} GetConfiguration"
    real, _ = await run(
        boot(),
        Trigger("h"),
        Await("GetConfiguration", 1),
        adapter=FakeAdapter(behavior, queue_dir=tmp_path),
        profile=Profile(hooks={"h": hook}, default_timeout=1),
    )
    assert real.status == "pass", real.reason


async def test_set_reply_call_error_and_default_restore():
    adapter = FakeAdapter()
    result, _ = await run(
        SetReply("Reset", call_error="NotSupported"), SetReply("Reset"), adapter=adapter
    )
    assert result.status == "pass"
    assert adapter.stations["fake-station-1"].overrides == {}


async def test_await_timeout_and_mismatch_and_capture_errors(tmp_path):
    hook = f"FAKE_CSMS_QUEUE={shlex.quote(str(tmp_path))} sh {HOOK} Reset Hard"
    profile = Profile(hooks={"reset_hard": hook}, default_timeout=1)

    timeout, _ = await run(Await("Reset", 0.2))
    assert timeout.status == "fail" and "Reset" in timeout.reason and SECONDS.search(timeout.reason)

    mismatch, _ = await run(
        Trigger("reset_hard"),
        Await("Reset", 1, match={"type": "Soft"}),
        adapter=FakeAdapter(queue_dir=tmp_path),
        profile=profile,
    )
    assert mismatch.status == "fail" and "type" in mismatch.reason, mismatch.reason

    no_last, _ = await run(Capture({"x": "$.y"}))
    assert no_last.status == "fail" and "capture" in no_last.reason.lower()

    missing, _ = await run(Send("Heartbeat"), Capture({"x": "$.nothing"}))
    assert missing.status == "fail" and "nothing" in missing.reason

    bad_path, _ = await run(Send("Heartbeat"), Capture({"x": "nothing"}))
    assert bad_path.status == "fail" and "JSONPath" in bad_path.reason


async def test_capture_feeds_later_templates():
    result, _ = await run(
        Send("BootNotification", BOOT),
        Capture({"boot_status": "$.status"}),
        Send(
            "DataTransfer",
            {
                "vendorId": "x",
                "data": "{{boot_status}}-{{station.vendor}}-{{profile.connector_id}}",
            },
            Expect(match={"status": "UnknownVendorId"}),
        ),
    )
    assert result.status == "pass", result.reason
    sent = [f.text for f in result.frames if f.direction == "to_csms"][-1]
    assert "Accepted-OpenOCPPTest-1" in sent


async def test_capture_of_a_placeholder_is_rendered_once_and_reused():
    result, _ = await run(
        Capture({"tx": "{{uuid}}"}),
        Send("DataTransfer", {"vendorId": "x", "data": "{{tx}}"}),
        Send("DataTransfer", {"vendorId": "x", "data": "{{tx}}"}),
    )
    assert result.status == "pass", result.reason
    sent = [f.text for f in result.frames if f.direction == "to_csms"]
    ids = {re.search(r'"data":"([0-9a-f-]{36})"', text).group(1) for text in sent}
    assert len(ids) == 1, sent


async def test_unresolved_template_fails_the_scenario():
    result, _ = await run(Send("Heartbeat", {"x": "{{nope}}"}))
    assert result.status == "fail" and "nope" in result.reason


async def test_requires_and_capability_skips_without_opening_station():
    adapter = FakeAdapter()
    skipped, _ = await run(
        Send("Heartbeat"), adapter=adapter, requires=("id_token.valid", "hooks.remote_start")
    )
    assert skipped.status == "skipped"
    assert skipped.reason == "needs id_token.valid, hooks.remote_start in ocpp-test.yaml"
    assert adapter.opened == [] and adapter.open_attempts == 0

    limited = FakeAdapter(capabilities={"send", "frames"})
    cap, _ = await run(
        SendRaw("x"),
        Disconnect(),
        adapter=limited,
        needs={"send", "frames", "send_raw", "disconnect"},
    )
    assert cap.status == "skipped"
    assert cap.reason == "not supported by fake: disconnect, send_raw"
    assert limited.open_attempts == 0


async def test_trigger_without_a_hook_is_skipped_before_any_station():
    result, adapter = await run(Trigger("remote_start"))
    assert result.status == "skipped" and "needs hooks.remote_start" in result.reason
    assert adapter.open_attempts == 0


async def test_capability_raised_mid_run_is_a_skip():
    limited = FakeAdapter(capabilities={"send", "frames"})
    result, _ = await run(SendRaw("x"), adapter=limited, needs={"send", "frames"})
    assert result.status == "skipped" and "send_raw" in result.reason
    assert limited.closed == ["fake-station-1"]


async def test_boot_pending_then_accepted():
    result, adapter = await run(
        boot(), Send("Heartbeat"), behavior=CsmsBehavior(boot_pending_times=1)
    )
    assert result.status == "pass", result.reason
    assert adapter.calls("BootNotification") == 2


async def test_boot_pending_resend_waits_the_clamped_interval():
    timing = Timing(poll_interval=0.01, grace=0.3, boot_interval_bounds=(0.2, 0.2))
    started = time.monotonic()
    result, adapter = await run(boot(), behavior=CsmsBehavior(boot_pending_times=1), timing=timing)
    assert result.status == "pass" and time.monotonic() - started >= 0.2
    assert adapter.calls("BootNotification") == 2


async def test_boot_pending_forever_raises_after_three_resends():
    adapter = FakeAdapter(CsmsBehavior(boot_status="Pending"))
    with pytest.raises(BootNotAccepted) as info:
        await run_scenario(scenario(boot()), adapter, spec("CPX"), Profile(), False, timing=FAST)
    assert adapter.calls("BootNotification") == 4
    message = info.value.message
    assert "CPX" in message and "Pending" in message and "expected_boot_status" in message
    assert isinstance(info.value, SetupError)
    assert adapter.closed == ["fake-station-1"]


async def test_boot_rejected_raises():
    adapter = FakeAdapter(CsmsBehavior(boot_status="Rejected"))
    with pytest.raises(BootNotAccepted) as info:
        await run_scenario(scenario(boot()), adapter, spec("CPX"), Profile(), False, timing=FAST)
    assert adapter.calls("BootNotification") == 1
    for needle in ("CPX", "Rejected", "Accepted", "expected_boot_status"):
        assert needle in info.value.message
    assert adapter.closed == ["fake-station-1"]


async def test_expected_boot_status_rejected_passes():
    result, _ = await run(
        boot(),
        Send("Heartbeat"),
        behavior=CsmsBehavior(boot_status="Rejected"),
        profile=Profile(expected_boot_status="Rejected"),
    )
    assert result.status == "pass", result.reason


async def test_non_setup_boot_is_checked_like_any_send():
    result, adapter = await run(
        Send("BootNotification", BOOT, Expect(match={"status": "Accepted"})),
        behavior=CsmsBehavior(boot_status="Rejected"),
    )
    assert result.status == "fail" and adapter.calls("BootNotification") == 1


async def test_failing_setup_step_aborts_the_run():
    adapter = FakeAdapter(CsmsBehavior(no_reply_to="BootNotification"))
    with pytest.raises(SetupError) as info:
        await run_scenario(
            scenario(Send("BootNotification", BOOT, Expect(within=0.2), setup=True)),
            adapter,
            spec("CPX"),
            Profile(),
            False,
            timing=FAST,
        )
    assert "CPX" in info.value.message and "BootNotification" in info.value.message
    assert adapter.closed == ["fake-station-1"]


async def test_hook_env_failure_timeout(tmp_path):
    out = tmp_path / "env.txt"
    env_hook = f"printenv | grep '^OCPP_' | sort > {shlex.quote(str(out))}"
    profile = Profile(id_tokens={"valid": "TOK"}, connector_id=2, evse_id=3, hooks={"h": env_hook})
    ok, _ = await run(
        Send("BootNotification", BOOT, Expect(match={"status": "Accepted"})),
        Capture({"transaction_id": "$.status"}),
        Trigger("h"),
        profile=profile,
    )
    assert ok.status == "pass", ok.reason
    env = dict(line.split("=", 1) for line in out.read_text().splitlines())
    assert env == {
        "OCPP_CP_ID": "CP1",
        "OCPP_EVSE_ID": "3",
        "OCPP_CONNECTOR_ID": "2",
        "OCPP_ID_TOKEN": "TOK",
        "OCPP_TRANSACTION_ID": "Accepted",
        "OCPP_RESERVATION_ID": "",
        "OCPP_CHARGING_PROFILE_ID": "",
        "OCPP_DISPLAY_MESSAGE_ID": "",
        "OCPP_MONITOR_ID": "",
        "OCPP_TARIFF_ID": "",
    }

    failing = Profile(hooks={"h": "echo 'admin api down' >&2; exit 3"}, default_timeout=1)
    bad, _ = await run(Trigger("h"), Await("Reset", 1), profile=failing)
    assert bad.status == "fail"
    assert bad.reason == 'trigger hook "h" exited 3: admin api down', bad.reason

    spew = "python3 -c \"import sys; sys.stderr.write('x'*2000+'END')\"; exit 4"
    long_err = Profile(hooks={"h": spew})
    tail, _ = await run(Trigger("h"), profile=long_err)
    assert tail.status == "fail" and tail.reason.endswith("END")
    assert len(tail.reason) < 600

    hanging = Profile(hooks={"h": "sleep 30"}, hooks_timeout=0.3, default_timeout=5)
    started = time.monotonic()
    slow, _ = await run(Trigger("h"), Await("Reset", 5), profile=hanging)
    assert time.monotonic() - started < 3, "the hanging hook held the scenario"
    assert slow.status == "fail" and 'trigger hook "h"' in slow.reason
    assert "timed out" in slow.reason


async def test_hook_failure_is_found_at_scenario_end():
    profile = Profile(hooks={"h": "echo oops >&2; exit 1"})
    result, _ = await run(Trigger("h"), profile=profile)
    assert result.status == "fail" and 'trigger hook "h" exited 1: oops' in result.reason


async def test_hook_with_no_stderr_still_names_the_exit_code():
    result, _ = await run(Trigger("h"), profile=Profile(hooks={"h": "exit 5"}))
    assert result.status == "fail" and "exited 5" in result.reason


async def test_unexpected_close_fails():
    async def script(station):
        station.close(1006, "gone")

    result, adapter = await run(Sleep(0.05), adapter=FakeAdapter(script))
    assert result.status == "fail" and "1006" in result.reason and "gone" in result.reason
    assert adapter.closed == ["fake-station-1"]


async def test_planned_disconnect_and_reconnect_are_not_failures():
    result, _ = await run(Send("Heartbeat"), Disconnect(), Reconnect(), Send("Heartbeat"))
    assert result.status == "pass", result.reason
    assert [f.event for f in result.frames if f.direction == "event"] == [
        "connected",
        "closed",
        "connected",
    ]


async def test_send_raw_outcomes():
    expect = Expect(call_error=("FormationViolation",), close_is_warn=True)
    ok, _ = await run(SendRaw('["truncated', expect))
    assert ok.status == "pass", ok.reason

    wrong, _ = await run(SendRaw("{", expect), behavior=CsmsBehavior(malformed_reply="wrong_code"))
    assert wrong.status == "fail" and "InternalError" in wrong.reason

    closed, _ = await run(SendRaw("{", expect), behavior=CsmsBehavior(malformed_reply="close"))
    assert closed.status == "warn" and "1002" in closed.reason

    hard_close, _ = await run(
        SendRaw("{", Expect(call_error=("FormationViolation",))),
        behavior=CsmsBehavior(malformed_reply="close"),
    )
    assert hard_close.status == "fail"

    silent, _ = await run(
        SendRaw("{", Expect(within=0.2)), behavior=CsmsBehavior(malformed_reply="none")
    )
    assert silent.status == "fail" and SECONDS.search(silent.reason), silent.reason
    quiet_ok, _ = await run(
        SendRaw("{", Expect(within=0.2, no_answer_is_warn=True)),
        behavior=CsmsBehavior(malformed_reply="none"),
    )
    assert quiet_ok.status == "warn", quiet_ok
    assert "did not answer the raw frame" in quiet_ok.reason, quiet_ok.reason

    any_error, _ = await run(SendRaw("{", Expect(within=1)))
    assert any_error.status == "pass"


async def test_a_warned_close_ends_the_scenario_instead_of_failing_the_next_step():
    # The connection is gone, so a Heartbeat after the raw frame cannot be sent: the scenario
    # stops with the warning it already has, and the run is not aborted.
    result, adapter = await run(
        SendRaw("{", Expect(within=0.2, close_is_warn=True)),
        Send("Heartbeat"),
        behavior=CsmsBehavior(malformed_reply="close"),
    )
    assert result.status == "warn", result.reason
    assert "closed the connection" in result.reason
    assert adapter.calls("Heartbeat") == 0
    assert adapter.closed == ["fake-station-1"]


async def test_send_raw_silence_is_the_right_answer_when_the_scenario_says_so():
    silent_ok, _ = await run(
        SendRaw("{", Expect(within=0.2, no_answer_is_ok=True)),
        behavior=CsmsBehavior(malformed_reply="none"),
    )
    assert silent_ok.status == "pass", silent_ok.reason

    closed, _ = await run(
        SendRaw("{", Expect(within=0.2, no_answer_is_ok=True)),
        behavior=CsmsBehavior(malformed_reply="close"),
    )
    assert closed.status == "fail" and "closed the connection" in closed.reason

    answered, _ = await run(SendRaw("{", Expect(within=1, no_answer_is_ok=True)))
    assert answered.status == "pass"

    both, _ = await run(
        SendRaw("{", Expect(within=0.2, no_answer_is_ok=True, no_answer_is_warn=True)),
        behavior=CsmsBehavior(malformed_reply="none"),
    )
    assert both.status == "pass", "silence that is ok is not also a warning"


async def test_sleep_step_waits():
    started = time.monotonic()
    result, _ = await run(Sleep(0.2))
    assert result.status == "pass" and time.monotonic() - started >= 0.2


async def test_station_closed_even_on_error():
    failing, adapter = await run(
        Send("Heartbeat"), behavior=CsmsBehavior(invalid_heartbeat_payload=True)
    )
    assert failing.status == "fail" and adapter.closed == ["fake-station-1"]
    assert adapter.open_now == set()

    async def explode(station):
        raise RuntimeError("script failed")

    adapter = FakeAdapter(explode)
    with pytest.raises(RuntimeError):
        await run_scenario(scenario(Sleep(0)), adapter, spec(), Profile(), False, timing=FAST)


async def test_setup_errors_propagate_and_station_is_closed():
    quota = FakeAdapter(CsmsBehavior(quota_after_stations=0))
    with pytest.raises(QuotaExceeded):
        await run_scenario(scenario(Sleep(0)), quota, spec(), Profile(), False, timing=FAST)
    unreachable = FakeAdapter(CsmsBehavior(reachable=False))
    with pytest.raises(AdapterSetupError):
        await run_scenario(scenario(Sleep(0)), unreachable, spec(), Profile(), False, timing=FAST)

    mid = FakeAdapter(CsmsBehavior(quota_after_frames=1))
    with pytest.raises(QuotaExceeded):
        await run_scenario(
            scenario(Send("Heartbeat"), Send("Heartbeat")),
            mid,
            spec(),
            Profile(),
            False,
            timing=FAST,
        )
    assert mid.closed == ["fake-station-1"]


async def test_close_station_failure_does_not_mask_the_result():
    class Flaky(FakeAdapter):
        async def close_station(self, handle):
            raise OSError("gone")

    result, _ = await run(Sleep(0), adapter=Flaky())
    assert result.status == "pass"


async def test_running_hook_is_killed_when_the_scenario_fails_first():
    profile = Profile(hooks={"h": "sleep 30"}, hooks_timeout=30, default_timeout=0.2)
    started = time.monotonic()
    result, _ = await run(
        Trigger("h"),
        Send("Heartbeat"),
        behavior=CsmsBehavior(no_reply_to="Heartbeat"),
        profile=profile,
    )
    assert result.status == "fail" and "Heartbeat" in result.reason
    assert time.monotonic() - started < 3, "the scenario waited for its running hook"


def _csms_call(uid, action, payload):
    from fake_adapter import encode_call

    return encode_call(uid, action, payload)


async def test_await_skips_calls_that_do_not_match_and_takes_one_that_does():
    async def script(station):
        for uid, key in (("c1", "A"), ("c2", "B")):
            station.emit(
                "from_csms", _csms_call(uid, "ChangeConfiguration", {"key": key, "value": "1"})
            )

    result, _ = await run(
        Await("ChangeConfiguration", 1, match={"key": "B"}),
        Capture({"k": "$.key"}),
        Await("ChangeConfiguration", 1, match={"key": "A"}),
        adapter=FakeAdapter(script),
    )
    assert result.status == "pass", result.reason


async def test_await_timeout_reports_how_many_calls_arrived_and_why_none_matched():
    async def script(station):
        for uid in ("c1", "c2"):
            station.emit(
                "from_csms", _csms_call(uid, "ChangeConfiguration", {"key": "A", "value": "1"})
            )

    result, _ = await run(
        Await("ChangeConfiguration", 0.2, match={"key": "C"}), adapter=FakeAdapter(script)
    )
    assert result.status == "fail"
    assert "2 call(s) of ChangeConfiguration arrived, none matched" in result.reason
    assert "key: expected 'C', got 'A'" in result.reason, result.reason
    none, _ = await run(Await("ChangeConfiguration", 0.2, match={"key": "C"}))
    assert "did not call ChangeConfiguration" in none.reason


async def test_hook_that_exits_but_leaves_a_background_child_is_not_a_timeout():
    profile = Profile(hooks={"h": "sleep 2 & echo done >&2; exit 0"}, hooks_timeout=5)
    started = time.monotonic()
    result, _ = await run(Trigger("h"), profile=profile)
    assert result.status == "pass", result.reason
    assert time.monotonic() - started < 3


async def test_hook_that_cannot_be_spawned_fails_with_a_reason(monkeypatch):
    import ocpp_test_suite._hooks as hooks

    async def boom(*args, **kwargs):
        raise OSError("no sh here")

    monkeypatch.setattr(hooks.asyncio, "create_subprocess_exec", boom)
    result, _ = await run(Trigger("h"), profile=Profile(hooks={"h": "true"}))
    assert result.status == "fail"
    assert 'trigger hook "h"' in result.reason and "no sh here" in result.reason, result.reason


async def test_unexpected_hook_task_error_fails_with_a_reason(monkeypatch):
    import ocpp_test_suite.executor as executor

    async def broken(*args, **kwargs):
        raise RuntimeError("internal")

    monkeypatch.setattr(executor, "run_hook", broken)
    at_end, _ = await run(Trigger("h"), profile=Profile(hooks={"h": "true"}))
    assert at_end.status == "fail"
    assert 'trigger hook "h"' in at_end.reason and "internal" in at_end.reason
    during, _ = await run(Trigger("h"), Await("Reset", 1), profile=Profile(hooks={"h": "true"}))
    assert during.status == "fail" and "internal" in during.reason


async def test_capture_after_a_call_error_does_not_read_the_previous_reply():
    result, _ = await run(
        Send("Heartbeat"),
        Send("NoSuchAction", expect=Expect(call_error=("NotImplemented",))),
        Capture({"x": "$.currentTime"}),
    )
    assert result.status == "fail" and "nothing to read" in result.reason, result.reason


async def test_schema_failure_in_a_station_reply_is_labelled_as_the_simulator():
    async def script(station):
        station.emit(
            "from_csms", _csms_call("c1", "ChangeConfiguration", {"key": "A", "value": "1"})
        )
        station.emit("to_csms", '[3,"c1",{"status":"Nope"}]')

    result, _ = await run(Sleep(0.05), adapter=FakeAdapter(script))
    assert result.status == "fail"
    assert "station reply (simulator)" in result.reason, result.reason
    assert "status" in result.reason


async def test_boot_without_a_response_message_is_named_as_such():
    async def script(station):
        station.reply_for = lambda action, payload: None

    adapter = FakeAdapter(script)
    step = Send("BootNotification", BOOT, Expect(call_error=("NotImplemented",)), setup=True)
    with pytest.raises(BootNotAccepted) as info:
        await run_scenario(scenario(step), adapter, spec("CPX"), Profile(), False, timing=FAST)
    assert "no BootNotificationResponse" in info.value.message
    assert "status None" not in info.value.message and "CPX" in info.value.message


# --- boot resend wait and failure texts ---------------------------------------------------


async def test_boot_pending_wait_is_the_answered_interval_up_to_the_upper_bound():
    timing = Timing(poll_interval=0.01, grace=0.3, boot_interval_bounds=(0.0, 0.3))
    started = time.monotonic()
    result, _ = await run(boot(), behavior=CsmsBehavior(boot_pending_times=1), timing=timing)
    assert result.status == "pass", result.reason
    assert time.monotonic() - started >= 0.3


async def test_boot_pending_with_an_interval_that_is_no_number_waits_the_lower_bound():
    timing = Timing(poll_interval=0.01, grace=0.3, boot_interval_bounds=(0.0, 5.0))
    started = time.monotonic()
    result, adapter = await run(
        boot(),
        behavior=CsmsBehavior(boot_pending_times=1, boot_pending_interval="soon"),
        lenient=True,
        timing=timing,
    )
    assert result.status in ("pass", "warn"), result.reason
    assert adapter.calls("BootNotification") == 2
    assert time.monotonic() - started < 2.0


async def test_boot_failure_text_counts_resends_only_when_there_were_some():
    pending = FakeAdapter(CsmsBehavior(boot_status="Pending"))
    with pytest.raises(BootNotAccepted) as after_resends:
        await run_scenario(scenario(boot()), pending, spec(), Profile(), False, timing=FAST)
    assert "after 3 resend(s)" in after_resends.value.message
    rejected = FakeAdapter(CsmsBehavior(boot_status="Rejected"))
    with pytest.raises(BootNotAccepted) as at_once:
        await run_scenario(scenario(boot()), rejected, spec(), Profile(), False, timing=FAST)
    assert "resend" not in at_once.value.message


async def test_an_unexpected_call_error_names_its_description_only_when_it_has_one():
    with_text, _ = await run(Send("NoSuchAction"))
    assert "CallError NotImplemented: Action is not known" in with_text.reason
    without_text, _ = await run(
        Send("NoSuchAction"), behavior=CsmsBehavior(unknown_action_reply="empty_description")
    )
    assert "CallError NotImplemented" in without_text.reason
    assert "NotImplemented:" not in without_text.reason


async def test_hook_gets_the_captured_reservation_id(tmp_path):
    out = tmp_path / "id.txt"
    hook = f'printf %s "$OCPP_RESERVATION_ID" > {shlex.quote(str(out))}'
    result, _ = await run(
        Send("BootNotification", BOOT, Expect(match={"status": "Accepted"})),
        Capture({"reservation_id": "$.status"}),
        Trigger("h"),
        profile=Profile(hooks={"h": hook}),
    )
    assert result.status == "pass", result.reason
    assert out.read_text() == "Accepted"


async def test_the_fake_hook_script_queues_the_reservation_id(tmp_path):
    queue = shlex.quote(str(tmp_path))
    hook = f"FAKE_CSMS_QUEUE={queue} sh {HOOK} CancelReservation"
    result, _ = await run(
        Capture({"reservation_id": "{{connector_id}}"}),
        Trigger("h"),
        profile=Profile(connector_id=7, hooks={"h": hook}),
    )
    assert result.status == "pass", result.reason
    assert json.loads((tmp_path / "CP1.jsonl").read_text())["reservation_id"] == "7"


async def test_a_skip_for_missing_profile_keys_carries_them():
    result, _ = await run(Trigger("remote_start"), requires=("id_token.valid",))
    assert result.status == "skipped"
    assert result.needs == ("id_token.valid", "hooks.remote_start")


async def test_a_skip_for_a_missing_capability_carries_no_profile_key():
    adapter = FakeAdapter(capabilities=frozenset())
    result, _ = await run(Send("Heartbeat"), adapter=adapter)
    assert result.status == "skipped" and result.needs == ()


# --- resend_while_pending: a later boot the CSMS may put off -------------------------------


def later_boot(**expect) -> Send:
    return Send("BootNotification", BOOT, Expect(**expect), resend_while_pending=True)


MATCH_ACCEPTED = {"status": "Accepted"}


@pytest.mark.parametrize("match", [None, MATCH_ACCEPTED])
async def test_a_later_boot_is_resent_after_pending_and_passes_once_accepted(match):
    timing = Timing(poll_interval=0.01, grace=0.3, boot_interval_bounds=(0.2, 0.2))
    started = time.monotonic()
    result, adapter = await run(
        later_boot(match=match),
        Send("Heartbeat"),
        behavior=CsmsBehavior(boot_pending_times=1),
        timing=timing,
    )
    assert result.status == "pass", result.reason
    assert adapter.calls("BootNotification") == 2
    assert time.monotonic() - started >= 0.2


@pytest.mark.parametrize("match", [None, MATCH_ACCEPTED])
async def test_a_later_boot_that_is_rejected_fails_the_scenario_without_a_resend(match):
    result, adapter = await run(
        later_boot(match=match),
        Send("Heartbeat"),
        behavior=CsmsBehavior(boot_status="Rejected"),
    )
    assert result.status == "fail" and "Rejected" in result.reason, result.reason
    assert adapter.calls("BootNotification") == 1
    assert adapter.calls("Heartbeat") == 0


@pytest.mark.parametrize("match", [None, MATCH_ACCEPTED])
async def test_a_later_boot_still_pending_after_the_last_resend_fails_the_scenario(match):
    result, adapter = await run(
        later_boot(match=match),
        Send("Heartbeat"),
        behavior=CsmsBehavior(boot_status="Pending"),
    )
    assert result.status == "fail" and "Pending" in result.reason, result.reason
    assert adapter.calls("BootNotification") == 4
    assert adapter.calls("Heartbeat") == 0


@pytest.mark.parametrize("match", [None, {"status": "Pending"}])
async def test_a_later_boot_is_not_resent_when_pending_is_the_expected_status(match):
    result, adapter = await run(
        later_boot(match=match),
        behavior=CsmsBehavior(boot_status="Pending"),
        profile=Profile(expected_boot_status="Pending"),
    )
    assert result.status == "pass", result.reason
    assert adapter.calls("BootNotification") == 1


async def test_without_the_field_a_later_boot_answered_pending_is_not_resent():
    result, adapter = await run(
        Send("BootNotification", BOOT, Expect(match=MATCH_ACCEPTED)),
        behavior=CsmsBehavior(boot_pending_times=1),
    )
    assert result.status == "fail" and adapter.calls("BootNotification") == 1


async def test_a_later_boot_that_expects_a_call_error_is_judged_like_any_send():
    async def refuses(station):
        station.reply_for = lambda action, payload: None

    result, adapter = await run(later_boot(call_error=("NotImplemented",)), behavior=refuses)
    assert result.status == "pass", result.reason
    assert adapter.calls("BootNotification") == 1


async def test_a_setup_boot_with_the_field_still_ends_the_run():
    adapter = FakeAdapter(CsmsBehavior(boot_status="Rejected"))
    with pytest.raises(BootNotAccepted):
        await run_scenario(
            scenario(boot(resend_while_pending=True)),
            adapter,
            spec("CPX"),
            Profile(),
            False,
            timing=FAST,
        )


async def test_a_later_boot_judges_the_accepted_answer_with_its_match():
    result, _ = await run(
        later_boot(match={"interval": 999}), behavior=CsmsBehavior(boot_pending_times=1)
    )
    assert result.status == "fail" and "did not match" in result.reason, result.reason


async def test_a_later_boot_judges_the_last_pending_answer_with_its_match():
    result, _ = await run(
        later_boot(match=MATCH_ACCEPTED), behavior=CsmsBehavior(boot_status="Pending")
    )
    assert result.status == "fail" and "did not match" in result.reason, result.reason


async def test_a_later_boot_that_expects_pending_still_applies_its_match():
    result, _ = await run(
        later_boot(match=MATCH_ACCEPTED),
        behavior=CsmsBehavior(boot_status="Pending"),
        profile=Profile(expected_boot_status="Pending"),
    )
    assert result.status == "fail" and "did not match" in result.reason, result.reason


async def test_the_field_changes_nothing_about_the_match_of_a_setup_boot():
    step = boot(expect=Expect(match=MATCH_ACCEPTED), resend_while_pending=True)
    with pytest.raises(SetupError) as info:
        await run(step, behavior=CsmsBehavior(boot_pending_times=1))
    assert "did not match" in info.value.message


async def test_a_setup_step_that_is_not_a_boot_is_not_judged_by_a_boot_status():
    result, _ = await run(Send("Heartbeat", setup=True))
    assert result.status == "pass", result.reason


async def test_a_later_boot_still_pending_with_a_match_says_how_often_it_was_resent():
    result, _ = await run(
        later_boot(match=MATCH_ACCEPTED), behavior=CsmsBehavior(boot_status="Pending")
    )
    assert "after 3 resend(s)" in result.reason, result.reason
    at_once, _ = await run(
        later_boot(match=MATCH_ACCEPTED), behavior=CsmsBehavior(boot_status="Rejected")
    )
    assert "resend" not in at_once.reason, at_once.reason


# -- await ... after_send -----------------------------------------------------------------

CALL_ON_BOOT = CsmsBehavior(send_unsolicited_get_configuration=True)


def after_send(within=0.3) -> Await:
    return Await("GetConfiguration", within, after_send=True)


class CallingAdapter(FakeAdapter):
    """The CSMS calls GetConfiguration when the station opens, or around a chosen send."""

    def __init__(self, when: str) -> None:
        super().__init__(CsmsBehavior())
        self.when = when

    def _call(self, handle: str) -> None:
        self.stations[handle]._csms_calls("GetConfiguration", {})

    async def open_station(self, spec):
        handle = await super().open_station(spec)
        if self.when == "open":
            self._call(handle)
        return handle

    async def send(self, handle, action, payload):
        # Logged ahead of the station's frame but after the pre-send pull, as with a lagging log.
        if self.when == "just before send" and action == "Heartbeat":
            self._call(handle)
        uid = await super().send(handle, action, payload)
        if self.when == "after send" and action == "Heartbeat":
            self._call(handle)
        if self.when == "after first boot" and self.calls("BootNotification") == 1:
            self._call(handle)
        return uid

    async def send_raw(self, handle, text):
        if self.when == "during send_raw":
            self._call(handle)
        await super().send_raw(handle, text)


async def test_after_send_ignores_a_call_from_before_the_last_send():
    steps = (boot(), Send("Heartbeat"))
    fresh, _ = await run(*steps, after_send(), behavior=CALL_ON_BOOT)
    assert fresh.status == "fail", fresh
    assert "did not call GetConfiguration" in fresh.reason, fresh.reason

    plain, _ = await run(*steps, Await("GetConfiguration", 0.3), behavior=CALL_ON_BOOT)
    assert plain.status == "pass", plain.reason


async def test_after_send_counts_a_call_between_the_send_and_its_answer():
    result, _ = await run(boot(), after_send(), behavior=CALL_ON_BOOT)
    assert result.status == "pass", result.reason


async def test_after_send_counts_a_call_after_the_answer():
    result, _ = await run(
        boot(), Send("Heartbeat"), after_send(), adapter=CallingAdapter("after send")
    )
    assert result.status == "pass", result.reason


async def test_after_send_counts_from_a_send_raw_too():
    ignore = SendRaw("nonsense", Expect(no_answer_is_ok=True, within=0.1))
    during, _ = await run(ignore, after_send(), adapter=CallingAdapter("during send_raw"))
    assert during.status == "pass", during.reason

    before, _ = await run(boot(), ignore, after_send(), behavior=CALL_ON_BOOT)
    assert "did not call GetConfiguration" in before.reason, before.reason


async def test_after_send_takes_the_later_of_the_trigger_and_send_marks():
    idle = Profile(hooks={"h": "true"}, default_timeout=1)
    send_is_later = (Trigger("h"), boot(), Send("Heartbeat"))
    fresh, _ = await run(*send_is_later, after_send(), behavior=CALL_ON_BOOT, profile=idle)
    assert "did not call GetConfiguration" in fresh.reason, fresh.reason
    plain, _ = await run(
        *send_is_later, Await("GetConfiguration", 0.3), behavior=CALL_ON_BOOT, profile=idle
    )
    assert plain.status == "pass", plain.reason

    trigger_is_later, _ = await run(
        boot(), Trigger("h"), after_send(), behavior=CALL_ON_BOOT, profile=idle
    )
    assert "did not call GetConfiguration" in trigger_is_later.reason, trigger_is_later.reason


async def test_after_send_without_an_earlier_send_is_a_plain_await():
    result, _ = await run(after_send(), adapter=CallingAdapter("open"))
    assert result.status == "pass", result.reason


async def test_after_send_ignores_a_call_logged_ahead_of_the_stations_own_frame():
    steps = (boot(), Send("Heartbeat"))
    result, _ = await run(*steps, after_send(), adapter=CallingAdapter("just before send"))
    assert "did not call GetConfiguration" in result.reason, result.reason
    plain, _ = await run(
        *steps, Await("GetConfiguration", 0.3), adapter=CallingAdapter("just before send")
    )
    assert plain.status == "pass", plain.reason


@pytest.mark.parametrize("setup", [True, False])
async def test_after_send_counts_from_the_first_attempt_of_a_resent_boot(setup):
    adapter = CallingAdapter("after first boot")
    adapter.behavior = CsmsBehavior(boot_pending_times=1)
    step = boot() if setup else Send("BootNotification", BOOT, resend_while_pending=True)
    result, adapter = await run(step, after_send(), adapter=adapter)
    assert adapter.calls("BootNotification") == 2
    assert result.status == "pass", result.reason


async def test_after_send_falls_back_to_the_pre_send_position_without_the_stations_frame():
    class Unlogged(CallingAdapter):
        async def frames(self, handle, after_seq):
            frames = await super().frames(handle, after_seq)
            return [f for f in frames if not (f.direction == "to_csms" and "Heartbeat" in f.text)]

    steps = (boot(), Send("Heartbeat"), after_send())
    during, _ = await run(*steps, adapter=Unlogged("just before send"))
    assert during.status == "pass", during.reason
    never = Unlogged("never")
    never.behavior = CALL_ON_BOOT
    before, _ = await run(*steps, adapter=never)
    assert "did not call GetConfiguration" in before.reason, before.reason


async def test_after_send_keeps_the_first_attempts_position_without_the_stations_frames():
    class Unlogged(CallingAdapter):
        async def frames(self, handle, after_seq):
            frames = await super().frames(handle, after_seq)
            return [f for f in frames if not (f.direction == "to_csms" and "BootNoti" in f.text)]

    adapter = Unlogged("after first boot")
    adapter.behavior = CsmsBehavior(boot_pending_times=1)
    result, _ = await run(boot(), after_send(), adapter=adapter)
    assert result.status == "pass", result.reason


# -- ids a hook is given ------------------------------------------------------------------

HOOK_IDS = (
    "OCPP_CHARGING_PROFILE_ID",
    "OCPP_DISPLAY_MESSAGE_ID",
    "OCPP_MONITOR_ID",
    "OCPP_TARIFF_ID",
)


async def _hook_ids(tmp_path, *captures) -> list[str]:
    out = tmp_path / "ids.txt"
    printed = " ".join(f'"${name}"' for name in HOOK_IDS)
    hook = f"printf '%s\\n' {printed} > {shlex.quote(str(out))}"
    result, _ = await run(boot(), *captures, Trigger("h"), profile=Profile(hooks={"h": hook}))
    assert result.status == "pass", result.reason
    return out.read_text().split("\n")[:-1]


async def test_hook_gets_the_captured_ids(tmp_path):
    # The boot answer's interval is an integer; it stands in for a captured id.
    ids = await _hook_ids(
        tmp_path,
        Capture(
            {
                "charging_profile_id": "$.interval",
                "display_message_id": "$.status",
                "monitor_id": "$.interval",
                "tariff_id": "$.status",
            }
        ),
    )
    assert ids == ["10", "Accepted", "10", "Accepted"]


async def test_hook_ids_are_empty_without_a_capture(tmp_path):
    assert await _hook_ids(tmp_path) == ["", "", "", ""]


async def test_an_await_after_send_timeout_says_no_call_came_after_the_last_send():
    result, _ = await run(boot(), Send("Heartbeat"), after_send(), behavior=CALL_ON_BOOT)
    assert result.reason == (
        "the CSMS did not call GetConfiguration after the last send or trigger within 0.3s"
    )


async def test_a_plain_await_timeout_keeps_its_message():
    result, _ = await run(boot(), Send("Heartbeat"), Await("GetConfiguration", 0.3))
    assert result.reason == "the CSMS did not call GetConfiguration within 0.3s"
