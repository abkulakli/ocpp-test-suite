"""Pair tests: each one states both outcomes of a single condition and nothing else.

The MC/DC table (docs/mcdc-phase1.md) lists the conditions a path-wide test only happens to
notice. A test here pins one condition from both sides, so it goes red for that condition and
for no other reason.
"""

from __future__ import annotations

from ocpp_test_suite import loader
from ocpp_test_suite._framelog import FrameLog
from ocpp_test_suite._hooks import HookOutcome
from ocpp_test_suite.adapters import Frame
from ocpp_test_suite.adapters.simitnow import SimItNowAdapter
from ocpp_test_suite.cli import main
from ocpp_test_suite.coverage import (
    NOT_WIRE_TESTABLE,
    PLANNED,
    Requirement,
    problems,
    summarize,
)
from ocpp_test_suite.executor import ScenarioResult
from ocpp_test_suite.report._view import ResultView

# -- ResultView.classname ----


def _view(scenario_id: str) -> ResultView:
    return ResultView(scenario_id, "t", "pass", "", (), (), 0.0)


def test_classname_is_the_id_without_its_last_part_or_the_whole_id_when_it_has_no_dot():
    assert _view("v16.core.heartbeat").classname == "v16.core"
    assert _view("heartbeat").classname == "heartbeat"


# -- HookOutcome ----


def test_hook_outcome_message_names_the_one_cause_it_has():
    could_not_run = HookOutcome("h", None, "", 5, error="no sh")
    timed_out = HookOutcome("h", None, "", 5, timed_out=True)
    exited = HookOutcome("h", 3, "boom", 5)
    assert could_not_run.message == 'trigger hook "h" could not run: no sh'
    assert timed_out.message == 'trigger hook "h" timed out after 5s and was killed'
    assert exited.message == 'trigger hook "h" exited 3: boom'
    assert HookOutcome("h", 3, "", 5).message.endswith("(no stderr)")


def test_hook_outcome_fails_for_each_cause_and_not_for_a_clean_exit():
    assert HookOutcome("h", 0, "", 5).failed is False
    assert HookOutcome("h", 1, "", 5).failed is True
    assert HookOutcome("h", None, "", 5, timed_out=True).failed is True
    assert HookOutcome("h", 0, "", 5, error="x").failed is True


# -- the adapter's API key ----


def test_an_explicit_api_key_beats_the_environment_and_the_environment_fills_in_when_none(
    monkeypatch,
):
    monkeypatch.setenv("SIMITNOW_API_KEY", "from-env")
    assert SimItNowAdapter()._api_key == "from-env"
    assert SimItNowAdapter(api_key=None)._api_key == "from-env"
    assert SimItNowAdapter(api_key="explicit")._api_key == "explicit"
    monkeypatch.delenv("SIMITNOW_API_KEY")
    assert SimItNowAdapter()._api_key is None


# -- the security profile flag ----


def test_the_flag_zero_overrides_a_profile_that_asks_for_one_and_no_flag_keeps_the_profile(
    tmp_path, monkeypatch
):
    """``--security-profile 0`` is a value, not an absent flag: it must beat the profile."""
    from click.testing import CliRunner
    from fake_adapter import CsmsBehavior, FakeAdapter

    from ocpp_test_suite import adapters

    profile = tmp_path / "p.yaml"
    profile.write_text("security_profile: 1\n")
    seen = []

    class Recording(FakeAdapter):
        async def open_station(self, spec):
            seen.append(spec.security_profile)
            return await super().open_station(spec)

    monkeypatch.setattr(adapters, "load_adapter", lambda name: Recording(CsmsBehavior()))
    base = ["run", "--csms-url", "wss://c.example.test/o", "--cp-id", "C", "--ocpp", "1.6"]
    base += ["--simulator", "fake", "--profile", str(profile), "--select", "heartbeat"]
    CliRunner().invoke(main, [*base, "--security-profile", "0"])
    CliRunner().invoke(main, base)
    assert seen[:1] == [0] and seen[1:2] == [1], seen


# -- the coverage matrix checks ----


def _req(id_: str, status: str = PLANNED, reason: str | None = None) -> Requirement:
    return Requirement(id_, status, reason)


def test_a_not_wire_testable_entry_needs_a_text_reason_that_is_not_blank():
    for bad in (None, "", "   ", 5):
        found = problems({"A": _req("A", NOT_WIRE_TESTABLE, bad)}, set(), "m.yaml")
        assert found == ["A: not_wire_testable needs a one-line reason"], bad
    assert problems({"A": _req("A", NOT_WIRE_TESTABLE, "hardware only")}, set(), "m") == []


def test_a_requirement_a_scenario_cites_cannot_be_not_wire_testable():
    matrix = {"A": _req("A", NOT_WIRE_TESTABLE, "reason")}
    assert problems(matrix, {"A"}, "m") == ["A: cited by a scenario but marked not_wire_testable"]
    assert problems(matrix, set(), "m") == []
    assert problems({"A": _req("A")}, {"A"}, "m") == []


