"""The scenarios shipped inside the package: they load, stay unique and cite known refs."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from ocpp_test_suite.loader import FRAGMENTS_DIR, load_scenarios
from ocpp_test_suite.model import Await, Send, SendRaw, SetReply, Trigger
from ocpp_test_suite.runner import packaged_root
from ocpp_test_suite.schemas import known_actions

REPO = Path(__file__).resolve().parents[1]

V16_IDS = {
    "v16.connection.reconnect_reboot",
    "v16.core.authorize_invalid",
    "v16.core.authorize_valid",
    "v16.core.boot_accepted",
    "v16.core.change_configuration",
    "v16.core.get_configuration",
    "v16.core.heartbeat",
    "v16.core.remote_start",
    "v16.core.remote_stop",
    "v16.core.reset_hard",
    "v16.core.reset_soft",
    "v16.core.status_notification",
    "v16.core.transaction_full",
    "v16.remote_trigger.trigger_status_notification",
    "v16.rpc.malformed_frame",
    "v16.rpc.unknown_action",
}

#: The hook names the profile documents for OCPP 1.6 (keys of ``hooks:`` in ocpp-test.yaml).
V16_HOOKS = {
    "remote_start",
    "remote_stop",
    "reset_soft",
    "reset_hard",
    "get_configuration",
    "change_configuration",
    "trigger_status_notification",
}

PROFILE_KEYS = {"id_token.valid", "id_token.invalid"} | {f"hooks.{name}" for name in V16_HOOKS}

REF = re.compile(r"^(1\.6|1\.6J):\d+(\.\d+)*$")
FORBIDDEN_WORDS = re.compile(r"certified|complian|official|simitnow", re.IGNORECASE)


@pytest.fixture(scope="module")
def v16():
    return load_scenarios(packaged_root(), "v16")


def covered_refs() -> set[str]:
    doc = yaml.safe_load((REPO / "coverage" / "v16.yaml").read_text(encoding="utf-8"))
    return set(doc["requirements"])


def test_there_are_exactly_the_sixteen_v16_scenarios(v16):
    ids = [s.id for s in v16]
    assert len(ids) == len(set(ids)) == 16
    assert set(ids) == V16_IDS


def test_each_id_matches_the_file_path(v16):
    root = packaged_root() / "v16"
    for s in v16:
        relative = s.source.relative_to(root).with_suffix("")
        assert s.id == "v16." + ".".join(relative.parts), s.source


def test_every_cited_ref_is_in_the_coverage_file(v16):
    covered = covered_refs()
    cited = {ref for s in v16 for ref in s.spec_refs}
    assert cited, "no scenario cites a requirement"
    assert cited <= covered, sorted(cited - covered)


def test_every_covered_ref_is_cited_by_a_scenario(v16):
    cited = {ref for s in v16 for ref in s.spec_refs}
    assert covered_refs() <= cited, sorted(covered_refs() - cited)


def test_refs_have_the_edition_and_section_form(v16):
    for s in v16:
        for ref in s.spec_refs:
            assert REF.match(ref), (s.id, ref)


def test_requires_and_hooks_use_documented_names(v16):
    for s in v16:
        assert set(s.requires) <= PROFILE_KEYS, (s.id, s.requires)
        for step in s.steps:
            if isinstance(step, Trigger):
                assert step.hook in V16_HOOKS, (s.id, step.hook)
                assert f"hooks.{step.hook}" in s.requires, (s.id, step.hook)


def test_every_hook_scenario_sets_a_reply_triggers_then_awaits(v16):
    for s in v16:
        kinds = [type(step) for step in s.steps]
        if Trigger not in kinds:
            continue
        index = kinds.index(Trigger)
        assert SetReply in kinds[:index], f"{s.id}: set_reply must come before the trigger"
        assert Await in kinds[index + 1 :], f"{s.id}: the trigger must be followed by an await"


def test_actions_are_known_ocpp_16_actions_except_the_deliberate_unknown_one(v16):
    known = known_actions("1.6")
    for s in v16:
        for step in s.steps:
            if isinstance(step, Send | SetReply | Await):
                assert step.action in known, (s.id, step.action)


def test_summaries_are_one_sentence_and_free_of_forbidden_words(v16):
    for s in v16:
        assert s.summary.strip().count(". ") == 0, (s.id, s.summary)
        assert not FORBIDDEN_WORDS.search(f"{s.title} {s.summary}"), s.id


def test_negative_rpc_scenarios_use_raw_frames(v16):
    by_id = {s.id: s for s in v16}
    for name in ("unknown_action", "malformed_frame"):
        steps = by_id[f"v16.rpc.{name}"].steps
        assert any(isinstance(step, SendRaw) for step in steps), name


def test_the_boot_fragment_exists_and_is_not_a_scenario(v16):
    fragment = packaged_root() / "v16" / FRAGMENTS_DIR / "boot.yaml"
    assert fragment.is_file()
    assert all(FRAGMENTS_DIR not in s.source.parts for s in v16)


def test_malformed_frame_accepts_only_payload_error_codes(v16):
    scenario = next(s for s in v16 if s.id == "v16.rpc.malformed_frame")
    raw = next(step for step in scenario.steps if isinstance(step, SendRaw))
    accepted = set(raw.expect.call_error)
    assert {"FormationViolation", "FormatViolation", "ProtocolError", "GenericError"} <= accepted
    assert not accepted & {"NotImplemented", "NotSupported", "InternalError", "SecurityError"}


def test_unknown_action_accepts_only_not_implemented(v16):
    scenario = next(s for s in v16 if s.id == "v16.rpc.unknown_action")
    raw = next(step for step in scenario.steps if isinstance(step, SendRaw))
    assert raw.expect.call_error == ("NotImplemented",)
    assert raw.expect.close_is_warn and not raw.expect.no_answer_is_warn


def test_remote_start_does_not_pin_the_identifier(v16):
    scenario = next(s for s in v16 if s.id == "v16.core.remote_start")
    await_step = next(step for step in scenario.steps if isinstance(step, Await))
    assert await_step.match is None
