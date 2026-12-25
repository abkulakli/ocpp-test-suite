"""Acceptance specs for OCPP 1.6J, plus the version-independent run behaviour.

Each spec drives ``ocpp-test run`` against the fake adapter. They are written before the
code (ATDD) and stay red until the ``run`` command, the scenarios and the reports exist.
"""

from __future__ import annotations

import html
import re
import time

import httpx
import pytest
import respx
from checks import (
    MALFORMED_CASES,
    UNKNOWN_TYPE_CASES_V16,
    check_all_core_pass,
    check_failing_hook,
    check_invalid_payload,
    check_malformed_frame,
    check_minimal_profile,
    check_station_closed_after_failure,
    check_station_closed_after_setup_error,
    check_unknown_action_wrong_code,
    check_unknown_message_type,
    check_unsolicited_call,
)
from common import CP_ID, CSMS_URL, FOOTER_URL, SCENARIO_COUNT
from fake_adapter import PLANS_URL, CsmsBehavior

V = "v16"
API_KEY = "sk-acceptance-API-KEY-123"
PASSWORD = "pw-Acceptance-4567"
URL_PASSWORD = "s3cr3t-url-pw"
SECONDS = re.compile(r"\d+(\.\d+)?\s*s\b")


# --- the core run ---------------------------------------------------------------------


def test_all_core_scenarios_pass_against_correct_csms(run):
    check_all_core_pass(run, V)


def test_minimal_profile_runs_wire_only_scenarios(run):
    check_minimal_profile(run, V)


def test_unsolicited_csms_call_does_not_break_matching(run):
    check_unsolicited_call(run, V)


def test_log_lag_does_not_fail_step(run):
    # Review Focus 5: the log trails the event by a second, the step must still pass.
    r = run(V, CsmsBehavior(log_lag_s=1.0), select=(".heartbeat",))
    assert r.exit_code == 0, r.describe()
    assert r.by_name("heartbeat")["status"] == "pass"


# --- negative paths on the wire --------------------------------------------------------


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


@pytest.mark.parametrize(("reply", "status", "exit_code"), MALFORMED_CASES)
def test_malformed_frame_outcomes(run, reply, status, exit_code):
    # No answer within the timeout is a warn by design.
    check_malformed_frame(run, V, reply, status, exit_code)


def test_invalid_payload_fails_strict_warns_lenient(run):
    check_invalid_payload(run, V)


# --- ordinary failures -----------------------------------------------------------------


def test_invalid_token_fails_authorize_valid_and_passes_authorize_invalid(run):
    r = run(V, CsmsBehavior(valid_tokens=()), select=("authorize",))
    assert r.exit_code == 1, r.describe()
    assert r.by_name("authorize_valid")["status"] == "fail", r.cases()
    assert r.by_name("authorize_invalid")["status"] == "pass", r.cases()


def test_silent_csms_fails_naming_action_and_timeout(run):
    r = run(V, CsmsBehavior(no_reply_to="Heartbeat"), select=(".heartbeat",))
    assert r.exit_code == 1, r.describe()
    case = r.by_name("heartbeat")
    assert case["status"] == "fail", case
    assert "Heartbeat" in case["reason"] and SECONDS.search(case["reason"]), case


def test_reply_stamped_after_the_deadline_is_reported_as_late(run):
    behavior = CsmsBehavior(reply_stamp_late_s=60.0, late_reply_to="Heartbeat")
    r = run(V, behavior, select=(".heartbeat",))
    assert r.exit_code == 1, r.describe()
    case = r.by_name("heartbeat")
    assert case["status"] == "fail" and "late by" in case["reason"], case


# --- setup errors ----------------------------------------------------------------------


def test_boot_rejected_is_setup_error(run):
    r = run(V, CsmsBehavior(boot_status="Rejected"), select=("boot_accepted",))
    r.assert_setup_error(CP_ID, "Rejected", "expected_boot_status")


