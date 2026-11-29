"""Acceptance specs for OCPP 1.6J, plus the version-independent run behaviour.

Each spec drives ``ocpp-test run`` against the fake adapter. They are written before the
code (ATDD) and stay red until the ``run`` command, the scenarios and the reports exist.
"""

from __future__ import annotations

import httpx
import pytest
import respx
from checks import (
    check_all_core_pass,
    check_failing_hook,
    check_invalid_payload,
    check_minimal_profile,
    check_unknown_action_wrong_code,
    check_unsolicited_call,
)
from common import CP_ID, CSMS_URL, FOOTER_URL
from fake_adapter import PLANS_URL, CsmsBehavior

V = "v16"
API_KEY = "sk-acceptance-API-KEY-123"
PASSWORD = "pw-Acceptance-4567"


def test_all_core_scenarios_pass_against_correct_csms(run):
    check_all_core_pass(run, V)


def test_minimal_profile_runs_wire_only_scenarios(run):
    check_minimal_profile(run, V)


def test_unknown_action_wrong_code_fails(run):
    check_unknown_action_wrong_code(run, V)


def test_unknown_action_not_implemented_passes(run):
    r = run(V, select=("unknown_action",))
    assert r.exit_code == 0, r.describe()
    assert r.by_name("unknown_action")["status"] == "pass"


def test_unknown_action_close_is_warn(run):
    r = run(V, CsmsBehavior(unknown_action_reply="close"), select=("unknown_action",))
    assert r.exit_code == 0, r.describe()
    assert r.by_name("unknown_action")["status"] == "warn"


@pytest.mark.parametrize(
    ("malformed_reply", "status"),
    [("FormatViolation", "pass"), ("close", "warn"), ("none", "warn")],
)
def test_malformed_frame_outcomes(run, malformed_reply, status):
    r = run(V, CsmsBehavior(malformed_reply=malformed_reply), select=("malformed_frame",))
    assert r.exit_code == 0, r.describe()
    assert r.by_name("malformed_frame")["status"] == status


def test_invalid_payload_fails_strict_warns_lenient(run):
    check_invalid_payload(run, V)


def test_boot_rejected_is_setup_error(run):
    r = run(V, CsmsBehavior(boot_status="Rejected"), select=("boot_accepted",))
    r.assert_setup_error(CP_ID, "Rejected", "expected_boot_status")


def test_unreachable_csms_is_setup_error(run):
    r = run(V, CsmsBehavior(reachable=False), select=("heartbeat",))
    r.assert_setup_error(CSMS_URL)


def test_local_url_flagged_before_any_call(run, monkeypatch):
    # Review Focus 3: a loopback or private CSMS URL cannot be reached by a cloud simulator.
    # The SimItNow adapter flags it before it makes a single HTTP request.
    monkeypatch.setenv("SIMITNOW_API_KEY", API_KEY)
    with respx.mock(assert_all_called=False, assert_all_mocked=False) as router:
        any_call = router.route().mock(return_value=httpx.Response(200, json={}))
        r = run(V, simulator="simitnow", csms_url="ws://localhost:9000/ocpp", select=("heartbeat",))
    assert not any_call.called, "an HTTP request was made before the URL check"
    r.assert_setup_error("ws://localhost:9000/ocpp", "tunnel")


def test_missing_api_key_is_setup_error(run, monkeypatch):
    monkeypatch.delenv("SIMITNOW_API_KEY", raising=False)
    with respx.mock(assert_all_called=False, assert_all_mocked=False) as router:
        any_call = router.route().mock(return_value=httpx.Response(200, json={}))
        r = run(V, simulator="simitnow", select=("heartbeat",))
    assert not any_call.called, "an HTTP request was made without an API key"
    r.assert_setup_error("SIMITNOW_API_KEY")


def test_quota_exceeded_mid_run(run):
    # Review Focus 4: finished results are kept, the rest is skipped, exit 2, plans link once.
    r = run(V, CsmsBehavior(quota_after_frames=14))
    r.assert_setup_error(PLANS_URL)
    assert r.output.count(PLANS_URL) == 1, r.output
    statuses = [c["status"] for c in r.cases().values()]
    assert "pass" in statuses and "skipped" in statuses, statuses
    assert "fail" not in statuses, statuses
    skipped = [c for c in r.cases().values() if c["status"] == "skipped"]
    assert all("quota" in c["reason"].lower() for c in skipped), skipped


def test_log_lag_does_not_fail_step(run):
    # Review Focus 5: the log trails the event by a second, the step must still pass.
    r = run(V, CsmsBehavior(log_lag_s=1.0), select=("heartbeat",))
    assert r.exit_code == 0, r.describe()
    assert r.by_name("heartbeat")["status"] == "pass"


def test_unsolicited_csms_call_does_not_break_matching(run):
    check_unsolicited_call(run, V)


def test_missing_capability_skips_with_adapter_name(run):
    caps = frozenset({"send", "set_reply", "disconnect", "frames"})  # no send_raw
    r = run(V, capabilities=caps, select=("unknown_action", "malformed_frame"))
    assert r.exit_code == 0, r.describe()
    for name in ("unknown_action", "malformed_frame"):
        case = r.by_name(name)
        assert case["status"] == "skipped", case
        assert "not supported by fake" in case["reason"] and "send_raw" in case["reason"], case
    assert r.adapter.opened == [], "a skipped scenario must not open a station"


def test_failing_hook_fails_scenario(run):
    check_failing_hook(run, V)


def test_zero_matched_is_setup_error(run):
    r = run(V, select=("no_such_scenario_xyz",))
    r.assert_setup_error("no scenarios")


def test_secrets_never_printed(run, monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_KEY", API_KEY)
    # The fake echoes both secrets into the frame log, and a broken Heartbeat answer makes
    # the report print the frames of a failing scenario.
    behavior = CsmsBehavior(leak_secrets=True, invalid_heartbeat_payload=True)
    r = run(V, behavior, select=("heartbeat",), html=True, extra=("--password", PASSWORD))
    assert r.exit_code == 1, r.describe()
    for secret in (API_KEY, PASSWORD):
        assert secret not in r.output
        assert secret not in r.junit_text
        assert secret not in r.html_text
    assert r.html_text and r.junit_text  # both reports exist, so the checks above mean something


def test_junit_has_no_simitnow_text(run):
    r = run(V, html=True)
    assert r.exit_code == 0, r.describe()
    assert "simitnow" not in r.junit_text.lower()
    # the footer still shows up where it belongs: terminal and HTML
    assert FOOTER_URL in r.output and FOOTER_URL in r.html_text
