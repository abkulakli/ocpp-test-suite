"""The OCPP 2.1 scenarios shipped inside the package.

OCPP 2.1 keeps the behavior the 2.0.1 scenarios check, so the 2.1 set is the 2.0.1 set with its
own ids and its own schemas. These tests pin that relation: any other difference is a deliberate
change and has to be named here.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from test_packaged_scenarios import (
    DEFAULT_REPLY_SCENARIOS,
    FORBIDDEN_WORDS,
    ONLY_IN_V201,
    STATION_SIDE_REFS,
    V201_HOOKS,
    V201_IDS,
    WIRE_ONLY_V201,
    by_id,
)

from ocpp_test_suite.loader import FRAGMENTS_DIR, load_scenarios
from ocpp_test_suite.model import Await, Send, SendRaw, SetReply, Trigger
from ocpp_test_suite.runner import packaged_root
from ocpp_test_suite.schemas import known_actions, validate

REPO = Path(__file__).resolve().parents[1]
V21_IDS = {"v21." + i.removeprefix("v201.") for i in V201_IDS - ONLY_IN_V201}
#: A use case id, one of its requirements, a generic requirement or an OCPP-J section.
REF_V21 = re.compile(r"^([A-S]\d{2}(\.FR\.\d{2})?|FR\.\d{2}|OCPP-J:\d+(\.\d+)*)$")


@pytest.fixture(scope="module")
def v21():
    return load_scenarios(packaged_root(), "v21")


@pytest.fixture(scope="module")
def v201():
    return load_scenarios(packaged_root(), "v201")


def test_the_packaged_v21_scenarios_are_the_v201_ones_under_the_v21_prefix(v21):
    ids = [s.id for s in v21]
    assert len(ids) == len(set(ids)) == 35
    assert set(ids) == V21_IDS
    assert all(s.ocpp == "2.1" for s in v21)


def test_v21_each_id_matches_the_file_path(v21):
    root = packaged_root() / "v21"
    for s in v21:
        relative = s.source.relative_to(root).with_suffix("")
        assert s.id == "v21." + ".".join(relative.parts), s.source


def test_v21_scenarios_check_what_their_v201_twin_checks(v21, v201):
    for s in v21:
        twin = by_id(v201, "v201." + s.id.removeprefix("v21."))
        assert (s.title, s.summary, s.tags, s.requires) == (
            twin.title,
            twin.summary,
            twin.tags,
            twin.requires,
        ), s.id
        assert s.spec_refs == twin.spec_refs, s.id
        assert s.steps == twin.steps, s.id


def test_v21_every_cited_ref_is_in_the_coverage_file(v21):
    doc = yaml.safe_load((REPO / "coverage" / "v21.yaml").read_text(encoding="utf-8"))
    cited = {ref for s in v21 for ref in s.spec_refs}
    assert cited and cited <= set(doc["requirements"]), sorted(cited - set(doc["requirements"]))


def test_v21_refs_have_the_use_case_form(v21):
    for s in v21:
        for ref in s.spec_refs:
            assert REF_V21.match(ref), (s.id, ref)


def test_v21_requires_and_hooks_use_the_documented_names(v21):
    keys = {"id_token.valid", "id_token.invalid"} | {f"hooks.{n}" for n in V201_HOOKS}
    for s in v21:
        assert set(s.requires) <= keys, (s.id, s.requires)
        for step in s.steps:
            if isinstance(step, Trigger):
                assert step.hook in V201_HOOKS, (s.id, step.hook)
                assert f"hooks.{step.hook}" in s.requires, (s.id, step.hook)
    used = {step.hook for s in v21 for step in s.steps if isinstance(step, Trigger)}
    assert used == V201_HOOKS


def test_v21_hook_scenarios_set_a_reply_trigger_then_await(v21):
    for s in v21:
        kinds = [type(step) for step in s.steps]
        if Trigger not in kinds:
            continue
        index = kinds.index(Trigger)
        assert Await in kinds[index + 1 :], f"{s.id}: the trigger must be followed by an await"
        if "v201." + s.id.removeprefix("v21.") in DEFAULT_REPLY_SCENARIOS:
            assert SetReply not in kinds, s.id
        else:
            assert SetReply in kinds[:index], f"{s.id}: set_reply must come before the trigger"


def test_v21_actions_are_known_ocpp_21_actions(v21):
    known = known_actions("2.1")
    for s in v21:
        for step in s.steps:
            if isinstance(step, Send | SetReply | Await):
                assert step.action in known, (s.id, step.action)


def test_v21_every_sent_payload_passes_the_2_1_request_schema(v21):
    """Every payload a scenario sends is checked as the station would send it, but only the
    placeholder-free part can be: placeholders are replaced by plausible values."""
    values = {
        "{{now}}": "2026-01-01T00:00:00.000Z",
        "{{uuid}}": "8d1c7a0e-0000-4000-8000-000000000001",
        "{{station.vendor}}": "V",
        "{{station.model}}": "M",
        "{{station.serial}}": "S",
        "{{id_token.valid}}": "A1B2C3D4",
        "{{id_token.invalid}}": "0BADF00D",
        "{{profile.id_token_type}}": "ISO14443",
        "{{transaction_id}}": "tx-1",
        # Captured from the CSMS's own request.
        "{{remote_token}}": {"idToken": "A1B2C3D4", "type": "ISO14443"},
    }
    numbers = {
        "{{profile.evse_id}}": 1,
        "{{profile.connector_id}}": 1,
        "{{log_request}}": 1,
        "{{remote_start_id}}": 1,
    }

    def fill(node):
        if isinstance(node, dict):
            return {k: fill(v) for k, v in node.items()}
        if isinstance(node, list):
            return [fill(v) for v in node]
        if isinstance(node, str):
            return numbers[node] if node in numbers else values.get(node, node)
        return node

    checked = 0
    for s in v21:
        for step in s.steps:
            if isinstance(step, Send):
                payload = fill(step.payload)
                assert validate("2.1", step.action, "request", payload) == [], (s.id, step.action)
                checked += 1
    assert checked >= 40


def test_v21_summaries_are_one_sentence_and_free_of_forbidden_words(v21):
    for s in v21:
        assert s.summary.strip().count(". ") == 0, (s.id, s.summary)
        assert not FORBIDDEN_WORDS.search(f"{s.title} {s.summary}"), s.id


def test_v21_wire_only_scenarios_need_nothing_from_the_profile(v21):
    for s in v21:
        name = s.id.rsplit(".", 1)[1]
        has_trigger = any(isinstance(step, Trigger) for step in s.steps)
        assert (name in WIRE_ONLY_V201) == (not s.requires and not has_trigger), s.id


def test_v21_has_its_own_boot_fragment_and_scenarios_do_not_include_themselves(v21, v201):
    fragment = packaged_root() / "v21" / FRAGMENTS_DIR / "boot.yaml"
    assert fragment.is_file()
    assert fragment.read_text(encoding="utf-8") == (
        packaged_root() / "v201" / FRAGMENTS_DIR / "boot.yaml"
    ).read_text(encoding="utf-8")
    assert all(FRAGMENTS_DIR not in s.source.parts for s in v21)


def test_v21_negative_rpc_scenarios_use_raw_frames(v21):
    for name in (
        "unknown_action",
        "malformed_frame",
        "unknown_message_type",
        "unsolicited_call_result",
    ):
        assert any(isinstance(step, SendRaw) for step in by_id(v21, f"v21.rpc.{name}").steps)


def test_an_unknown_message_type_may_be_refused_with_the_code_2_0_1_and_2_1_define_for_it(
    v21, v201
):
    # OCPP-J 4.3 lists MessageTypeNotSupported in both versions; 1.6 does not have it.
    v16 = load_scenarios(packaged_root(), "v16")
    accepted = {
        version: next(
            s.expect.call_error
            for s in by_id(scenarios, f"{version}.rpc.unknown_message_type").steps
            if isinstance(s, SendRaw)
        )
        for version, scenarios in (("v16", v16), ("v201", v201), ("v21", v21))
    }
    assert "MessageTypeNotSupported" in accepted["v201"]
    assert "MessageTypeNotSupported" in accepted["v21"]
    assert "MessageTypeNotSupported" not in accepted["v16"]
    for version, scenarios in (("v201", v201), ("v21", v21)):  # the type table and the error codes
        refs = by_id(scenarios, f"{version}.rpc.unknown_message_type").spec_refs
        assert {"OCPP-J:4.1.3", "OCPP-J:4.3"} <= set(refs)


def test_v21_unknown_action_accepts_only_not_implemented(v21):
    raw = next(s for s in by_id(v21, "v21.rpc.unknown_action").steps if isinstance(s, SendRaw))
    assert raw.expect.call_error == ("NotImplemented",)


def test_no_v21_scenario_cites_a_requirement_that_binds_only_the_station(v21):
    cited = {ref for scenario in v21 for ref in scenario.spec_refs}
    assert not cited & set(STATION_SIDE_REFS)
    assert {"B01", "B12", "G01"} <= cited