def test_boot_pending_then_accepted_passes(run):
    r = run(V, CsmsBehavior(boot_pending_times=1), select=(".heartbeat",))
    assert r.exit_code == 0, r.describe()
    assert r.by_name("heartbeat")["status"] == "pass"
    assert r.adapter.calls("BootNotification") == 2


def test_boot_pending_forever_is_setup_error_after_three_resends(run):
    r = run(V, CsmsBehavior(boot_status="Pending"), select=(".heartbeat",))
    r.assert_setup_error(CP_ID, "Pending")
    assert r.adapter.calls("BootNotification") == 4  # the first call and three resends


def test_expected_boot_status_rejected_passes_when_the_csms_rejects(run):
    r = run(
        V,
        CsmsBehavior(boot_status="Rejected"),
        select=(".heartbeat",),
        profile_overrides={"expected_boot_status": "Rejected"},
    )
    assert r.exit_code == 0, r.describe()
    assert r.by_name("heartbeat")["status"] == "pass"


def test_unreachable_csms_is_setup_error(run):
    r = run(V, CsmsBehavior(reachable=False))
    r.assert_setup_error(CSMS_URL)
    assert "internet" in r.output.lower() or "tunnel" in r.output.lower(), r.output
    assert r.adapter.open_attempts == 1, "the run must stop at the first setup error"
    assert "fail" not in {c["status"] for c in r.cases().values()}


def test_local_url_flagged_before_any_call(run, monkeypatch):
    # Review Focus 3: a loopback or private CSMS URL cannot be reached by a cloud simulator.
    # The SimItNow adapter flags it before it makes a single HTTP request.
    monkeypatch.setenv("SIMITNOW_API_KEY", API_KEY)
    with respx.mock(assert_all_called=False, assert_all_mocked=False) as router:
        any_call = router.route().mock(return_value=httpx.Response(200, json={}))
        r = run(
            V, simulator="simitnow", csms_url="ws://localhost:9000/ocpp", select=(".heartbeat",)
        )
    assert not any_call.called, "an HTTP request was made before the URL check"
    r.assert_setup_error("ws://localhost:9000/ocpp", "tunnel")


def test_missing_api_key_is_setup_error(run, monkeypatch):
    monkeypatch.delenv("SIMITNOW_API_KEY", raising=False)
    with respx.mock(assert_all_called=False, assert_all_mocked=False) as router:
        any_call = router.route().mock(return_value=httpx.Response(200, json={}))
        r = run(V, simulator=None, select=(".heartbeat",))  # no flag: SimItNow is the default
    assert not any_call.called, "an HTTP request was made without an API key"
    r.assert_setup_error("SIMITNOW_API_KEY")


def test_zero_matched_is_setup_error(run):
    r = run(V, select=("no_such_scenario_xyz",))
    r.assert_setup_error()
    assert "no scenarios" in r.output.lower(), r.output


def test_unknown_profile_key_is_setup_error(run):
    r = run(V, profile_overrides={"bogus_key": 1})
    r.assert_setup_error("bogus_key")


def test_missing_profile_file_is_setup_error(run):
    r = run(V, profile="missing")
    r.assert_setup_error("nope.yaml")


def test_broken_scenario_file_is_setup_error(run, tmp_path):
    folder = tmp_path / "my-scenarios" / "v16" / "core"
    folder.mkdir(parents=True)
    (folder / "broken.yaml").write_text("id: [unclosed\n")
    r = run(V, profile="none", extra=("--scenarios-dir", str(tmp_path / "my-scenarios")))
    r.assert_setup_error("broken.yaml")


def test_unknown_simulator_lists_installed_adapters(run):
    r = run(V, simulator="nosuch")
    r.assert_setup_error("nosuch", "Installed adapters")


# --- quota -----------------------------------------------------------------------------


