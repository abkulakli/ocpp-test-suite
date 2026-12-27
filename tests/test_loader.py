"""Scenario loader: file layout, validation, includes and selection."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from ocpp_test_suite.adapters import SetupError
from ocpp_test_suite.loader import ScenarioFileError, load_scenarios
from ocpp_test_suite.model import (
    Await,
    Capture,
    Disconnect,
    Expect,
    Reconnect,
    Send,
    SendRaw,
    SetReply,
    Sleep,
    Trigger,
)
from ocpp_test_suite.profile import FEATURES


def scenario_yaml(
    id_: str = "v16.core.heartbeat",
    *,
    ocpp: str = "1.6",
    spec_refs: str | None = '["CORE-1"]',
    steps: str = "  - send: Heartbeat",
    extra: str = "",
) -> str:
    lines = [
        f"id: {id_}",
        "title: A title",
        f'ocpp: "{ocpp}"',
        "summary: One sentence.",
        extra.rstrip(),
        "steps:",
        steps,
    ]
    if spec_refs is not None:
        lines.insert(3, f"spec_refs: {spec_refs}")
    return "\n".join(line for line in lines if line) + "\n"


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_loads_and_sorts_by_id(tmp_path):
    write(tmp_path, "v16/core/status.yaml", scenario_yaml("v16.core.status_notification"))
    write(tmp_path, "v16/auth/authorize.yaml", scenario_yaml("v16.auth.authorize"))
    write(tmp_path, "v16/core/heartbeat.yaml", scenario_yaml("v16.core.heartbeat"))
    write(tmp_path, "v201/core/heartbeat.yaml", scenario_yaml("v201.core.heartbeat", ocpp="2.0.1"))

    scenarios = load_scenarios(tmp_path, "v16")

    assert [s.id for s in scenarios] == [
        "v16.auth.authorize",
        "v16.core.heartbeat",
        "v16.core.status_notification",
    ]
    first = scenarios[1]
    assert first.title == "A title"
    assert first.ocpp == "1.6"
    assert first.spec_refs == ("CORE-1",)
    assert first.summary == "One sentence."
    assert first.tags == ()
    assert first.requires == ()
    assert first.source == tmp_path / "v16/core/heartbeat.yaml"
    assert first.steps == (Send("Heartbeat", {}, Expect()),)


def test_loads_the_other_version_directory(tmp_path):
    write(tmp_path, "v201/core/heartbeat.yaml", scenario_yaml("v201.core.heartbeat", ocpp="2.0.1"))
    assert [s.id for s in load_scenarios(tmp_path, "v201")] == ["v201.core.heartbeat"]


def test_loads_the_2_1_version_directory_by_either_name(tmp_path):
    write(tmp_path, "v21/core/heartbeat.yaml", scenario_yaml("v21.core.heartbeat", ocpp="2.1"))
    write(tmp_path, "v201/core/heartbeat.yaml", scenario_yaml("v201.core.heartbeat", ocpp="2.0.1"))
    assert [s.id for s in load_scenarios(tmp_path, "2.1")] == ["v21.core.heartbeat"]
    assert [s.id for s in load_scenarios(tmp_path, "v21")] == ["v21.core.heartbeat"]
    assert [s.id for s in load_scenarios(tmp_path, "2.0.1")] == ["v201.core.heartbeat"]


def test_a_2_1_file_must_say_2_1_and_sit_in_v21(tmp_path):
    write(tmp_path, "v21/core/x.yaml", scenario_yaml("v21.core.heartbeat", ocpp="2.0.1"))
    with pytest.raises(ScenarioFileError, match="ocpp"):
        load_scenarios(tmp_path, "v21")
    write(tmp_path, "v21/core/x.yaml", scenario_yaml("v201.core.heartbeat", ocpp="2.1"))
    with pytest.raises(ScenarioFileError, match="v21"):
        load_scenarios(tmp_path, "v21")


def test_missing_version_directory_is_empty(tmp_path):
    assert load_scenarios(tmp_path, "v16") == []


def test_select_substring_and_tags_all_required(tmp_path):
    write(
        tmp_path,
        "v16/core/heartbeat.yaml",
        scenario_yaml("v16.core.heartbeat", extra="tags: [smoke, core]"),
    )
    write(
        tmp_path,
        "v16/core/status.yaml",
        scenario_yaml("v16.core.status_notification", extra="tags: [core]"),
    )
    write(tmp_path, "v16/auth/authorize.yaml", scenario_yaml("v16.auth.authorize"))

    def ids(**kw):
        return [s.id for s in load_scenarios(tmp_path, "v16", **kw)]

    assert ids(select=("heartbeat",)) == ["v16.core.heartbeat"]
    assert ids(select=("heartbeat", "authorize")) == ["v16.auth.authorize", "v16.core.heartbeat"]
    assert ids(select=("v16.core",)) == ["v16.core.heartbeat", "v16.core.status_notification"]
    assert ids(tags=("core",)) == ["v16.core.heartbeat", "v16.core.status_notification"]
    assert ids(tags=("core", "smoke")) == ["v16.core.heartbeat"]
    assert ids(select=("status",), tags=("smoke",)) == []
    assert ids(select=("no_such_thing",)) == []


def test_include_inlines_fragment_steps(tmp_path):
    write(
        tmp_path,
        "v16/_fragments/boot.yaml",
        "steps:\n  - send: BootNotification\n    payload: {chargePointVendor: V}\n",
    )
    write(tmp_path, "v16/_fragments/bare.yaml", "- sleep: 500ms\n")
    write(
        tmp_path,
        "v16/core/heartbeat.yaml",
        scenario_yaml(
            steps="  - include: _fragments/boot.yaml\n  - include: _fragments/bare.yaml\n"
            "  - send: Heartbeat"
        ),
    )

    (scenario,) = load_scenarios(tmp_path, "v16")

    assert scenario.steps == (
        Send("BootNotification", {"chargePointVendor": "V"}, Expect()),
        Sleep(0.5),
        Send("Heartbeat", {}, Expect()),
    )


def test_include_nested_fragment(tmp_path):
    write(tmp_path, "v16/_fragments/inner.yaml", "steps:\n  - send: Heartbeat\n")
    write(
        tmp_path,
        "v16/_fragments/outer.yaml",
        "steps:\n  - include: _fragments/inner.yaml\n  - sleep: 1\n",
    )
    write(tmp_path, "v16/core/a.yaml", scenario_yaml(steps="  - include: _fragments/outer.yaml"))

    (scenario,) = load_scenarios(tmp_path, "v16")

    assert scenario.steps == (Send("Heartbeat", {}, Expect()), Sleep(1.0))


def test_include_cycle_is_error(tmp_path):
    write(tmp_path, "v16/_fragments/a.yaml", "steps:\n  - include: _fragments/b.yaml\n")
    write(tmp_path, "v16/_fragments/b.yaml", "steps:\n  - include: _fragments/a.yaml\n")
    write(tmp_path, "v16/core/x.yaml", scenario_yaml(steps="  - include: _fragments/a.yaml"))

    with pytest.raises(ScenarioFileError, match="cycle") as err:
        load_scenarios(tmp_path, "v16")

    assert "_fragments" in str(err.value)


def test_include_missing_or_escaping_path_is_error(tmp_path):
    write(tmp_path, "v16/core/x.yaml", scenario_yaml(steps="  - include: _fragments/nope.yaml"))
    with pytest.raises(ScenarioFileError, match="nope.yaml"):
        load_scenarios(tmp_path, "v16")

    write(tmp_path, "secret.yaml", "steps:\n  - send: Heartbeat\n")
    write(tmp_path, "v16/core/x.yaml", scenario_yaml(steps="  - include: ../../secret.yaml"))
    with pytest.raises(ScenarioFileError, match="outside"):
        load_scenarios(tmp_path, "v16")


def test_unknown_step_key_reports_file_and_step_index(tmp_path):
    path = write(
        tmp_path,
        "v16/core/typo.yaml",
        scenario_yaml(steps="  - send: Heartbeat\n  - sned: Heartbeat"),
    )

    with pytest.raises(ScenarioFileError) as err:
        load_scenarios(tmp_path, "v16")

    assert err.value.path == path
    assert str(path) in str(err.value)
    assert "steps[1]" in str(err.value)
    assert "sned" in str(err.value)


def test_unknown_modifier_on_a_known_step_names_the_step(tmp_path):
    write(
        tmp_path,
        "v16/core/x.yaml",
        scenario_yaml(steps="  - send: Heartbeat\n    payload: {}\n    bogus: 1"),
    )
    with pytest.raises(ScenarioFileError, match=r"steps\[0\].*bogus"):
        load_scenarios(tmp_path, "v16")


def test_scenario_file_error_is_a_setup_error(tmp_path):
    assert issubclass(ScenarioFileError, SetupError)
    write(tmp_path, "v16/core/broken.yaml", "id: [unclosed\n")
    with pytest.raises(SetupError, match="broken.yaml"):
        load_scenarios(tmp_path, "v16")


def test_version_dir_mismatch_is_error(tmp_path):
    write(tmp_path, "v16/core/x.yaml", scenario_yaml("v201.core.heartbeat"))
    with pytest.raises(ScenarioFileError, match="v16"):
        load_scenarios(tmp_path, "v16")

    write(tmp_path, "v16/core/x.yaml", scenario_yaml("v16.core.heartbeat", ocpp="2.0.1"))
    with pytest.raises(ScenarioFileError, match="ocpp"):
        load_scenarios(tmp_path, "v16")


def test_duplicate_id_is_error(tmp_path):
    first = write(tmp_path, "v16/core/a.yaml", scenario_yaml("v16.core.heartbeat"))
    second = write(tmp_path, "v16/core/b.yaml", scenario_yaml("v16.core.heartbeat"))

    with pytest.raises(ScenarioFileError, match="duplicate") as err:
        load_scenarios(tmp_path, "v16")

    assert str(first) in str(err.value) and str(second) in str(err.value)


def test_fragments_not_loaded(tmp_path):
    # A fragment is not a scenario: it has no id and must not be validated as one.
    write(tmp_path, "v16/_fragments/boot.yaml", "steps:\n  - send: BootNotification\n")
    write(tmp_path, "v16/core/heartbeat.yaml", scenario_yaml())
    assert [s.id for s in load_scenarios(tmp_path, "v16")] == ["v16.core.heartbeat"]


def test_missing_spec_refs_is_error(tmp_path):
    write(tmp_path, "v16/core/x.yaml", scenario_yaml(spec_refs=None))
    with pytest.raises(ScenarioFileError, match="spec_refs"):
        load_scenarios(tmp_path, "v16")

    write(tmp_path, "v16/core/x.yaml", scenario_yaml(spec_refs="[]"))
    with pytest.raises(ScenarioFileError, match="spec_refs"):
        load_scenarios(tmp_path, "v16")


@pytest.mark.parametrize(
    "bad_id", ["heartbeat", "v16.heartbeat", "v16.Core.Heartbeat", "v16.core.heart beat"]
)
def test_bad_id_form_is_error(tmp_path, bad_id):
    write(tmp_path, "v16/core/x.yaml", scenario_yaml(f'"{bad_id}"'))
    with pytest.raises(ScenarioFileError, match="id"):
        load_scenarios(tmp_path, "v16")


def test_needs_derived_from_steps(tmp_path):
    write(tmp_path, "v16/core/plain.yaml", scenario_yaml("v16.core.plain"))
    write(
        tmp_path,
        "v16/core/raw.yaml",
        scenario_yaml("v16.core.raw", steps="  - send_raw: 'not json'"),
    )
    write(
        tmp_path,
        "v16/core/reply.yaml",
        scenario_yaml(
            "v16.core.reply",
            steps="  - set_reply: Reset\n    reply: {status: Accepted}\n"
            "  - await: Reset\n    within: 5s",
        ),
    )
    write(
        tmp_path,
        "v16/core/drop.yaml",
        scenario_yaml("v16.core.drop", steps="  - disconnect: true"),
    )
    write(
        tmp_path,
        "v16/core/back.yaml",
        scenario_yaml("v16.core.back", steps="  - reconnect: true"),
    )
    write(
        tmp_path,
        "v16/core/hook.yaml",
        scenario_yaml("v16.core.hook", steps="  - trigger: remote_start"),
    )
    write(
        tmp_path,
        "v16/_fragments/drop.yaml",
        "steps:\n  - disconnect: true\n",
    )
    write(
        tmp_path,
        "v16/core/viainclude.yaml",
        scenario_yaml("v16.core.viainclude", steps="  - include: _fragments/drop.yaml"),
    )

    needs = {s.id.split(".")[-1]: s.needs for s in load_scenarios(tmp_path, "v16")}

    base = frozenset({"send", "frames"})
    assert needs["plain"] == base
    assert needs["raw"] == base | {"send_raw"}
    assert needs["reply"] == base | {"set_reply"}
    assert needs["drop"] == base | {"disconnect"}
    assert needs["back"] == base | {"disconnect"}
    assert needs["hook"] == base
    assert needs["viainclude"] == base | {"disconnect"}


def test_every_step_kind_is_parsed(tmp_path):
    steps = dedent(
        """\
          - send: BootNotification
            payload: {a: 1}
            setup: true
            expect: {within: 2.5s, match: {status: Accepted}}
          - send: Heartbeat
            expect: {call_error: NotImplemented}
          - send_raw: "[2, 'x', 'Nope', {}]"
            expect:
              call_error: [NotImplemented, GenericError]
              close_is_warn: true
              no_answer_is_warn: true
              within: 1500ms
          - set_reply: Reset
            call_error: NotSupported
          - set_reply: GetLog
          - set_reply: ClearCache
            reply: {status: Accepted}
          - await: Reset
            within: 3
            match: {type: Hard}
          - capture: {interval: "$.interval"}
          - sleep: 2s
          - disconnect: true
          - reconnect: true
          - trigger: remote_start
        """
    )
    write(tmp_path, "v16/core/all.yaml", scenario_yaml("v16.core.all", steps=steps.rstrip()))

    (scenario,) = load_scenarios(tmp_path, "v16")

    assert scenario.steps == (
        Send("BootNotification", {"a": 1}, Expect(2.5, {"status": "Accepted"}), True),
        Send("Heartbeat", {}, Expect(call_error=("NotImplemented",))),
        SendRaw(
            "[2, 'x', 'Nope', {}]",
            Expect(1.5, None, ("NotImplemented", "GenericError"), True, True),
        ),
        SetReply("Reset", None, "NotSupported"),
        SetReply("GetLog", None, None),
        SetReply("ClearCache", {"status": "Accepted"}, None),
        Await("Reset", 3.0, {"type": "Hard"}),
        Capture({"interval": "$.interval"}),
        Sleep(2.0),
        Disconnect(),
        Reconnect(),
        Trigger("remote_start"),
    )


def test_no_answer_is_ok_is_parsed_and_must_be_a_boolean(tmp_path):
    ok = "  - send_raw: '[3, \"x\", {}]'\n    expect: {within: 2s, no_answer_is_ok: true}"
    write(tmp_path, "v16/core/ok.yaml", scenario_yaml("v16.core.ok", steps=ok))
    (scenario,) = load_scenarios(tmp_path, "v16")
    assert scenario.steps[0].expect.no_answer_is_ok is True
    assert scenario.steps[0].expect.no_answer_is_warn is False

    bad = "  - send_raw: x\n    expect: {no_answer_is_ok: sometimes}"
    write(tmp_path, "v16/core/ok.yaml", scenario_yaml("v16.core.ok", steps=bad))
    with pytest.raises(ScenarioFileError, match=r"steps\[0\]"):
        load_scenarios(tmp_path, "v16")


@pytest.mark.parametrize(
    "steps",
    [
        "  - set_reply: Reset\n    reply: {}\n    call_error: NotSupported",
        "  - await: Reset",
        "  - disconnect: false",
        "  - sleep: soon",
        "  - send: Heartbeat\n    expect: {within: fast}",
        "  - capture: {}",
        "  - send: Heartbeat\n    sleep: 1s",
    ],
)
def test_invalid_step_shapes_are_errors(tmp_path, steps):
    write(tmp_path, "v16/core/x.yaml", scenario_yaml(steps=steps))
    with pytest.raises(ScenarioFileError, match=r"steps\[0\]"):
        load_scenarios(tmp_path, "v16")


def test_top_level_problems_are_reported_with_the_file(tmp_path):
    path = write(tmp_path, "v16/core/x.yaml", "- just\n- a list\n")
    with pytest.raises(ScenarioFileError) as err:
        load_scenarios(tmp_path, "v16")
    assert str(path) in str(err.value)

    write(tmp_path, "v16/core/x.yaml", scenario_yaml(extra="colour: blue"))
    with pytest.raises(ScenarioFileError, match="colour"):
        load_scenarios(tmp_path, "v16")

    write(tmp_path, "v16/core/x.yaml", scenario_yaml(steps="  []"))
    with pytest.raises(ScenarioFileError, match="steps"):
        load_scenarios(tmp_path, "v16")


def test_unknown_version_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="v17"):
        load_scenarios(tmp_path, "v17")


def load_one(tmp_path, steps: str):
    write(tmp_path, "v16/core/x.yaml", scenario_yaml("v16.core.x", steps=steps))
    return load_scenarios(tmp_path, "v16")


def test_any_of_in_a_send_match_and_an_await_match_loads(tmp_path):
    steps = dedent(
        """\
          - send: Authorize
            expect:
              match:
                idTagInfo:
                  status: {$any_of: [Invalid, Blocked]}
          - await: Reset
            within: 5s
            match:
              items:
                - {$any_of: [{a: 1}, {b: 2}]}
        """
    ).rstrip("\n")
    send, wait = load_one(tmp_path, steps)[0].steps
    assert send.expect.match == {"idTagInfo": {"status": {"$any_of": ["Invalid", "Blocked"]}}}
    assert wait.match == {"items": [{"$any_of": [{"a": 1}, {"b": 2}]}]}


@pytest.mark.parametrize(
    ("alternatives", "needle"),
    [
        ("{$any_of: Invalid}", "non-empty list"),
        ("{$any_of: []}", "non-empty list"),
        ("{$any_of: [Invalid], other: 1}", "no other keys"),
    ],
)
@pytest.mark.parametrize("place", ["send", "await", "nested_object", "nested_list"])
def test_bad_any_of_is_a_scenario_error_naming_the_step(tmp_path, alternatives, needle, place):
    head = "  - send: Authorize\n    expect:\n      match:\n"
    wait = "  - await: Reset\n    within: 5s\n    match:\n"
    bad = {
        "send": f"{head}        s: {alternatives}",
        "await": f"{wait}      s: {alternatives}",
        "nested_object": f"{head}        a: {{b: {{c: {alternatives}}}}}",
        "nested_list": f"{wait}      l:\n        - {alternatives}",
    }[place]
    steps = f"  - send: Heartbeat\n{bad}"
    with pytest.raises(ScenarioFileError) as info:
        load_one(tmp_path, steps)
    assert "steps[1]" in info.value.message and "$any_of" in info.value.message
    assert needle in info.value.message


def test_presence_and_time_operators_load_also_inside_any_of(tmp_path):
    match = "{a: {$empty: true}, b: {$not_empty: true}, c: {$any_of: [{$future: true}, x]}}"
    steps = f"  - send: Heartbeat\n    expect:\n      match: {match}"
    (send,) = load_one(tmp_path, steps)[0].steps
    assert send.expect.match["c"] == {"$any_of": [{"$future": True}, "x"]}


@pytest.mark.parametrize("operator", ["$empty", "$not_empty", "$future"])
@pytest.mark.parametrize(
    ("template", "needle"),
    [
        ("{{{op}: false}}", "must be true"),
        ("{{{op}: 1}}", "must be true"),
        ("{{{op}: true, x: 1}}", "no other keys"),
        ("{{$any_of: [{{{op}: false}}]}}", "must be true"),
    ],
)
def test_a_bad_operator_is_a_scenario_error_naming_it(tmp_path, operator, template, needle):
    value = template.format(op=operator)
    steps = f"  - send: Heartbeat\n    expect:\n      match:\n        s: {value}"
    with pytest.raises(ScenarioFileError) as info:
        load_one(tmp_path, steps)
    assert "steps[0]" in info.value.message
    assert operator in info.value.message and needle in info.value.message


def test_a_key_that_merely_starts_with_a_dollar_is_not_checked(tmp_path):
    steps = "  - send: Heartbeat\n    expect:\n      match:\n        $other: 1"
    assert load_one(tmp_path, steps)


def test_an_unreadable_file_is_reported_with_the_system_reason(tmp_path, monkeypatch):
    from ocpp_test_suite.loader import _read_yaml

    folder = tmp_path / "dir.yaml"
    folder.mkdir()
    with pytest.raises(ScenarioFileError) as info:
        _read_yaml(folder)
    assert "cannot read file: Is a directory" in str(info.value)

    def refuse(self, *args, **kwargs):
        raise OSError("disk went away")

    monkeypatch.setattr(Path, "read_text", refuse)
    with pytest.raises(ScenarioFileError) as info:
        _read_yaml(tmp_path / "x.yaml")
    assert "cannot read file: disk went away" in str(info.value)


def test_a_scenario_file_ending_in_yml_is_loaded_like_one_ending_in_yaml(tmp_path):
    write(tmp_path, "v16/core/a.yaml", scenario_yaml("v16.core.a"))
    write(tmp_path, "v16/core/b.yml", scenario_yaml("v16.core.b"))
    assert [s.id for s in load_scenarios(tmp_path, "v16")] == ["v16.core.a", "v16.core.b"]


def test_a_yml_fragment_folder_is_still_skipped(tmp_path):
    write(tmp_path, "v16/_fragments/boot.yml", "- send: Heartbeat\n")
    write(tmp_path, "v16/core/a.yaml", scenario_yaml("v16.core.a"))
    assert [s.id for s in load_scenarios(tmp_path, "v16")] == ["v16.core.a"]


@pytest.mark.parametrize(
    ("line", "expected"),
    [("", False), ("    resend_while_pending: true\n", True),
     ("    resend_while_pending: false\n", False)],
)  # fmt: skip
def test_resend_while_pending_is_read_from_a_boot_step(tmp_path, line, expected):
    write(tmp_path, "v16/core/a.yaml", scenario_yaml(steps="  - send: BootNotification\n" + line))
    assert load_scenarios(tmp_path, "v16")[0].steps[0].resend_while_pending is expected


@pytest.mark.parametrize(
    ("step", "problem"),
    [
        ("  - send: Heartbeat\n    resend_while_pending: true\n", "only for BootNotification"),
        ("  - send: Heartbeat\n    resend_while_pending: false\n", "only for BootNotification"),
        ("  - send: BootNotification\n    resend_while_pending: 1\n", "boolean"),
        ("  - sleep: 1s\n    resend_while_pending: true\n", "resend_while_pending"),
    ],
)
def test_resend_while_pending_elsewhere_or_not_boolean_is_a_scenario_error(tmp_path, step, problem):
    write(tmp_path, "v16/core/a.yaml", scenario_yaml(steps=step))
    with pytest.raises(ScenarioFileError, match=problem):
        load_scenarios(tmp_path, "v16")


def test_await_after_send_defaults_to_false_and_loads(tmp_path):
    steps = (
        "  - await: Reset\n    within: 1s\n"
        "  - await: Reset\n    within: 1s\n    after_send: true\n"
        "  - await: Reset\n    within: 1s\n    after_send: false"
    )
    write(tmp_path, "v16/core/a.yaml", scenario_yaml(steps=steps))
    (scenario,) = load_scenarios(tmp_path, "v16")
    assert [step.after_send for step in scenario.steps] == [False, True, False]


@pytest.mark.parametrize("value", ['"yes"', "1", "null"])
def test_after_send_must_be_a_boolean(tmp_path, value):
    steps = f"  - await: Reset\n    within: 1s\n    after_send: {value}"
    write(tmp_path, "v16/core/a.yaml", scenario_yaml(steps=steps))
    with pytest.raises(ScenarioFileError) as info:
        load_scenarios(tmp_path, "v16")
    assert "steps[0] (await)" in info.value.message and "after_send" in info.value.message


@pytest.mark.parametrize("name", ["features.ev_schedule", "features.", "features.total_cost.x"])
def test_requires_rejects_an_unknown_feature_and_lists_the_known_ones(tmp_path, name):
    path = write(tmp_path, "v16/a.yaml", scenario_yaml(extra=f'requires: ["{name}"]'))
    with pytest.raises(ScenarioFileError) as info:
        load_scenarios(tmp_path, "v16")
    assert info.value.path == path
    assert name in info.value.message
    for known in FEATURES:
        assert known in info.value.message


def test_requires_accepts_every_known_feature_and_any_other_name(tmp_path):
    names = [f"features.{name}" for name in FEATURES]
    names += ["features", "hooks.no_such_hook", "id_tokens.nobody"]
    listed = ", ".join(f'"{name}"' for name in names)
    write(tmp_path, "v16/a.yaml", scenario_yaml(extra=f"requires: [{listed}]"))
    (scenario,) = load_scenarios(tmp_path, "v16")
    assert scenario.requires == tuple(names)


def test_the_ignore_case_operator_loads_with_a_string_or_a_placeholder(tmp_path):
    match = '{a: {$ignore_case: abc}, b: {$any_of: [{$ignore_case: "{{x}}"}, y]}}'
    steps = f"  - send: Heartbeat\n    expect:\n      match: {match}"
    (send,) = load_one(tmp_path, steps)[0].steps
    assert send.expect.match["a"] == {"$ignore_case": "abc"}
    assert send.expect.match["b"]["$any_of"][0] == {"$ignore_case": "{{x}}"}


@pytest.mark.parametrize(
    ("value", "needle"),
    [
        ("{$ignore_case: true}", "must be a string"),
        ("{$ignore_case: 5}", "must be a string"),
        ("{$ignore_case: [a]}", "must be a string"),
        ("{$ignore_case: a, x: 1}", "no other keys"),
        ("{$any_of: [{$ignore_case: 5}]}", "must be a string"),
    ],
)
def test_a_bad_ignore_case_is_a_scenario_error_naming_it(tmp_path, value, needle):
    steps = f"  - send: Heartbeat\n    expect:\n      match:\n        s: {value}"
    with pytest.raises(ScenarioFileError) as info:
        load_one(tmp_path, steps)
    assert "steps[0]" in info.value.message
    assert "$ignore_case" in info.value.message and needle in info.value.message
