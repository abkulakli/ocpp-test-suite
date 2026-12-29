"""The OCPP 2.1 scenarios shipped inside the package.

OCPP 2.1 keeps the behavior the 2.0.1 scenarios check, so the 2.1 set is the 2.0.1 set with its
own ids and its own schemas. Most scenarios are one file in v201/ that says ``also: ["2.1"]``;
the ones in ``OWN_FILE_V21`` differ and have a file of their own. These tests pin that relation:
any other difference is a deliberate change and has to be named here.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from test_packaged_scenarios import (
    DEFAULT_REPLY_SCENARIOS,
    FORBIDDEN_WORDS,
    PROFILE_KEYS_V201,
    STATION_SIDE_REFS,
    V21_ONLY_HOOKS,
    V21_ONLY_PROFILE_KEYS,
    V201_HOOKS,
    V201_IDS,
    WIRE_ONLY_V201,
    by_id,
)

from ocpp_test_suite.loader import FRAGMENTS_DIR, load_scenarios
from ocpp_test_suite.model import Await, Send, SendRaw, SetReply, Trigger
from ocpp_test_suite.profile import Profile
from ocpp_test_suite.runner import packaged_root
from ocpp_test_suite.schemas import known_actions

REPO = Path(__file__).resolve().parents[1]
#: The scenarios 2.0.1 has no twin of: what is new in 2.1.
V21_ONLY_IDS = {
    "v21.provisioning.network_profile_by_variables",
    "v21.provisioning.reset_and_resume",
    "v21.transactions.limits",
    "v21.transactions.resumed",
    "v21.remote_control.trigger_custom",
    "v21.diagnostics.data_collector_log",
    "v21.tariff.default_set",
    "v21.tariff.default_refused",
    "v21.tariff.default_cleared",
    "v21.tariff.transaction_changed",
    "v21.tariff.change_refused",
    "v21.tariff.cost_details",
    "v21.payment.vat_number",
    "v21.payment.settled",
    "v21.payment.cancelled",
    "v21.payment.not_settled",
    "v21.payment.central_cost",
    "v21.payment.web_payment",
    "v21.authorization.no_credit",
    "v21.smart_charging.offline_duration",
    "v21.smart_charging.limit_at_soc",
    "v21.smart_charging.randomized_delay",
    "v21.smart_charging.priority_profile",
    "v21.smart_charging.priority_requested",
    "v21.certificates.install_oem_root",
    "v21.monitoring.target_delta",
    "v21.monitoring.event_stream_opened",
    "v21.monitoring.event_stream_refused",
    "v21.monitoring.event_streams",
    "v21.display.driver_language",
    "v21.v2x.central_push",
    "v21.v2x.external_setpoint",
    "v21.v2x.external_limit",
    "v21.v2x.idle",
    "v21.v2x.load_balancing",
    "v21.v2x.central_schedule",
    "v21.v2x.frequency_push",
    "v21.v2x.frequency_signal",
    "v21.v2x.frequency_local",
    "v21.der.control_set",
    "v21.der.event",
    "v21.battery_swap.refused",
    "v21.battery_swap.completed",
}
V21_IDS = {"v21." + i.removeprefix("v201.") for i in V201_IDS} | V21_ONLY_IDS
#: The 2.1-only scenarios that need nothing from a profile, and those that leave the reply of the
#: station to the simulator.
WIRE_ONLY_V21 = {"limits", "resumed", "cost_details"}
DEFAULT_REPLY_V21 = {"v21.provisioning.network_profile_by_variables"}

_MONITORS = "2.1 requires eventNotificationType on every monitor the station reports"
_PROFILE = "2.1 makes ocppVersion optional and ignores it"
#: The scenarios with a file of their own in v21/, and why.
OWN_FILE_V21 = {
    "v21.monitoring.report_all": _MONITORS,
    "v21.monitoring.report_by_criteria": _MONITORS,
    "v21.monitoring.report_by_variable": _MONITORS,
    "v21.monitoring.report_by_both": _MONITORS,
    "v21.provisioning.network_profile": _PROFILE,
    "v21.provisioning.network_profile_failed": _PROFILE,
    "v21.certificates.list_all": "2.1 adds a sixth certificate type, OEMRootCertificate",
    "v21.display.message_refused": "2.1 adds a fifth refusal, LanguageNotSupported",
}
#: A use case id, one of its requirements, a generic requirement or an OCPP-J section.
REF_V21 = re.compile(r"^([A-S]\d{2}(\.FR\.\d{2,3})?|FR\.\d{2,3}|OCPP-J:\d+(\.\d+)*)$")


@pytest.fixture(scope="module")
def v21():
    return load_scenarios(packaged_root(), "v21")


@pytest.fixture(scope="module")
def v201():
    return load_scenarios(packaged_root(), "v201")


def test_the_packaged_v21_scenarios_are_the_v201_ones_and_the_new_ones(v21):
    ids = [s.id for s in v21]
    assert len(ids) == len(set(ids)) == 261
    assert set(ids) == V21_IDS
    assert all(s.ocpp == "2.1" for s in v21)


def test_v21_each_id_matches_the_path_of_its_file(v21):
    for s in v21:
        root = packaged_root() / ("v21" if s.id in OWN_FILE_V21.keys() | V21_ONLY_IDS else "v201")
        assert s.source.is_relative_to(root), (s.id, s.source)
        relative = s.source.relative_to(root).with_suffix("")
        assert s.id == "v21." + ".".join(relative.parts), s.source


def test_the_files_under_v21_are_the_named_ones_and_no_fragment():
    root = packaged_root() / "v21"
    found = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    own = OWN_FILE_V21.keys() | V21_ONLY_IDS
    assert found == {i.removeprefix("v21.").replace(".", "/") + ".yaml" for i in own}
    assert len(OWN_FILE_V21) == 8


def as_in_2_1(scenario_id: str, step):
    """``step`` of the 2.0.1 twin with the one difference the own file of ``scenario_id`` has."""
    if scenario_id.startswith("v21.monitoring.") and isinstance(step, Send):
        if step.action != "NotifyMonitoringReport":
            return step
        monitor = [
            {**part, "variableMonitoring": [
                {**entry, "eventNotificationType": "PreconfiguredMonitor"}
                for entry in part["variableMonitoring"]
            ]}
            for part in step.payload["monitor"]
        ]
        return replace(step, payload={**step.payload, "monitor": monitor})
    if scenario_id.startswith("v21.provisioning.network_profile") and isinstance(step, Await):
        data = dict(step.match["connectionData"])
        assert data.pop("ocppVersion") == "OCPP20"
        return replace(step, match={**step.match, "connectionData": data})
    if scenario_id == "v21.certificates.list_all" and isinstance(step, Await):
        omitted, five = step.match["certificateType"]["$any_of"]
        any_of = {"$any_of": [omitted, [*five, "OEMRootCertificate"]]}
        return replace(step, match={**step.match, "certificateType": any_of})
    return step


def test_the_v21_refusals_are_the_v201_ones_and_one_more(v21, v201):
    own = by_id(v21, "v21.display.message_refused")
    twin = by_id(v201, "v201.display.message_refused")
    assert (own.tags, own.requires, own.spec_refs, own.needs) == (
        twin.tags,
        twin.requires,
        twin.spec_refs,
        twin.needs,
    )
    assert own.steps[: len(twin.steps)] == twin.steps
    added = own.steps[len(twin.steps) :]
    set_reply, *rest = added
    assert isinstance(set_reply, SetReply) and set_reply.reply == {"status": "LanguageNotSupported"}
    assert [type(step) for step in rest] == [Trigger, Await, Send]


@pytest.mark.parametrize(
    "scenario_id", sorted(set(OWN_FILE_V21) - {"v21.display.message_refused"})
)
def test_a_v21_file_checks_what_its_v201_twin_checks(v21, v201, scenario_id):
    own = by_id(v21, scenario_id)
    twin = by_id(v201, "v201." + scenario_id.removeprefix("v21."))
    assert (own.title, own.tags, own.requires, own.spec_refs, own.needs) == (
        twin.title,
        twin.tags,
        twin.requires,
        twin.spec_refs,
        twin.needs,
    )
    summary = twin.summary.replace("for an OCPP 2.0 connection", "for a connection")
    assert own.summary == summary
    expected = tuple(as_in_2_1(scenario_id, step) for step in twin.steps)
    assert expected != twin.steps, "a file without a difference belongs in v201/"
    assert own.steps == expected


def test_v21_every_cited_ref_is_in_the_coverage_file(v21):
    doc = yaml.safe_load((REPO / "coverage" / "v21.yaml").read_text(encoding="utf-8"))
    cited = {ref for s in v21 for ref in s.spec_refs}
    assert cited and cited <= set(doc["requirements"]), sorted(cited - set(doc["requirements"]))


def test_v21_refs_have_the_use_case_form(v21):
    for s in v21:
        for ref in s.spec_refs:
            assert REF_V21.match(ref), (s.id, ref)


def test_v21_requires_and_hooks_use_the_documented_names(v21):
    for s in v21:
        assert set(s.requires) <= PROFILE_KEYS_V201 | V21_ONLY_PROFILE_KEYS, (s.id, s.requires)
        for step in s.steps:
            if isinstance(step, Trigger):
                assert step.hook in V201_HOOKS | V21_ONLY_HOOKS, (s.id, step.hook)
                assert f"hooks.{step.hook}" in s.requires, (s.id, step.hook)
    used = {step.hook for s in v21 for step in s.steps if isinstance(step, Trigger)}
    assert used == V201_HOOKS | V21_ONLY_HOOKS


def test_v21_hook_scenarios_set_a_reply_trigger_then_await(v21):
    for s in v21:
        kinds = [type(step) for step in s.steps]
        if Trigger not in kinds:
            continue
        index = kinds.index(Trigger)
        assert Await in kinds[index + 1 :], f"{s.id}: the trigger must be followed by an await"
        twin = "v201." + s.id.removeprefix("v21.")
        if twin in DEFAULT_REPLY_SCENARIOS or s.id in DEFAULT_REPLY_V21:
            assert SetReply not in kinds, s.id
        else:
            assert SetReply in kinds[:index], f"{s.id}: set_reply must come before the trigger"


def test_v21_actions_are_known_ocpp_21_actions(v21):
    known = known_actions("2.1")
    for s in v21:
        for step in s.steps:
            if isinstance(step, Send | SetReply | Await):
                assert step.action in known, (s.id, step.action)


def test_v21_summaries_are_one_sentence_and_free_of_forbidden_words(v21):
    for s in v21:
        assert s.summary.strip().count(". ") == 0, (s.id, s.summary)
        assert not FORBIDDEN_WORDS.search(f"{s.title} {s.summary}"), s.id


def test_v21_wire_only_scenarios_need_nothing_from_the_profile(v21):
    for s in v21:
        name = s.id.rsplit(".", 1)[1]
        has_trigger = any(isinstance(step, Trigger) for step in s.steps)
        wire = WIRE_ONLY_V21 if s.id in V21_ONLY_IDS else WIRE_ONLY_V201
        assert (name in wire) == (not s.requires and not has_trigger), s.id


def test_v21_scenarios_do_not_include_themselves(v21):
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


#: The operation modes of bidirectional power transfer.
V2X_MODES = (
    "CentralSetpoint", "ExternalSetpoint", "ExternalLimits", "CentralFrequency",
    "LocalFrequency", "LocalLoadBalancing", "Idle",
)


def test_every_awaited_charging_period_asks_for_a_limit(v21, v201):
    def periods(node):
        if isinstance(node, dict):
            yield from node.get("chargingSchedulePeriod", [])
            for value in node.values():
                yield from periods(value)
        elif isinstance(node, list):
            for value in node:
                yield from periods(value)

    for scenarios in (v21, v201):
        found = [
            (s.id, period)
            for s in scenarios
            for step in s.steps
            if isinstance(step, Await)
            for period in periods(step.match)
        ]
        assert found
        # A V2X mode has its own fields; every other period needs a limit.
        assert [
            i
            for i, p in found
            if p.get("operationMode") not in V2X_MODES and p.get("limit") != {"$not_empty": True}
        ] == []


#: The actions a 2.0.1 station starts; the CSMS starts every other one, and DataTransfer both sides.
STATION_ACTIONS = set(
    """Authorize BootNotification ClearedChargingLimit DataTransfer FirmwareStatusNotification
    Get15118EVCertificate GetCertificateStatus Heartbeat LogStatusNotification MeterValues
    NotifyChargingLimit NotifyCustomerInformation NotifyDisplayMessages NotifyEVChargingNeeds
    NotifyEVChargingSchedule NotifyEvent NotifyMonitoringReport NotifyReport
    PublishFirmwareStatusNotification ReportChargingProfiles ReservationStatusUpdate
    SecurityEventNotification SignCertificate StatusNotification TransactionEvent""".split()
)

_LIMIT = "chargingProfile.chargingSchedule[].chargingSchedulePeriod[].limit"
_ASKED = "the scenarios ask for it: test_every_awaited_charging_period_asks_for_a_limit"
#: Every field a CSMS message must have in 2.0.1 and may leave out in 2.1, with where that is
#: covered. A shared file is proved by its 2.0.1 rows only for what is not listed here.
DROPPED_IN_2_1 = {
    ("SetChargingProfileRequest", _LIMIT): _ASKED,
    ("RequestStartTransactionRequest", _LIMIT): _ASKED,
    ("SetNetworkProfileRequest", "connectionData.ocppVersion"): "own files in v21/: 2.1 ignores it",
}


def required_fields(version: str, message: str) -> set[str]:
    """The path of every field the bundled schema of ``message`` requires, however deep."""
    path = packaged_root().parent / "schemas" / version / f"{message}.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    found = set()

    def walk(node, prefix, seen):
        if "$ref" in node:
            name = node["$ref"].rsplit("/", 1)[1]
            if name not in seen:
                walk(schema["definitions"][name], prefix, seen | {name})
            return
        found.update(prefix + field for field in node.get("required", ()))
        for field, child in node.get("properties", {}).items():
            walk(child, f"{prefix}{field}.", seen)
        if "items" in node:
            walk(node["items"], prefix.removesuffix(".") + "[].", seen)

    walk(schema, "", frozenset())
    return found


def test_the_fields_2_1_no_longer_requires_of_a_csms_are_all_covered():
    both = known_actions("2.0.1") & known_actions("2.1")
    assert STATION_ACTIONS <= both
    sent = [f"{a}Request" for a in (both - STATION_ACTIONS) | {"DataTransfer"}]
    sent += [f"{a}Response" for a in STATION_ACTIONS]
    dropped = {
        (message, field)
        for message in sent
        for field in required_fields("v201", message) - required_fields("v21", message)
    }
    assert dropped == set(DROPPED_IN_2_1)


def test_the_2_1_only_profile_keys_are_documented_and_can_be_set():
    doc = (REPO / "docs" / "profile.md").read_text(encoding="utf-8")
    example = (REPO / "examples" / "ocpp-test.yaml").read_text(encoding="utf-8")
    features = ("payment_terminal", "der_control", "battery_swap")
    full = Profile(id_tokens={"no_credit": "TOKEN"}, features=features)
    for key, documented, written in (
        ("id_token.no_credit", "`id_tokens.no_credit`", "no_credit: "),
        ("features.payment_terminal", "`payment_terminal`", "payment_terminal"),
        ("features.der_control", "`der_control`", "der_control"),
        ("features.battery_swap", "`battery_swap`", "battery_swap"),
    ):
        assert full.has(key) and not Profile().has(key), key
        assert documented in doc and written in example, key
    for hook in V21_ONLY_HOOKS:
        assert f"`{hook}`" in doc and f"{hook}:" in example, hook