def test_quota_exceeded_between_scenarios(run):
    # Review Focus 4: finished results are kept, the rest is skipped, exit 2, plans link once.
    r = run(V, CsmsBehavior(quota_after_stations=3))
    r.assert_setup_error(PLANS_URL)
    assert r.output.count(PLANS_URL) == 1, r.output
    cases = r.cases()
    assert len(cases) == SCENARIO_COUNT[V], sorted(cases)
    statuses = [cases[i]["status"] for i in cases]  # JUnit order is the run order
    assert statuses == ["pass"] * 3 + ["skipped"] * (SCENARIO_COUNT[V] - 3), statuses
    assert all("quota" in c["reason"].lower() for c in cases.values() if c["status"] == "skipped")
    assert len(r.adapter.opened) == 3, "no station may be opened after the quota error"
    assert r.adapter.open_attempts == 4


def test_quota_exceeded_on_the_very_first_call(run):
    r = run(V, CsmsBehavior(quota_after_frames=0))
    r.assert_setup_error(PLANS_URL)
    assert r.output.count(PLANS_URL) == 1, r.output
    cases = r.cases()
    assert len(cases) == SCENARIO_COUNT[V]
    assert {c["status"] for c in cases.values()} == {"skipped"}
    assert r.adapter.opened == []


def test_quota_exceeded_in_the_middle_of_a_scenario(run):
    pair = ("core.heartbeat", "core.transaction_full")
    total = run(V, select=pair).adapter.frame_count  # frames the two scenarios record
    r = run(V, CsmsBehavior(quota_after_frames=total - 2), select=pair)
    r.assert_setup_error(PLANS_URL)
    assert r.output.count(PLANS_URL) == 1, r.output
    assert r.by_name("heartbeat")["status"] == "pass"
    assert r.by_name("transaction_full")["status"] == "skipped"
    assert r.adapter.open_now == set()


# --- structure of a run ----------------------------------------------------------------


@pytest.mark.parametrize(("reply", "status", "exit_code"), UNKNOWN_TYPE_CASES_V16)
def test_unknown_message_type_outcomes(run, reply, status, exit_code):
    check_unknown_message_type(run, V, reply, status, exit_code)


def test_station_is_closed_after_a_failing_scenario(run):
    check_station_closed_after_failure(run, V)


def test_station_is_closed_after_a_setup_error(run):
    check_station_closed_after_setup_error(run, V)


def test_missing_capability_skips_with_adapter_name(run):
    caps = frozenset({"send", "set_reply", "disconnect", "frames"})  # no send_raw
    r = run(V, capabilities=caps, select=("unknown_action", "malformed_frame"))
    assert r.exit_code == 0, r.describe()
    for name in ("unknown_action", "malformed_frame"):
        case = r.by_name(name)
        assert case["status"] == "skipped", case
        assert "not supported by fake" in case["reason"] and "send_raw" in case["reason"], case
    assert r.adapter.opened == [], "a skipped scenario must not open a station"


def test_missing_disconnect_capability_skips_the_reconnect_scenario(run):
    caps = frozenset({"send", "send_raw", "set_reply", "frames"})  # no disconnect
    r = run(V, capabilities=caps, select=("reconnect_reboot",))
    assert r.exit_code == 0, r.describe()
    case = r.by_name("reconnect_reboot")
    assert case["status"] == "skipped", case
    assert "not supported by fake" in case["reason"] and "disconnect" in case["reason"], case


# --- hooks -----------------------------------------------------------------------------


def test_failing_hook_fails_scenario(run):
    check_failing_hook(run, V)


def test_hanging_hook_times_out_instead_of_hanging_the_run(run):
    started = time.monotonic()
    r = run(
        V,
        select=("remote_start",),
        hooks={"remote_start": "sleep 30"},
        profile_overrides={"hooks_timeout": 1},
    )
    assert time.monotonic() - started < 15, "the run waited for the hanging hook"
    assert r.exit_code == 1, r.describe()
    case = r.by_name("remote_start")
    reason = case["reason"].lower()
    assert case["status"] == "fail" and 'trigger hook "remote_start"' in reason, case
    assert "timed out" in reason or "timeout" in reason, case


def test_partial_profile_skips_only_the_scenario_missing_its_hook(run):
    r = run(V, select=("remote_start", "reset_soft"), hooks={"remote_start": None})
    assert r.exit_code == 0, r.describe()
    skipped = r.by_name("remote_start")
    assert skipped["status"] == "skipped" and "needs hooks.remote_start" in skipped["reason"]
    assert r.by_name("reset_soft")["status"] == "pass"


