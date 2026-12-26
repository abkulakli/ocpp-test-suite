"""Spec bodies shared by the per-version acceptance modules."""

from __future__ import annotations

import html
import re
import shlex

from common import HOOKS_DIR, SCENARIO_COUNT, RunResult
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
NEEDS["v21"] = NEEDS["v201"]

#: The scenario and hook a hook-failure spec drives, per version.
HOOK_SCENARIO = {
    "v16": ("remote_start", "remote_start"),
    "v201": ("request_start", "request_start"),
}
HOOK_SCENARIO["v21"] = HOOK_SCENARIO["v201"]

#: How a spec reference of the Heartbeat scenario looks in each version.
HEARTBEAT_REF = {"v16": r"1\.6:[\w.]+", "v201": r"\bG02\b", "v21": r"\bG02\b"}

#: (malformed_reply, expected status, expected exit code)
MALFORMED_CASES = [
    ("FormatViolation", "pass", 0),
    ("close", "warn", 0),
    ("none", "warn", 0),
    ("wrong_code", "fail", 1),
]

#: The same for an unknown message type, which a CSMS may also ignore. The code
#: MessageTypeNotSupported exists in 2.0.1 and 2.1, not in 1.6.
UNKNOWN_TYPE_CASES = [
    ("none", "pass", 0),
    ("close", "warn", 0),
    ("wrong_code", "fail", 1),
]
UNKNOWN_TYPE_CASES_V2X = [("MessageTypeNotSupported", "pass", 0), *UNKNOWN_TYPE_CASES]
UNKNOWN_TYPE_CASES_V16 = [("MessageTypeNotSupported", "fail", 1), *UNKNOWN_TYPE_CASES]


def check_all_core_pass(run, version: str) -> None:
    r: RunResult = run(version, html=True)
    assert r.exit_code == 0, r.describe()
    cases = r.cases()
    assert len(cases) == SCENARIO_COUNT[version], sorted(cases)
    assert {c["status"] for c in cases.values()} == {"pass"}, cases
    suite = r.suite()
    assert suite.get("failures") == "0" and suite.get("errors", "0") == "0"
    assert re.match(rf"{len(cases)} passed, 0 failed", r.output.rstrip().splitlines()[-1]), (
        r.output[-300:]
    )
    # Run structure: scenarios run in id order, one fresh station each, one at a time, every
    # station closed again.
    ids = list(cases)
    assert ids == sorted(ids), "JUnit order must follow the sorted scenario ids"
    adapter = r.adapter
    count = SCENARIO_COUNT[version]
    assert len(adapter.opened) == count and len(adapter.closed) == count, (
        adapter.opened,
        adapter.closed,
    )
    assert adapter.max_open == 1, "two stations were open at the same time"
    assert adapter.open_now == set(), "a station was left open"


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


def check_malformed_frame(run, version: str, reply: str, status: str, exit_code: int) -> None:
    r = run(version, CsmsBehavior(malformed_reply=reply), select=("malformed_frame",))
    assert r.exit_code == exit_code, r.describe()
    assert r.by_name("malformed_frame")["status"] == status, r.cases()


def check_unknown_message_type(run, version: str, reply: str, status: str, exit_code: int) -> None:
    r = run(version, CsmsBehavior(malformed_reply=reply), select=("unknown_message_type",))
    assert r.exit_code == exit_code, r.describe()
    assert r.by_name("unknown_message_type")["status"] == status, r.cases()


def check_unsolicited_call(run, version: str) -> None:
    r = run(version, CsmsBehavior(send_unsolicited_get_configuration=True))
    assert r.exit_code == 0, r.describe()
    assert {c["status"] for c in r.cases().values()} == {"pass"}, r.cases()


def check_failing_hook(run, version: str) -> None:
    scenario, hook = HOOK_SCENARIO[version]
    command = f"sh {shlex.quote(str(HOOKS_DIR / 'failing_hook.sh'))}"
    r = run(version, select=(scenario,), hooks={hook: command})
    assert r.exit_code == 1, r.describe()
    case = r.by_name(scenario)
    assert case["status"] == "fail", case
    assert f'trigger hook "{hook}" exited 3' in case["reason"], case
    assert "csms admin api unreachable" in case["reason"], case


def check_invalid_payload(run, version: str) -> None:
    behavior = CsmsBehavior(invalid_heartbeat_payload=True)
    strict = run(version, behavior, select=(".heartbeat",), html=True)
    assert strict.exit_code == 1, strict.describe()
    case = strict.by_name("heartbeat")
    assert case["status"] == "fail"
    assert "currentTime" in case["reason"]
    # A failing check shows its evidence: the offending frame and the requirement it covers.
    frame = '{"currentTime":12345}'
    ref = re.compile(HEARTBEAT_REF[version])
    assert frame in case["reason"], case["reason"]
    assert ref.search(case["reason"]), case["reason"]
    page = html.unescape(strict.html_text)
    assert frame in page and ref.search(page)
    lenient = run(version, behavior, select=(".heartbeat",), extra=("--lenient",))
    assert lenient.exit_code == 0, lenient.describe()
    assert lenient.by_name("heartbeat")["status"] == "warn"


def check_station_closed_after_failure(run, version: str) -> None:
    r = run(version, CsmsBehavior(invalid_heartbeat_payload=True), select=(".heartbeat",))
    assert r.exit_code == 1, r.describe()
    assert len(r.adapter.opened) == 1 and len(r.adapter.closed) == 1
    assert r.adapter.open_now == set()


def check_station_closed_after_setup_error(run, version: str) -> None:
    r = run(version, CsmsBehavior(boot_status="Rejected"), select=(".heartbeat",))
    r.assert_setup_error("Rejected")
    assert len(r.adapter.opened) == 1 and len(r.adapter.closed) == 1
    assert r.adapter.open_now == set()
