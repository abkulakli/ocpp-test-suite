"""Spec bodies shared by the per-version acceptance modules."""

from __future__ import annotations

from common import FOOTER_URL, HOOKS_DIR, RunResult
from fake_adapter import CsmsBehavior

#: Scenarios that need nothing but the wire: no token, no hook.
WIRE_ONLY = {
    "boot_accepted", "heartbeat", "status_notification",
    "unknown_action", "malformed_frame", "reconnect_reboot",
}  # fmt: skip

#: One scenario per profile requirement kind, to pin the "needs <key>" wording.
NEEDS = {
    "v16": {"authorize_valid": "id_token.", "remote_start": "hooks.", "reset_hard": "hooks."},
    "v201": {"authorize_valid": "id_token.", "request_start": "hooks.", "reset_on_idle": "hooks."},
}

#: The scenario a hook-failure spec drives, per version.
HOOK_SCENARIO = {
    "v16": ("remote_start", "remote_start"),
    "v201": ("request_start", "request_start"),
}


def check_all_core_pass(run, version: str) -> None:
    r: RunResult = run(version, html=True)
    assert r.exit_code == 0, r.describe()
    cases = r.cases()
    assert len(cases) == 16, sorted(cases)
    assert {c["status"] for c in cases.values()} == {"pass"}, cases
    suite = r.suite()
    assert suite.get("failures") == "0" and suite.get("errors", "0") == "0"
    assert r.output.rstrip().splitlines()[-1].find(FOOTER_URL) != -1, r.output[-300:]


def check_minimal_profile(run, version: str) -> None:
    r = run(version, profile="none")
    assert r.exit_code == 0, r.describe()
    cases = r.cases()
    for name in WIRE_ONLY:
        assert r.by_name(name)["status"] == "pass", (name, cases)
    skipped = {k: v for k, v in cases.items() if v["status"] == "skipped"}
    assert skipped, cases
    assert {c["status"] for c in cases.values()} <= {"pass", "skipped"}
    for name, key in NEEDS[version].items():
        reason = r.by_name(name)
        assert reason["status"] == "skipped", (name, reason)
        assert "needs" in reason["reason"] and key in reason["reason"], reason
    for v in skipped.values():
        assert "ocpp-test.yaml" in v["reason"], v


def check_unknown_action_wrong_code(run, version: str) -> None:
    r = run(version, CsmsBehavior(unknown_action_reply="wrong_code"), select=("unknown_action",))
    assert r.exit_code == 1, r.describe()
    case = r.by_name("unknown_action")
    assert case["status"] == "fail", case
    assert "InternalError" in case["reason"] or "NotImplemented" in case["reason"], case


def check_unsolicited_call(run, version: str) -> None:
    r = run(version, CsmsBehavior(send_unsolicited_get_configuration=True))
    assert r.exit_code == 0, r.describe()
    assert {c["status"] for c in r.cases().values()} == {"pass"}, r.cases()


def check_failing_hook(run, version: str) -> None:
    scenario, hook = HOOK_SCENARIO[version]
    command = f"sh {HOOKS_DIR / 'failing_hook.sh'}"
    r = run(version, select=(scenario,), hooks={hook: command})
    assert r.exit_code == 1, r.describe()
    case = r.by_name(scenario)
    assert case["status"] == "fail", case
    assert f'trigger hook "{hook}" exited 3' in case["reason"], case
    assert "csms admin api unreachable" in case["reason"], case


def check_invalid_payload(run, version: str) -> None:
    behavior = CsmsBehavior(invalid_heartbeat_payload=True)
    strict = run(version, behavior, select=("heartbeat",))
    assert strict.exit_code == 1, strict.describe()
    assert strict.by_name("heartbeat")["status"] == "fail"
    assert "currentTime" in strict.by_name("heartbeat")["reason"]
    lenient = run(version, behavior, select=("heartbeat",), extra=("--lenient",))
    assert lenient.exit_code == 0, lenient.describe()
    assert lenient.by_name("heartbeat")["status"] == "warn"