def test_only_planned_and_not_wire_testable_entries_are_counted_apart():
    matrix = {
        "1.6:4.1": _req("1.6:4.1"),
        "1.6:4.2": _req("1.6:4.2", NOT_WIRE_TESTABLE, "reason"),
        "1.6:4.3": _req("1.6:4.3"),
    }
    (row,) = summarize("1.6", matrix, {"1.6:4.1"})
    assert (row.covered, row.total, row.not_wire_testable) == (1, 2, 1)


# -- durations and expectations in scenario files ----


def test_a_duration_in_milliseconds_is_scaled_and_one_in_seconds_is_not():
    assert loader._seconds("500ms") == 0.5
    assert loader._seconds("2s") == 2.0
    assert loader._seconds(3) == 3.0


def test_an_expectation_reads_call_error_as_one_name_or_a_list_and_within_only_when_given():
    assert loader._expect({"call_error": "NotImplemented"}).call_error == ("NotImplemented",)
    assert loader._expect({"call_error": ["A", "B"]}).call_error == ("A", "B")
    assert loader._expect({"call_error": []}).call_error is None
    assert loader._expect({"within": "2s"}).within == 2.0
    assert loader._expect({"match": {}}).within is None


# -- the frame log ----


class _StubAdapter:
    def __init__(self, frames: list[Frame]) -> None:
        self._frames = frames

    async def frames(self, handle: str, after_seq: int) -> list[Frame]:
        return [f for f in self._frames if f.seq > after_seq]


async def _problems_for(direction: str, text: str, ocpp: str = "1.6") -> list[tuple[str, str]]:
    log = FrameLog(_StubAdapter([Frame(1, 1.0, direction, text)]), "h", ocpp, False)
    await log.pull()
    return log.problems


async def test_a_malformed_frame_is_a_failure_only_when_the_csms_sent_it():
    found = await _problems_for("from_csms", "not json")
    assert [level for level, _ in found] == ["fail"]
    assert "malformed frame" in found[0][1]
    assert await _problems_for("to_csms", "not json") == [], "the scenario injected it"


async def test_a_2_1_central_system_may_send_a_call_result_error_and_a_send_frame():
    for text in ('[5,"u","FormatViolation","",{}]', '[6,"u","NotifyPeriodicEventStream",{}]'):
        assert await _problems_for("from_csms", text, "2.1") == []
        found = await _problems_for("from_csms", text, "2.0.1")
        assert [level for level, _ in found] == ["fail"], "2.0.1 has no such message type"


async def test_a_call_result_error_counts_as_an_error_answer():
    log = FrameLog(
        _StubAdapter([Frame(1, 1.0, "from_csms", '[5,"u","FormatViolation","",{}]')]),
        "h",
        "2.1",
        False,
    )
    await log.pull()
    assert [e.code for _, e in log.errors] == ["FormatViolation"]


# -- the JUnit and terminal reports ----


def _result(status: str, refs: tuple[str, ...] = ()) -> ScenarioResult:
    return ScenarioResult("v16.core.x", "T", status, "why", refs, [], 0.1)


def _meta():
    from ocpp_test_suite.report._view import RunMeta

    return RunMeta("0.1.0", "1.6", "fake", "wss://c.example.test/o", "C", "2026-01-01T00:00:00Z", 1)


def test_the_failure_text_names_the_spec_refs_only_when_there_are_some():
    from ocpp_test_suite.report.junit import render_junit
    from ocpp_test_suite.report.terminal import render_terminal

    with_refs, without = _result("fail", ("1.6:4.6",)), _result("fail")
    assert "Spec: 1.6:4.6" in render_junit([with_refs], _meta())
    assert "Spec:" not in render_junit([without], _meta())
    assert "Spec: 1.6:4.6" in render_terminal([with_refs], _meta(), False)
    assert "Spec:" not in render_terminal([without], _meta(), False)


def test_a_warning_goes_to_junit_system_out_and_a_pass_does_not():
    import xml.etree.ElementTree as ET

    from ocpp_test_suite.report.junit import render_junit

    warn = ET.fromstring(render_junit([_result("warn")], _meta())).find("testcase")
    assert warn.find("system-out").text == "WARN: why"
    passed = ET.fromstring(render_junit([_result("pass")], _meta())).find("testcase")
    assert passed.find("system-out") is None


# -- the set_reply step ----


async def test_set_reply_hands_the_adapter_a_rendered_reply_or_none_and_the_call_error():
    from fake_adapter import CsmsBehavior, FakeAdapter
    from test_executor import run

    from ocpp_test_suite.model import SetReply

    calls = []

    class Recording(FakeAdapter):
        async def set_reply(self, handle, action, reply, call_error=None):
            calls.append((action, reply, call_error))
            await super().set_reply(handle, action, reply, call_error)

    adapter = Recording(CsmsBehavior())
    result, _ = await run(
        SetReply("Reset", {"status": "Accepted", "n": "{{connector_id}}"}),
        SetReply("Reset", call_error="NotSupported"),
        SetReply("Reset"),
        adapter=adapter,
    )
    assert result.status == "pass", result.reason
    assert calls == [
        ("Reset", {"status": "Accepted", "n": 1}, None),
        ("Reset", None, "NotSupported"),
        ("Reset", None, None),
    ]