# --- credentials and the stations they reach --------------------------------------------


def test_password_and_security_profile_reach_the_adapter(run):
    r = run(V, select=(".heartbeat",), extra=("--password", PASSWORD, "--security-profile", "1"))
    assert r.exit_code == 0, r.describe()
    spec = r.adapter.specs[0]
    assert (spec.csms_url, spec.cp_id, spec.ocpp) == (CSMS_URL, CP_ID, "1.6")
    assert spec.password == PASSWORD and spec.security_profile == 1
    assert spec.station["vendor"] == "OpenOCPPTest"


def test_password_from_the_environment_reaches_the_adapter(run, monkeypatch):
    monkeypatch.setenv("OCPP_TEST_PASSWORD", PASSWORD)
    r = run(V, select=(".heartbeat",))
    assert r.exit_code == 0, r.describe()
    assert r.adapter.specs[0].password == PASSWORD


def test_no_password_and_open_connection_by_default(run, monkeypatch):
    monkeypatch.delenv("OCPP_TEST_PASSWORD", raising=False)
    r = run(V, select=(".heartbeat",))
    assert r.exit_code == 0, r.describe()
    assert r.adapter.specs[0].password is None and r.adapter.specs[0].security_profile == 0


def test_secrets_never_printed(run, monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_KEY", API_KEY)
    # The fake echoes both secrets into the frame log (connection URL, authorization detail,
    # CallError description), and a wrong error code makes the scenario fail, so the reports
    # print the frames of a failing scenario.
    behavior = CsmsBehavior(leak_secrets=True, unknown_action_reply="wrong_code")
    r = run(V, behavior, select=("unknown_action",), html=True, extra=("--password", PASSWORD))
    assert r.exit_code == 1, r.describe()
    # the evidence is printed ...
    for evidence in ("InternalError", "Action is not known"):
        assert evidence in r.junit_text and evidence in r.html_text, evidence
    # ... and the secrets are not
    for secret in (API_KEY, PASSWORD):
        assert secret not in r.output
        assert secret not in r.junit_text
        assert secret not in r.html_text


def test_credentials_in_the_csms_url_are_never_echoed(run):
    url = f"wss://alice:{URL_PASSWORD}@csms.example.test/ocpp"
    r = run(V, CsmsBehavior(invalid_heartbeat_payload=True), select=(".heartbeat",), csms_url=url)
    r2 = run(
        V,
        CsmsBehavior(invalid_heartbeat_payload=True),
        select=(".heartbeat",),
        csms_url=url,
        html=True,
    )
    for result in (r, r2):
        assert result.exit_code == 1, result.describe()
        assert URL_PASSWORD not in result.output
        assert URL_PASSWORD not in result.junit_text
        assert URL_PASSWORD not in result.html_text


# --- reports ---------------------------------------------------------------------------


def test_junit_has_no_simitnow_text(run):
    r = run(V, html=True)
    assert r.exit_code == 0, r.describe()
    assert "simitnow" not in r.junit_text.lower()
    # the footer still shows up where it belongs: terminal and HTML
    assert FOOTER_URL in r.output and FOOTER_URL in r.html_text


def test_footer_appears_once_and_html_is_self_contained(run):
    r = run(V, html=True, select=(".heartbeat",))
    assert r.exit_code == 0, r.describe()
    assert r.output.count(FOOTER_URL) == 1, r.output
    page = r.html_text
    hrefs = [html.unescape(h) for h in re.findall(r'<a\s[^>]*href="([^"]+)"', page)]
    assert hrefs.count(FOOTER_URL) == 1, hrefs  # a plain <a href>, exactly once
    urls = [html.unescape(u) for u in re.findall(r'(?:src|href)=["\'](https?:[^"\']+)', page)]
    assert urls == [FOOTER_URL], urls  # no external asset; the footer link is the only URL
    for external in ('src="http', "src='http", "<link", "@import", "url(http", "<iframe"):
        assert external not in page, external
