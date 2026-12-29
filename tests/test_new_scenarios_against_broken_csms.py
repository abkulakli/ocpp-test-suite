"""Each wire scenario added after release 0.2 fails (or warns) on a CSMS that breaks its rule.

A scenario that cannot go red proves nothing, so every one of them runs here twice against the
fake adapter: against a correct CSMS (it passes) and against a CSMS broken in exactly the way
the scenario checks (it fails, or warns where the scenario says a warning is the right verdict).
The scenarios that wait for a CSMS-initiated call run with a hook that does nothing, so the CSMS
never calls and the awaited action is named in the failure.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import json
import shlex
import time
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner
from fake_adapter import NO_CREDIT_TOKEN, CsmsBehavior, FakeAdapter, _csms_call
from test_packaged_scenarios import PROVED_BY_2_0_1_ROWS, V201_TRANSACTION_FLOWS
from test_packaged_scenarios_v21 import OWN_FILE_V21, V21_ONLY_IDS

from ocpp_test_suite import adapters
from ocpp_test_suite.adapters import StationSpec
from ocpp_test_suite.cli import main
from ocpp_test_suite.executor import Timing, run_scenario
from ocpp_test_suite.loader import load_scenarios
from ocpp_test_suite.model import Await, SetReply, Sleep
from ocpp_test_suite.profile import Profile
from ocpp_test_suite.runner import packaged_root
from ocpp_test_suite.schemas import known_actions, validate
from ocpp_test_suite.templating import render

FAST = Timing(poll_interval=0.01, grace=0.3, boot_interval_bounds=(0.0, 0.05))
VALID = "VALID-TOKEN-1"
INVALID = "INVALID-TOKEN-1"
EXPIRED = "EXPIRED-TOKEN-1"
BLOCKED = "BLOCKED-TOKEN-1"
SIBLING = "SIBLING-TOKEN-1"
MASTER = "MASTER-TOKEN-1"
GARBAGE = {"unexpected": "garbage"}
HOOK = Path(__file__).parent / "acceptance" / "hooks" / "fake_csms_call.sh"
pytestmark = pytest.mark.usefixtures("cap_long_sleeps")


VERSION_DIR = {"1.6": "v16", "2.0.1": "v201", "2.1": "v21"}
VERSIONS = tuple(VERSION_DIR)


def scenarios(ocpp: str) -> dict[str, object]:
    return {s.id: s for s in load_scenarios(packaged_root(), VERSION_DIR[ocpp])}


SCENARIOS = {ocpp: scenarios(ocpp) for ocpp in VERSIONS}


def profile(**hooks: str) -> Profile:
    return Profile(
        id_tokens={
            "valid": VALID,
            "invalid": INVALID,
            "expired": EXPIRED,
            "blocked": BLOCKED,
            "sibling": SIBLING,
            "master": MASTER,
            "no_credit": NO_CREDIT_TOKEN,
        },
        second_evse_id=2,
        features=(
            "contract_tokens",
            "external_limits",
            "ev_schedules",
            "total_cost",
            "payment_terminal",
            "der_control",
            "battery_swap",
        ),
        hooks=hooks,
        hooks_timeout=5,
        default_timeout=1,
    )


def spec(ocpp: str) -> StationSpec:
    return StationSpec("wss://csms.example.test/ocpp", "CP1", ocpp, None, 0, {})


def broken(action: str, mutate, when=lambda payload: True):
    """A CSMS script: ``action`` is answered through ``mutate(reply)`` when ``when(payload)``.

    ``mutate`` may return ``None``, which the fake turns into a CallError for an unknown action.
    """

    async def script(station):
        correct = station.default_reply

        def reply_for(called, payload):
            reply = correct(called, payload)
            return mutate(reply) if called == action and when(payload) else reply

        station.reply_for = reply_for

    return script


def stateful(change):
    """A CSMS script that sees every call: ``change(action, payload, reply, seen)`` returns the
    reply to send. ``seen`` holds the (action, payload) pairs that came before this one."""

    async def script(station):
        correct = station.default_reply
        seen = []

        def reply_for(called, payload):
            reply = change(called, payload, correct(called, payload), seen)
            seen.append((called, payload))
            return reply

        station.reply_for = reply_for

    return script


def backdated(payload) -> bool:
    """Whether the message was stamped well before the CSMS received it (it was queued)."""
    stamp = payload.get("timestamp")
    if stamp is None:
        return False
    return time.time() - datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() > 0.8


def with_status(reply, status: str):
    return {**reply, "idTagInfo": {"status": status}}


def refuses_to_authorize_a_plugged_connector(action, payload, reply, seen):
    plugged = any(a == "StatusNotification" and p["status"] == "Preparing" for a, p in seen)
    return with_status(reply, "Invalid") if action == "Authorize" and plugged else reply


def takes_authorize_for_a_transaction(action, payload, reply, seen):
    authorized = any(a == "Authorize" for a, _ in seen)
    if action == "StartTransaction" and authorized:
        return with_status(reply, "ConcurrentTx")
    return reply


def holds_the_token_after_authorize(action, payload, reply, seen):
    authorized = any(a == "Authorize" for a, _ in seen)
    if action == "Authorize" and authorized:
        return with_status(reply, "ConcurrentTx")
    return reply


def keeps_an_unplugged_transaction_open(action, payload, reply, seen):
    open_still = any(p.get("reason") == "EVDisconnected" for _, p in seen)
    if action == "StartTransaction" and open_still:
        return with_status(reply, "ConcurrentTx")
    return reply


def refuses_the_stop_after_a_reboot(action, payload, reply, seen):
    rebooted = sum(a == "BootNotification" for a, _ in seen) > 1
    return None if action == "StopTransaction" and rebooted else reply


async def verdict(ocpp: str, scenario_id: str, behavior=None, prof: Profile | None = None):
    # A call the CSMS never makes is noticed after a second, not after the scenario's own limit.
    scenario = shrunk(SCENARIOS[ocpp][scenario_id], within=1)
    adapter = FakeAdapter(behavior or CsmsBehavior())
    return await run_scenario(scenario, adapter, spec(ocpp), prof or profile(), False, timing=FAST)


# (ocpp, scenario id, how the CSMS breaks the rule, status the broken run must end in)
WIRE_CASES = [
    (
        "1.6",
        "v16.core.meter_values_outside_transaction",
        broken("MeterValues", lambda r: GARBAGE),
        "fail",
    ),
    (
        "1.6",
        "v16.core.diagnostics_status_notification",
        broken("DiagnosticsStatusNotification", lambda r: GARBAGE),
        "fail",
    ),
    (
        "1.6",
        "v16.core.firmware_status_notification",
        broken("FirmwareStatusNotification", lambda r: GARBAGE),
        "fail",
    ),
    (
        "1.6",
        "v16.core.status_notification_cycle",
        broken("StatusNotification", lambda r: GARBAGE, lambda p: p.get("status") == "Finishing"),
        "fail",
    ),
    (
        "1.6",
        "v16.core.status_notification_fault",
        broken("StatusNotification", lambda r: GARBAGE, lambda p: p.get("status") == "Faulted"),
        "fail",
    ),
    (
        "1.6",
        "v16.core.stop_transaction_minimal",
        broken("StopTransaction", lambda r: None, lambda p: "idTag" not in p),
        "fail",
    ),
    (
        "1.6",
        "v16.core.data_transfer_unknown_vendor",
        broken("DataTransfer", lambda r: {"status": "Bogus"}),
        "fail",
    ),
    (
        "1.6",
        "v16.core.start_transaction_invalid_tag",
        CsmsBehavior(valid_tokens=(VALID, INVALID)),
        "fail",
    ),
    (
        "1.6",
        "v16.rpc.unsolicited_call_result",
        CsmsBehavior(unsolicited_result_reply="close"),
        "warn",
    ),
    ("1.6", "v16.rpc.unknown_message_type", CsmsBehavior(malformed_reply="wrong_code"), "fail"),
    ("1.6", "v16.rpc.unknown_message_type", CsmsBehavior(malformed_reply="close"), "warn"),
    (
        "2.0.1",
        "v201.availability.meter_values_outside_transaction",
        broken("MeterValues", lambda r: GARBAGE),
        "fail",
    ),
    (
        "2.0.1",
        "v201.availability.status_notification_cycle",
        broken(
            "StatusNotification", lambda r: GARBAGE, lambda p: p.get("connectorStatus") == "Faulted"
        ),
        "fail",
    ),
    (
        "2.0.1",
        "v201.provisioning.data_transfer_unknown_vendor",
        broken("DataTransfer", lambda r: {"status": "Bogus"}),
        "fail",
    ),
    (
        "2.0.1",
        "v201.security.security_event_notification",
        broken("SecurityEventNotification", lambda r: GARBAGE),
        "fail",
    ),
    (
        "2.0.1",
        "v201.diagnostics.log_status_notification",
        broken("LogStatusNotification", lambda r: GARBAGE),
        "fail",
    ),
    (
        "2.0.1",
        "v201.diagnostics.firmware_status_notification",
        broken("FirmwareStatusNotification", lambda r: GARBAGE),
        "fail",
    ),
    (
        "2.0.1",
        "v201.transactions.transaction_invalid_token",
        CsmsBehavior(valid_tokens=(VALID, INVALID)),
        "fail",
    ),
    (
        "2.0.1",
        "v201.transactions.transaction_meter_values",
        broken("TransactionEvent", lambda r: GARBAGE, lambda p: p.get("eventType") == "Updated"),
        "fail",
    ),
    (
        "2.0.1",
        "v201.rpc.unsolicited_call_result",
        CsmsBehavior(unsolicited_result_reply="close"),
        "warn",
    ),
    ("2.0.1", "v201.rpc.unknown_message_type", CsmsBehavior(malformed_reply="wrong_code"), "fail"),
    ("2.0.1", "v201.rpc.unknown_message_type", CsmsBehavior(malformed_reply="close"), "warn"),
    ("1.6", "v16.rpc.unsolicited_call_result", broken("Heartbeat", lambda r: GARBAGE), "fail"),
    ("1.6", "v16.rpc.unknown_message_type", broken("Heartbeat", lambda r: GARBAGE), "fail"),
    ("2.0.1", "v201.rpc.unsolicited_call_result", broken("Heartbeat", lambda r: GARBAGE), "fail"),
    ("2.0.1", "v201.rpc.unknown_message_type", broken("Heartbeat", lambda r: GARBAGE), "fail"),
    (
        "1.6",
        "v16.core.session_plug_first",
        stateful(refuses_to_authorize_a_plugged_connector),
        "fail",
    ),
    (
        "1.6",
        "v16.core.session_token_first",
        stateful(takes_authorize_for_a_transaction),
        "fail",
    ),
    (
        "1.6",
        "v16.core.token_then_no_plug",
        stateful(holds_the_token_after_authorize),
        "fail",
    ),
    (
        "1.6",
        "v16.core.cable_pulled_on_ev_side",
        stateful(keeps_an_unplugged_transaction_open),
        "fail",
    ),
    (
        "1.6",
        "v16.core.cable_pulled_on_ev_side",
        broken("StopTransaction", lambda r: None, lambda p: p.get("reason") == "EVDisconnected"),
        "fail",
    ),
    (
        "1.6",
        "v16.core.start_transaction_blocked_tag",
        CsmsBehavior(valid_tokens=(VALID, BLOCKED)),
        "fail",
    ),
    (
        "1.6",
        "v16.core.authorize_expired",
        CsmsBehavior(refused_tokens={}),
        "fail",
    ),
    (
        "1.6",
        "v16.core.authorize_blocked",
        CsmsBehavior(refused_tokens={}),
        "fail",
    ),
    (
        "1.6",
        "v16.core.lock_failure",
        broken(
            "StatusNotification",
            lambda r: None,
            lambda p: p.get("errorCode") == "ConnectorLockFailure",
        ),
        "fail",
    ),
    (
        "1.6",
        "v16.offline.power_loss_stop",
        stateful(refuses_the_stop_after_a_reboot),
        "fail",
    ),
    (
        "1.6",
        "v16.offline.offline_start_known",
        broken("StartTransaction", lambda r: with_status(r, "Invalid"), backdated),
        "fail",
    ),
    (
        "1.6",
        "v16.offline.offline_start_unknown",
        broken("StartTransaction", lambda r: with_status(r, "Accepted"), backdated),
        "fail",
    ),
    (
        "1.6",
        "v16.offline.offline_start_unknown",
        broken("StopTransaction", lambda r: None, lambda p: p.get("reason") == "DeAuthorized"),
        "fail",
    ),
    (
        "1.6",
        "v16.offline.offline_whole_session",
        broken("StartTransaction", lambda r: None, backdated),
        "fail",
    ),
    (
        "1.6",
        "v16.offline.offline_whole_session",
        broken("StopTransaction", lambda r: None, backdated),
        "fail",
    ),
]


# The OCPP 2.0.1 transaction flows. Each broken CSMS trips on what sets its flow apart.


def event(**wanted):
    """Whether a TransactionEvent has these values; a key is looked up in the payload and in its
    transactionInfo, and ``has_token``/``has_evse`` say whether the field is there at all."""

    def when(payload) -> bool:
        flat = {**payload, **(payload.get("transactionInfo") or {})}
        flat["has_token"] = "idToken" in payload
        flat["has_evse"] = "evse" in payload
        return all(flat.get(key) == value for key, value in wanted.items())

    return when


def error_on(**wanted):
    return broken("TransactionEvent", lambda reply: None, event(**wanted))


def reply_on(reply, **wanted):
    return broken("TransactionEvent", lambda _: reply, event(**wanted))


def holds_the_token_of_an_earlier_transaction(action, payload, reply, seen):
    used = any(a == "TransactionEvent" and p["eventType"] == "Ended" for a, p in seen)
    if action == "Authorize" and used:
        return {"idTokenInfo": {"status": "ConcurrentTx"}}
    return reply


def takes_authorize_for_an_open_transaction(action, payload, reply, seen):
    authorized = any(a == "Authorize" for a, _ in seen)
    if action == "TransactionEvent" and "idToken" in payload and authorized:
        return {"idTokenInfo": {"status": "ConcurrentTx"}}
    return reply


def refuses_the_resume(action, payload, reply, seen):
    lost = any(p.get("triggerReason") == "EVCommunicationLost" for _, p in seen)
    return None if lost and payload.get("triggerReason") == "CablePluggedIn" else reply


def refuses_a_sequence_number_it_has_seen(action, payload, reply, seen):
    numbers = [p["seqNo"] for a, p in seen if a == "TransactionEvent"]
    return None if action == "TransactionEvent" and payload["seqNo"] in numbers else reply


CONCURRENT = {"idTokenInfo": {"status": "ConcurrentTx"}}
TRANSACTION_FLOW_FAULTS = {
    "start_authorized": error_on(eventType="Started", chargingState="Idle", has_evse=False),
    "start_data_signed": error_on(triggerReason="SignedDataReceived"),
    # Looks for a token only when the trigger says Authorized.
    "start_power_path_closed": reply_on({}, triggerReason="CablePluggedIn", has_token=True),
    "start_energy_transfer": stateful(takes_authorize_for_an_open_transaction),
    "start_parking_bay": error_on(triggerReason="EVDetected"),
    "token_before_cable": error_on(eventType="Updated", triggerReason="CablePluggedIn"),
    "stop_power_path_opened": error_on(eventType="Ended", stoppedReason=None),
    # Ignores the token that ends the authorization while the transaction runs on.
    "stop_energy_ended": reply_on({}, eventType="Updated", triggerReason="StopAuthorized"),
    "stop_unplugged_at_station": error_on(
        triggerReason="EVCommunicationLost", stoppedReason="Local"
    ),
    "stop_unplugged_at_ev": error_on(eventType="Ended", stoppedReason="EVDisconnected"),
    "stop_token_refused": reply_on(
        {"idTokenInfo": {"status": "Accepted"}}, triggerReason="Authorized"
    ),
    "stop_deauthorized_on_unplug": stateful(holds_the_token_of_an_earlier_transaction),
    "stop_parking_bay_left": error_on(triggerReason="EVDeparted"),
    "stop_ev_suspended": error_on(eventType="Ended", stoppedReason="StoppedByEV"),
    "unplug_and_resume": stateful(refuses_the_resume),
    "ev_not_ready": error_on(chargingState="SuspendedEV", triggerReason="ChargingStateChanged"),
    "stop_connect_timeout": error_on(triggerReason="EVConnectTimeout"),
    "sequence_restarts": stateful(refuses_a_sequence_number_it_has_seen),
}
WIRE_CASES += [
    ("2.0.1", f"v201.transactions.{name}", csms, "fail")
    for name, csms in TRANSACTION_FLOW_FAULTS.items()
]
# Two more faults on the answer that carries a token.
WIRE_CASES += [
    ("2.0.1", "v201.transactions.start_authorized", reply_on(CONCURRENT, has_token=True), "fail"),
    (
        "2.0.1",
        "v201.transactions.sequence_restarts",
        stateful(
            lambda action, payload, reply, seen: (
                CONCURRENT
                if "idToken" in payload and any(p.get("eventType") == "Ended" for _, p in seen)
                else reply
            )
        ),
        "fail",
    ),
]


def has_context(context: str, signed: bool = False):
    """Whether a TransactionEvent carries a reading of this context (and a signature)."""

    def when(payload) -> bool:
        return any(
            value.get("context") == context and ("signedMeterValue" in value or not signed)
            for meter_value in payload.get("meterValue", [])
            for value in meter_value["sampledValue"]
        )

    return when


def has_custom_data(payload) -> bool:
    return "customData" in json.dumps(payload)


def token_answer(change, token: str | None = None, action: str = "TransactionEvent"):
    """The answer to ``action`` with ``token`` (None: any token) has its idTokenInfo changed."""

    def when(payload) -> bool:
        sent = (payload.get("idToken") or {}).get("idToken")
        return sent is not None and token in (None, sent)

    return broken(action, lambda r: {"idTokenInfo": change(dict(r["idTokenInfo"]))}, when)


def no_group(info):
    return {k: v for k, v in info.items() if k != "groupIdToken"}


def refused(info):
    return {**info, "status": "Invalid"}


def accepted(info):
    return {**info, "status": "Accepted"}


def other_group(info):
    return {**info, "groupIdToken": {"idToken": "PARENT-1", "type": "Central"}}


def retyped_group(info):
    """The right group id, under another token type."""
    return {**info, "groupIdToken": {**info["groupIdToken"], "type": "ISO14443"}}


def takes_one_master_pass_stop(action, payload, reply, seen):
    def master_stop(p):
        return (p.get("transactionInfo") or {}).get("stoppedReason") == "MasterPass"

    stopped = any(a == "TransactionEvent" and master_stop(p) for a, p in seen)
    return None if action == "TransactionEvent" and master_stop(payload) and stopped else reply


def statuses(**changed):
    return CsmsBehavior(refused_tokens={EXPIRED: "Expired", BLOCKED: "Blocked", **changed})


GROUPS = {VALID: "PARENT-1", SIBLING: "PARENT-1", MASTER: "MASTER-GROUP"}
WIRE_BATCH_FAULTS = [
    ("authorization.authorize_blocked", statuses(**{BLOCKED: "Invalid"})),
    ("authorization.authorize_expired", statuses(**{EXPIRED: "Accepted"})),
    # The two tokens are not in one group.
    ("authorization.group_token_stops", CsmsBehavior(parents={**GROUPS, SIBLING: "PARENT-2"})),
    ("authorization.group_token_stops", CsmsBehavior(parents={})),
    ("authorization.group_token_stops", token_answer(no_group, SIBLING, "Authorize")),
    ("authorization.group_token_stops", token_answer(no_group, VALID)),
    ("authorization.group_token_stops", token_answer(refused, SIBLING)),
    # The right group id under another token type, in each answer that must repeat it.
    ("authorization.group_token_stops", token_answer(retyped_group, SIBLING, "Authorize")),
    ("authorization.group_token_stops", token_answer(retyped_group, SIBLING)),
    ("authorization.group_token_stops", token_answer(retyped_group, VALID)),
    ("authorization.master_stops_one", CsmsBehavior(valid_tokens=(VALID, SIBLING))),
    ("authorization.master_stops_one", token_answer(no_group, MASTER, "Authorize")),
    ("authorization.master_stops_one", token_answer(refused, MASTER)),
    ("authorization.master_stops_one", error_on(stoppedReason="MasterPass")),
    ("authorization.master_stops_all", stateful(takes_one_master_pass_stop)),
    ("authorization.master_stops_all", token_answer(refused, SIBLING)),
    ("authorization.master_stops_all", token_answer(no_group, SIBLING)),
    ("authorization.master_stops_all", token_answer(no_group, MASTER, "Authorize")),
    (
        "metering.clock_during_transaction",
        broken("TransactionEvent", lambda r: None, has_context("Sample.Clock")),
    ),
    (
        "metering.clock_at_end",
        broken("TransactionEvent", lambda r: None, has_context("Sample.Clock")),
    ),
    (
        "metering.clock_signed",
        broken("TransactionEvent", lambda r: None, has_context("Sample.Clock", signed=True)),
    ),
    (
        "metering.sampled_at_start",
        broken("TransactionEvent", lambda r: None, has_context("Transaction.Begin")),
    ),
    (
        "metering.sampled_evse_unknown",
        broken("TransactionEvent", lambda r: None, has_context("Transaction.Begin")),
    ),
    ("metering.sampled_evse_unknown", error_on(eventType="Started", has_evse=False)),
    (
        "metering.sampled_signed",
        broken("TransactionEvent", lambda r: None, has_context("Sample.Periodic", signed=True)),
    ),
    # The four metering flows show a token before charging starts.
    ("metering.clock_during_transaction", token_answer(refused, VALID)),
    ("metering.clock_at_end", token_answer(refused, VALID)),
    ("metering.clock_signed", token_answer(refused, VALID)),
    ("metering.sampled_signed", token_answer(refused, VALID)),
    # The stop by the master token names another group than its Authorize answer did.
    ("authorization.master_stops_one", token_answer(other_group, MASTER)),
    ("authorization.master_stops_all", token_answer(other_group, MASTER)),
    ("authorization.start_without_authorize", statuses(**{BLOCKED: "Invalid"})),
    ("authorization.start_without_authorize", token_answer(accepted, BLOCKED)),
    ("authorization.start_without_authorize", error_on(stoppedReason="DeAuthorized")),
    ("availability.lock_failure", broken("NotifyEvent", lambda r: None)),
    ("availability.lock_failure", broken("NotifyEvent", lambda r: GARBAGE)),
    ("rpc.custom_data", broken("Heartbeat", lambda r: None, has_custom_data)),
    ("rpc.custom_data", broken("MeterValues", lambda r: None, has_custom_data)),
]
WIRE_CASES += [("2.0.1", f"v201.{name}", csms, "fail") for name, csms in WIRE_BATCH_FAULTS]


def contract_answer(status: str, certificate_status: str | None = None):
    """A CSMS that answers Authorize with this token status and, if given, certificate status."""
    reply = {"idTokenInfo": {"status": status}}
    if certificate_status:
        reply["certificateStatus"] = certificate_status
    return broken("Authorize", lambda r: reply)


WIRE_CASES += [
    ("2.0.1", "v201.authorization.contract_refused", csms, "fail")
    for csms in (
        contract_answer("Accepted"),
        contract_answer("Accepted", "CertChainError"),
        # The token is refused, but the chain nobody could verify is called good.
        contract_answer("Invalid", "Accepted"),
        # ContractCancelled is the answer for a chain that was found valid.
        contract_answer("Unknown", "ContractCancelled"),
    )
]


@pytest.mark.parametrize(
    ("status", "certificate_status"),
    [
        ("Invalid", "CertChainError"),
        ("Invalid", None),
        ("Unknown", None),
        ("Invalid", "NoCertificateAvailable"),
    ],
)
async def test_a_csms_may_refuse_a_contract_in_more_than_one_way(status, certificate_status):
    result = await verdict(
        "2.0.1", "v201.authorization.contract_refused",
        contract_answer(status, certificate_status),
    )
    assert result.status == "pass", result.reason


@pytest.mark.parametrize("scenario_id", V201_TRANSACTION_FLOWS)
async def test_a_transaction_flow_accepts_an_empty_answer_to_an_event_without_a_token(
    scenario_id,
):
    empty = []

    def note(action, payload, reply, seen):
        if action == "TransactionEvent" and "idToken" not in payload:
            empty.append(reply == {})
        return reply

    result = await verdict("2.0.1", scenario_id, stateful(note))
    assert result.status == "pass", result.reason
    assert empty and all(empty)


# OCPP 2.1 keeps these rules, so each of these 2.0.1 rows has a 2.1 twin: the same CSMS fault, the
# v21 id. The scenarios in PROVED_BY_2_0_1_ROWS have no twin: most are the very same file under
# both versions, so the 2.0.1 row proves it can go red, and the run of every 2.1 scenario against
# the correct CSMS below proves it passes. A 2.0.1 row carries over except for what the 2.1 schemas
# allow more widely (free strings such as idToken.type, longer texts, more enum values), which 2.1
# intends. The required fields the 2.1 schemas drop are in DROPPED_IN_2_1 of
# test_packaged_scenarios_v21.py, with where each one is covered.
# A scenario with a file of its own in v21/ is another file, so its 2.1 rows are written out (see
# the hook rows).
WIRE_CASES += [
    ("2.1", scenario_id.replace("v201.", "v21.", 1), csms, expected)
    for ocpp, scenario_id, csms, expected in WIRE_CASES
    if ocpp == "2.0.1" and scenario_id not in PROVED_BY_2_0_1_ROWS
]

WIRE_CASES += [
    ("2.0.1", f"v201.smart_charging.{name}", csms, "fail")
    for name, csms in (
        ("external_limit", broken("NotifyChargingLimit", lambda r: None)),
        ("external_limit", broken("ClearedChargingLimit", lambda r: None)),
        ("external_limit_transaction", broken("NotifyChargingLimit", lambda r: None)),
        ("external_limit_transaction", broken("ClearedChargingLimit", lambda r: None)),
        (
            "external_limit_transaction",
            broken(
                "TransactionEvent", lambda r: None,
                lambda p: p["triggerReason"] == "ChargingRateChanged",
            ),
        ),
        (
            "external_limit_transaction",
            broken(
                "TransactionEvent", lambda r: {"idTokenInfo": {"status": "Invalid"}},
                lambda p: p["eventType"] == "Started",
            ),
        ),
    )
]


def vehicle_profiles(*answers: str):
    """A CSMS that sends a profile only after the listed station messages, one entry for each
    time it does: "NotifyEVChargingNeeds" alone means it ignores the second needs. "Started"
    stands for the event that starts the transaction."""

    async def script(station):
        wanted = list(answers)

        def after(action, payload):
            if action == "TransactionEvent" and payload["eventType"] == "Started":
                action = "Started"
            if action in wanted:
                wanted.remove(action)
                station.send_vehicle_profile((payload.get("evse") or {}).get("id") or 1)

        station.after_answer = after

    return script


def vehicle_profile(change, send: int = 1):
    """A CSMS whose ``send``-th SetChargingProfile is changed in place by ``change``."""

    async def script(station):
        correct = station._csms_calls
        sent = []

        def calls(called, payload):
            if called == "SetChargingProfile":
                sent.append(called)
                if len(sent) == send:
                    payload = copy.deepcopy(payload)
                    change(payload, payload["chargingProfile"])
            correct(called, payload)

        station._csms_calls = calls

    return script


def needs_answered(status: str, when=lambda p: True):
    return broken("NotifyEVChargingNeeds", lambda r: {"status": status}, when)


def second_needs(payload) -> bool:
    """The later NotifyEVChargingNeeds of a session asks for less energy than the first."""
    return payload["chargingNeeds"]["acChargingParameters"]["energyAmount"] < 22000


def refuses_the_charging_report():
    """A CSMS that cannot take the event with which the station says that it charges."""
    return broken(
        "TransactionEvent", lambda r: None, lambda p: p.get("eventType") == "Updated"
    )


def wrong_vehicle_profile(send: int = 1):
    return (
        vehicle_profile(lambda p, profile: p.update(evseId=2), send),
        vehicle_profile(
            lambda p, profile: profile.update(chargingProfilePurpose="TxDefaultProfile"), send
        ),
        vehicle_profile(lambda p, profile: profile.update(transactionId="tx-other"), send),
        vehicle_profile(lambda p, profile: profile.pop("transactionId"), send),
        vehicle_profile(lambda p, profile: profile.update(chargingProfileKind="Absolute"), send),
        vehicle_profile(
            lambda p, profile: profile["chargingSchedule"][0].update(
                chargingSchedulePeriod=LATE_PERIOD
            ),
            send,
        ),
    )


WIRE_CASES += [
    ("2.0.1", f"v201.smart_charging.{name}", csms, "fail")
    for name, cases in (
        ("ev_schedule", (
            vehicle_profiles(),
            vehicle_profiles("Started"),
            needs_answered("Rejected"),
            broken("NotifyEVChargingNeeds", lambda r: None),
            broken("NotifyEVChargingSchedule", lambda r: None),
            refuses_the_charging_report(),
            *wrong_vehicle_profile(),
        )),
        ("ev_schedule_over_limit", (
            vehicle_profiles("Started", "NotifyEVChargingSchedule"),
            vehicle_profiles("NotifyEVChargingNeeds"),
            broken("NotifyEVChargingSchedule", lambda r: None),
            refuses_the_charging_report(),
            *wrong_vehicle_profile(send=2),
        )),
        ("ev_renegotiates", (
            vehicle_profiles("Started"),
            vehicle_profiles("NotifyEVChargingNeeds"),
            needs_answered("Rejected", second_needs),
            refuses_the_charging_report(),
            *wrong_vehicle_profile(send=2),
        )),
    )
    for csms in cases
]


def test_every_wire_scenario_with_a_row_in_2_0_1_has_the_same_row_in_2_1():
    rows = {(o, i) for o, i, _, _ in WIRE_CASES}
    assert {i for o, i in rows if o == "2.1"} == {
        i.replace("v201.", "v21.", 1)
        for o, i in rows
        if o == "2.0.1" and i not in PROVED_BY_2_0_1_ROWS
    }
    assert {i for o, i in rows if o == "2.1"} <= set(SCENARIOS["2.1"])


@pytest.mark.parametrize(("ocpp", "scenario_id", "csms", "expected"), WIRE_CASES)
async def test_a_wire_scenario_goes_red_on_the_csms_it_is_about(ocpp, scenario_id, csms, expected):
    correct = await verdict(ocpp, scenario_id)
    assert correct.status == "pass", correct.reason
    result = await verdict(ocpp, scenario_id, csms)
    assert result.status == expected, (scenario_id, result.status, result.reason)


@pytest.mark.parametrize("ocpp", VERSIONS)
async def test_a_csms_that_stays_silent_on_an_unknown_message_type_passes(ocpp):
    scenario_id = f"{VERSION_DIR[ocpp]}.rpc.unknown_message_type"
    result = await verdict(ocpp, scenario_id, CsmsBehavior(malformed_reply="none"))
    assert result.status == "pass", result.reason


def call_changed(action: str, change):
    """A CSMS script that sends ``action`` with its payload passed through ``change``."""

    async def script(station):
        correct = station._csms_calls

        def calls(called, payload):
            correct(called, change(payload) if called == action else payload)

        station._csms_calls = calls

    return script


def station_answered(station, key: str, value) -> bool:
    """Whether the station has answered a CSMS call with ``key`` set to ``value``."""
    frames = (json.loads(text) for direction, text in station.emitted if direction == "to_csms")
    return any(frame[0] == 3 and frame[2].get(key) == value for frame in frames)


def after_answer(key: str, value, action: str, mutate, when=lambda payload: True):
    """``broken``, but only once the station has answered ``key: value`` to the CSMS."""

    async def script(station):
        correct = station.default_reply

        def reply_for(called, payload):
            reply = correct(called, payload)
            if called != action or not when(payload):
                return reply
            return mutate(reply) if station_answered(station, key, value) else reply

        station.reply_for = reply_for

    return script


def no_answer_after(key: str, value, action: str = "Heartbeat"):
    return after_answer(key, value, action, lambda r: None)


def no_heartbeat_once_answered(action: str):
    """No answer to Heartbeat once the station has answered the CSMS's ``action`` call. The
    station's earlier answers to other calls do not count, whatever status they carried."""

    async def script(station):
        correct = station.default_reply

        def reply_for(called, payload):
            frames = [(direction, json.loads(text)) for direction, text in station.emitted]
            asked = {f[1] for d, f in frames if d == "from_csms" and f[0] == 2 and f[2] == action}
            answered = any(d == "to_csms" and f[0] == 3 and f[1] in asked for d, f in frames)
            return None if called == "Heartbeat" and answered else correct(called, payload)

        station.reply_for = reply_for

    return script


def default_profile_for_every_transaction(payload):
    """A RemoteStartTransaction profile whose purpose is not TxProfile."""
    return {
        **payload,
        "chargingProfile": {
            "chargingProfileId": 1,
            "stackLevel": 0,
            "chargingProfilePurpose": "TxDefaultProfile",
            "chargingProfileKind": "Relative",
            "chargingSchedule": {
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16}],
            },
        },
    }


def without_token_info(payload):
    """A SendLocalList whose entries name a token and say nothing about it."""
    entries = [{"idTag": e["idTag"]} for e in payload["localAuthorizationList"]]
    return {**payload, "localAuthorizationList": entries}


def refuses_the_boot_after_a_firmware_update(action, payload, reply, seen):
    installing = any(p.get("status") == "Installing" for _, p in seen)
    return {**reply, "status": "Rejected"} if action == "BootNotification" and installing else reply


def no_answer_to_firmware_status(status: str):
    return broken("FirmwareStatusNotification", lambda r: None, lambda p: p.get("status") == status)


def holds_the_reservation(action, payload, reply, seen):
    """Refuses a transaction on a connector it once saw as Reserved."""
    reserved = any(p.get("status") == "Reserved" for _, p in seen)
    if action == "StartTransaction" and reserved:
        return with_status(reply, "ConcurrentTx")
    return reply


def no_answer_to_available_after_reserved(action, payload, reply, seen):
    reserved = any(p.get("status") == "Reserved" for _, p in seen)
    freed = action == "StatusNotification" and payload["status"] == "Available"
    return None if reserved and freed else reply


def profile_changed(action: str, **changes):
    """``call_changed`` for the fields of the charging profile inside the call."""
    key = "chargingProfile" if action == "RemoteStartTransaction" else "csChargingProfiles"
    return call_changed(action, lambda p: {**p, key: {**p[key], **changes}})


def profile_without(action: str, field: str):
    key = "csChargingProfiles"
    return call_changed(
        action, lambda p: {**p, key: {k: v for k, v in p[key].items() if k != field}}
    )


LATE_SCHEDULE = {
    "chargingRateUnit": "A",
    "chargingSchedulePeriod": [{"startPeriod": 60, "limit": 16}],
}


def certificate_changed(**changes):
    """A DeleteCertificate whose hash data differs from the reported one in these fields."""
    return call_changed(
        "DeleteCertificate",
        lambda p: {"certificateHashData": {**p["certificateHashData"], **changes}},
    )


def firmware_changed(**changes):
    return call_changed(
        "SignedUpdateFirmware", lambda p: {**p, "firmware": {**p["firmware"], **changes}}
    )


def of_type(action: str, certificate_type: str):
    return call_changed(action, lambda p: {**p, "certificateType": certificate_type})


def no_answer_to(action: str, key: str, value):
    """No usable answer to the station's ``action`` whose ``key`` is ``value``."""
    return broken(action, lambda r: None, lambda p: p.get(key) == value)


def refuses_the_boot_after_a_signed_update(action, payload, reply, seen):
    installing = any(p.get("status") == "InstallRebooting" for _, p in seen)
    return {**reply, "status": "Rejected"} if action == "BootNotification" and installing else reply


def forgets_the_station_after(status: str):
    """No answer to the Heartbeat that follows the station's report of ``status``."""

    def change(action, payload, reply, seen):
        reported = any(p.get("status") == status for _, p in seen)
        return None if reported and action == "Heartbeat" else reply

    return stateful(change)


MANUFACTURER_ROOT = "ManufacturerRootCertificate"
CENTRAL_ROOT = "CentralSystemRootCertificate"
SIGNED_STATUS = "SignedFirmwareStatusNotification"
EVENT = "SecurityEventNotification"

SECURITY_HOOK_CASES = [
    (
        "v16.security.install_manufacturer_root",
        of_type("InstallCertificate", CENTRAL_ROOT),
    ),
    (
        "v16.security.install_manufacturer_root",
        call_changed("InstallCertificate", lambda p: {**p, "certificate": ""}),
    ),
    (
        "v16.security.install_manufacturer_root",
        of_type("GetInstalledCertificateIds", CENTRAL_ROOT),
    ),
    ("v16.security.install_manufacturer_root", no_answer_after("status", "Accepted")),
    ("v16.security.install_central_root", of_type("InstallCertificate", MANUFACTURER_ROOT)),
    (
        "v16.security.install_central_root",
        call_changed("InstallCertificate", lambda p: {**p, "certificate": ""}),
    ),
    ("v16.security.install_central_root", no_answer_after("status", "Accepted")),
    ("v16.security.delete_certificate", of_type("GetInstalledCertificateIds", CENTRAL_ROOT)),
    ("v16.security.delete_certificate", certificate_changed(serialNumber="9999")),
    # The serial number of one reported certificate with the hashes of the other.
    ("v16.security.delete_certificate", certificate_changed(serialNumber="1002")),
    ("v16.security.delete_certificate", certificate_changed(hashAlgorithm="SHA512")),
    ("v16.security.delete_certificate", no_answer_after("status", "Accepted")),
    (
        "v16.security.central_certificate_refused",
        of_type("InstallCertificate", MANUFACTURER_ROOT),
    ),
    (
        "v16.security.central_certificate_refused",
        call_changed("InstallCertificate", lambda p: {**p, "certificate": ""}),
    ),
    ("v16.security.central_certificate_refused", no_answer_after("status", "Rejected")),
    (
        "v16.security.security_log",
        call_changed("GetLog", lambda p: {**p, "logType": "DiagnosticsLog"}),
    ),
    (
        "v16.security.security_log",
        call_changed("GetLog", lambda p: {**p, "log": {"remoteLocation": ""}}),
    ),
    ("v16.security.security_log", no_answer_to("LogStatusNotification", "status", "Uploaded")),
    ("v16.security.signed_firmware", firmware_changed(location="")),
    ("v16.security.signed_firmware", firmware_changed(signingCertificate="")),
    ("v16.security.signed_firmware", firmware_changed(signature="")),
    ("v16.security.signed_firmware", stateful(refuses_the_boot_after_a_signed_update)),
    ("v16.security.signed_firmware", no_answer_to(SIGNED_STATUS, "status", "Installed")),
    ("v16.security.signed_firmware", no_answer_to(EVENT, "type", "FirmwareUpdated")),
    ("v16.security.signed_firmware", no_answer_to(SIGNED_STATUS, "status", "DownloadScheduled")),
    ("v16.security.signed_firmware", no_answer_to(EVENT, "type", "ResetOrReboot")),
    (
        "v16.security.signed_firmware_bad_signature",
        no_answer_to(SIGNED_STATUS, "status", "DownloadScheduled"),
    ),
    ("v16.security.signed_firmware_bad_signature", firmware_changed(signature="")),
    (
        "v16.security.signed_firmware_bad_signature",
        no_answer_to(SIGNED_STATUS, "status", "InvalidSignature"),
    ),
    (
        "v16.security.signed_firmware_bad_signature",
        no_answer_to(EVENT, "type", "InvalidFirmwareSignature"),
    ),
    ("v16.security.signed_firmware_bad_signature", forgets_the_station_after("InvalidSignature")),
]


# (scenario id, how the CSMS breaks the rule) for OCPP 1.6 scenarios that need a trigger hook.
HOOK_CASES = [
    (
        "v16.remote.remote_start_plugged",
        call_changed("RemoteStartTransaction", default_profile_for_every_transaction),
    ),
    (
        "v16.remote.remote_start_plugged",
        broken("StartTransaction", lambda r: with_status(r, "Invalid")),
    ),
    ("v16.remote.remote_start_unplugged", stateful(takes_authorize_for_a_transaction)),
    (
        "v16.remote.remote_start_no_plug",
        after_answer("status", "Accepted", "Authorize", lambda r: with_status(r, "ConcurrentTx")),
    ),
    ("v16.remote.remote_start_refused", no_answer_after("status", "Rejected")),
    ("v16.remote.remote_stop_refused", no_answer_after("status", "Rejected", "StopTransaction")),
    ("v16.unlock.unlock_idle_not_supported", no_answer_after("status", "NotSupported")),
    (
        "v16.unlock.unlock_during_session",
        broken("StopTransaction", lambda r: None, lambda p: p.get("reason") == "UnlockCommand"),
    ),
    (
        "v16.unlock.unlock_failed",
        no_answer_after("status", "UnlockFailed", "StatusNotification"),
    ),
    ("v16.configuration.setting_not_supported", no_answer_after("status", "NotSupported")),
    ("v16.configuration.setting_refused", no_answer_after("status", "Rejected")),
    ("v16.local_list.list_version_unsupported", no_answer_after("listVersion", -1)),
    (
        "v16.diagnostics.diagnostics_failed",
        broken(
            "DiagnosticsStatusNotification",
            lambda r: None,
            lambda p: p.get("status") == "UploadFailed",
        ),
    ),
    (
        "v16.reservation.reservation_used",
        call_changed("ReserveNow", lambda p: {**p, "expiryDate": "2001-01-01T00:00:00.000Z"}),
    ),
    (
        "v16.reservation.reservation_used",
        broken(
            "StartTransaction",
            lambda r: with_status(r, "Invalid"),
            lambda p: "reservationId" in p,
        ),
    ),
    (
        "v16.reservation.reservation_faulted",
        no_answer_after("status", "Faulted", "StatusNotification"),
    ),
    (
        "v16.reservation.reservation_occupied",
        after_answer(
            "status", "Occupied", "StartTransaction", lambda r: with_status(r, "ConcurrentTx")
        ),
    ),
    (
        "v16.reservation.reservation_unavailable",
        no_answer_after("status", "Unavailable", "StatusNotification"),
    ),
    ("v16.reservation.reservation_refused", no_answer_after("status", "Rejected")),
    (
        "v16.core.reset_hard",
        after_answer(
            "status", "Accepted", "BootNotification", lambda r: {**r, "status": "Rejected"}
        ),
    ),
    (
        "v16.core.reset_soft",
        after_answer(
            "status", "Accepted", "BootNotification", lambda r: {**r, "status": "Rejected"}
        ),
    ),
    (
        "v16.core.get_diagnostics",
        broken(
            "DiagnosticsStatusNotification",
            lambda r: None,
            lambda p: p.get("status") == "Uploaded",
        ),
    ),
    (
        "v16.configuration.read_all_settings",
        call_changed("GetConfiguration", lambda p: {"key": ["HeartbeatInterval"]}),
    ),
    (
        "v16.configuration.read_one_setting",
        call_changed("GetConfiguration", lambda p: {}),
    ),
    (
        "v16.unlock.unlock_unknown_connector",
        call_changed("UnlockConnector", lambda p: {"connectorId": 1}),
    ),
    ("v16.unlock.unlock_unknown_connector", no_answer_after("status", "NotSupported")),
    ("v16.local_list.local_list_unsupported", no_answer_after("status", "NotSupported")),
    (
        "v16.local_list.local_list_unsupported",
        call_changed("SendLocalList", lambda p: {**p, "updateType": "Differential"}),
    ),
    ("v16.local_list.local_list_failed", no_answer_after("status", "Failed")),
    ("v16.local_list.local_list_full", call_changed("SendLocalList", without_token_info)),
    (
        "v16.local_list.local_list_full",
        call_changed("SendLocalList", lambda p: {**p, "localAuthorizationList": []}),
    ),
    (
        "v16.local_list.local_list_differential",
        call_changed("SendLocalList", lambda p: {**p, "updateType": "Full"}),
    ),
    (
        "v16.local_list.local_list_differential",
        call_changed("SendLocalList", without_token_info),
    ),
    ("v16.firmware.firmware_installed", no_answer_to_firmware_status("Installed")),
    ("v16.firmware.firmware_installed", stateful(refuses_the_boot_after_a_firmware_update)),
    ("v16.firmware.firmware_download_failed", no_answer_to_firmware_status("DownloadFailed")),
    (
        "v16.firmware.firmware_install_failed",
        no_answer_to_firmware_status("InstallationFailed"),
    ),
    (
        "v16.remote_trigger.trigger_all",
        call_changed(
            "TriggerMessage",
            lambda p: (
                {**p, "requestedMessage": "Heartbeat"}
                if p["requestedMessage"] == "DiagnosticsStatusNotification"
                else p
            ),
        ),
    ),
    ("v16.remote_trigger.trigger_all", broken("MeterValues", lambda r: None)),
    ("v16.remote_trigger.trigger_refused", no_answer_after("status", "Rejected")),
    (
        "v16.remote_trigger.trigger_refused",
        call_changed("TriggerMessage", lambda p: {**p, "requestedMessage": "Heartbeat"}),
    ),
    (
        "v16.reservation.reservation_expired",
        call_changed("ReserveNow", lambda p: {**p, "expiryDate": "2001-01-01T00:00:00.000Z"}),
    ),
    (
        "v16.reservation.reservation_expired",
        stateful(holds_the_reservation),
    ),
    (
        "v16.reservation.reservation_expired",
        stateful(no_answer_to_available_after_reserved),
    ),
    (
        "v16.reservation.reservation_whole_station",
        call_changed("ReserveNow", lambda p: {**p, "connectorId": 1}),
    ),
    (
        "v16.reservation.reservation_whole_station",
        broken(
            "StartTransaction", lambda r: with_status(r, "Invalid"), lambda p: "reservationId" in p
        ),
    ),
    (
        "v16.reservation.reservation_cancelled",
        call_changed("CancelReservation", lambda p: {"reservationId": p["reservationId"] + 1}),
    ),
    (
        "v16.reservation.reservation_cancelled",
        stateful(no_answer_to_available_after_reserved),
    ),
    (
        "v16.reservation.reservation_cancel_refused",
        call_changed("CancelReservation", lambda p: {"reservationId": p["reservationId"] + 1}),
    ),
    (
        "v16.reservation.reservation_cancel_refused",
        no_answer_after("status", "Rejected"),
    ),
    (
        "v16.reservation.reservation_cancel_refused",
        after_answer(
            "status",
            "Rejected",
            "StatusNotification",
            lambda r: None,
            lambda p: p.get("status") == "Faulted",
        ),
    ),
    (
        "v16.reservation.reservation_cancel_refused",
        after_answer(
            "status", "Rejected", "StartTransaction", lambda r: with_status(r, "ConcurrentTx")
        ),
    ),
    (
        "v16.reservation.reservation_parent_token",
        call_changed("ReserveNow", lambda p: {k: v for k, v in p.items() if k != "parentIdTag"}),
    ),
    (
        "v16.reservation.reservation_parent_token",
        CsmsBehavior(valid_tokens=(VALID,)),
    ),
    (
        "v16.reservation.reservation_parent_token",
        CsmsBehavior(parents={}),
    ),
    (
        "v16.reservation.reservation_parent_token",
        CsmsBehavior(parents={VALID: "PARENT-1", SIBLING: "PARENT-2"}),
    ),
    (
        "v16.reservation.reservation_parent_token",
        broken("StartTransaction", lambda r: with_status(r, "ConcurrentTx")),
    ),
    (
        "v16.smart_charging.default_profile",
        profile_changed("SetChargingProfile", chargingProfilePurpose="TxProfile"),
    ),
    (
        "v16.smart_charging.default_profile",
        profile_changed("SetChargingProfile", transactionId=5),
    ),
    (
        "v16.smart_charging.default_profile",
        profile_changed("SetChargingProfile", chargingSchedule=LATE_SCHEDULE),
    ),
    (
        "v16.smart_charging.default_profile",
        call_changed("SetChargingProfile", lambda p: {**p, "connectorId": 2}),
    ),
    (
        "v16.smart_charging.transaction_profile",
        profile_changed("SetChargingProfile", chargingProfilePurpose="TxDefaultProfile"),
    ),
    (
        "v16.smart_charging.transaction_profile",
        profile_without("SetChargingProfile", "transactionId"),
    ),
    (
        "v16.smart_charging.transaction_profile",
        profile_changed("SetChargingProfile", transactionId=999999),
    ),
    (
        "v16.smart_charging.transaction_profile",
        call_changed("SetChargingProfile", lambda p: {**p, "connectorId": 0}),
    ),
    (
        "v16.smart_charging.transaction_profile",
        profile_changed("SetChargingProfile", chargingSchedule=LATE_SCHEDULE),
    ),
    (
        "v16.smart_charging.remote_start_with_profile",
        call_changed(
            "RemoteStartTransaction",
            lambda p: {k: v for k, v in p.items() if k != "chargingProfile"},
        ),
    ),
    (
        "v16.smart_charging.remote_start_with_profile",
        profile_changed("RemoteStartTransaction", chargingProfilePurpose="TxDefaultProfile"),
    ),
    (
        "v16.smart_charging.remote_start_with_profile",
        profile_changed("RemoteStartTransaction", transactionId=5),
    ),
    (
        "v16.smart_charging.remote_start_with_profile",
        broken("StartTransaction", lambda r: with_status(r, "Invalid")),
    ),
    (
        "v16.smart_charging.clear_profile",
        call_changed("ClearChargingProfile", lambda p: {"id": p["id"] + 1}),
    ),
    (
        "v16.smart_charging.clear_profile",
        call_changed("ClearChargingProfile", lambda p: {"chargingProfilePurpose": "TxProfile"}),
    ),
    (
        "v16.smart_charging.clear_profile",
        call_changed("ClearChargingProfile", lambda p: {"connectorId": 2}),
    ),
    (
        "v16.smart_charging.clear_profile",
        call_changed(
            "ClearChargingProfile",
            lambda p: {"chargingProfilePurpose": "TxDefaultProfile", "stackLevel": 9},
        ),
    ),
    (
        "v16.smart_charging.clear_profile",
        profile_changed("SetChargingProfile", chargingProfilePurpose="TxProfile"),
    ),
    *SECURITY_HOOK_CASES,
]


def token_changed(payload):
    return {**payload, "idToken": {**payload["idToken"], "idToken": "SOMEONE-ELSE"}}


def without_connector(payload):
    return {**payload, "evse": {"id": payload["evse"]["id"]}}


def on_evse_99(payload):
    return {**payload, "evse": {**payload["evse"], "id": 99}}


def takes_the_authorized_token_as_in_use(action, payload, reply, seen):
    authorized = any(a == "Authorize" for a, _ in seen)
    if action == "TransactionEvent" and authorized and payload["eventType"] == "Started":
        return CONCURRENT
    return reply


def keeps_the_token_of_the_remote_start(action, payload, reply, seen):
    if action == "Authorize" and any(a == "TransactionEvent" for a, _ in seen):
        return {"idTokenInfo": {"status": "ConcurrentTx"}}
    return reply


INVALID_ANSWER = {"idTokenInfo": {"status": "Invalid"}}

#: (scenario id, CSMS script) for the hook scenarios of OCPP 2.0.1 and 2.1.
V2X_HOOK_CASES = [
    (
        "v201.provisioning.reset_waits_for_transaction",
        call_changed("Reset", lambda p: {**p, "type": "Immediate"}),
    ),
    (
        "v201.provisioning.reset_waits_for_transaction",
        no_answer_after("status", "Scheduled", "TransactionEvent"),
    ),
    (
        "v201.provisioning.reset_waits_for_transaction",
        after_answer(
            "status", "Scheduled", "BootNotification", lambda r: {**r, "status": "Rejected"}
        ),
    ),
    ("v201.authorization.clear_cache_refused", no_answer_after("status", "Rejected")),
    *[
        (f"{version}.remote_control.request_start", case)
        for version in ("v201", "v21")
        for case in (
            call_changed("RequestStartTransaction", token_changed),
            broken(
                "TransactionEvent",
                lambda r: INVALID_ANSWER,
                lambda p: p["triggerReason"] == "RemoteStart",
            ),
        )
    ],
    (
        "v201.remote_control.request_start_authorize",
        call_changed("RequestStartTransaction", token_changed),
    ),
    ("v201.remote_control.request_start_authorize", broken("Authorize", lambda r: INVALID_ANSWER)),
    (
        "v201.remote_control.request_start_authorize",
        stateful(takes_the_authorized_token_as_in_use),
    ),
    (
        "v201.remote_control.request_start_unplugged",
        call_changed("RequestStartTransaction", token_changed),
    ),
    (
        "v201.remote_control.request_start_unplugged",
        broken(
            "TransactionEvent", lambda r: INVALID_ANSWER, lambda p: p["eventType"] == "Started"
        ),
    ),
    (
        "v201.remote_control.request_start_unplugged",
        broken(
            "TransactionEvent",
            lambda r: None,
            lambda p: p["triggerReason"] == "CablePluggedIn",
        ),
    ),
    (
        "v201.remote_control.request_start_no_plug",
        call_changed("RequestStartTransaction", token_changed),
    ),
    (
        "v201.remote_control.request_start_no_plug",
        broken(
            "TransactionEvent",
            lambda r: None,
            lambda p: p["triggerReason"] == "EVConnectTimeout",
        ),
    ),
    (
        "v201.remote_control.request_start_no_plug",
        stateful(keeps_the_token_of_the_remote_start),
    ),
    (
        "v201.remote_control.trigger_status_occupied",
        call_changed("TriggerMessage", without_connector),
    ),
    (
        "v201.remote_control.trigger_status_occupied",
        after_answer("status", "Accepted", "StatusNotification", lambda r: None),
    ),
    ("v201.remote_control.trigger_not_implemented", no_answer_after("status", "NotImplemented")),
    ("v201.availability.evse_busy", call_changed("ChangeAvailability", on_evse_99)),
    (
        "v201.availability.evse_busy",
        no_answer_after("status", "Scheduled", "TransactionEvent"),
    ),
    ("v201.diagnostics.log_refused", no_answer_after("status", "Rejected")),
    (
        "v201.diagnostics.log_replaced",
        no_answer_after("status", "AcceptedCanceled", "LogStatusNotification"),
    ),
    (
        "v201.diagnostics.log_replaced",
        broken("LogStatusNotification", lambda r: None, lambda p: p["status"] == "Uploaded"),
    ),
    *[
        (f"{version}.diagnostics.get_log", broken("LogStatusNotification", lambda r: None))
        for version in ("v201", "v21")
    ],
    # The event that stops the transaction carries the token, so its answer needs a status.
    *[
        (
            scenario_id,
            broken("TransactionEvent", answer, lambda p: p["eventType"] == "Ended"),
        )
        for scenario_id in (
            "v201.remote_control.request_start",
            "v21.remote_control.request_start",
            "v201.remote_control.request_start_authorize",
            "v201.remote_control.request_start_unplugged",
        )
        for answer in (lambda r: INVALID_ANSWER, lambda r: {})
    ],
]


def without(payload, field: str):
    return {k: v for k, v in payload.items() if k != field}


def first_item_only(action: str, field: str):
    return call_changed(action, lambda p: {**p, field: p[field][:1]})


def no_answer_after_a_result(action: str = "Heartbeat"):
    """No answer to ``action`` once the station has answered a variables request."""

    async def script(station):
        correct = station.default_reply

        def reply_for(called, payload):
            answered = any(
                direction == "to_csms" and "attributeStatus" in text
                for direction, text in station.emitted
            )
            return None if called == action and answered else correct(called, payload)

        station.reply_for = reply_for

    return script


def report_base(value: str):
    return call_changed("GetBaseReport", lambda p: {**p, "reportBase": value})


def no_answer_to_part(number: int):
    return broken("NotifyReport", lambda r: None, lambda p: p["seqNo"] == number)


def connection_data(**changes):
    return call_changed(
        "SetNetworkProfile",
        lambda p: {**p, "connectionData": {**p["connectionData"], **changes}},
    )


V2X_HOOK_CASES += [
    (f"v201.provisioning.{name}", case)
    for name, case in (
        ("get_variables_many", first_item_only("GetVariables", "getVariableData")),
        ("get_variables_many", no_answer_after_a_result()),
        ("set_variables_many", first_item_only("SetVariables", "setVariableData")),
        ("set_variables_many", no_answer_after_a_result()),
        ("report_configuration", report_base("FullInventory")),
        ("report_configuration", no_answer_to_part(1)),
        ("report_full", report_base("ConfigurationInventory")),
        ("report_full", no_answer_to_part(2)),
        ("report_summary", report_base("FullInventory")),
        ("report_summary", no_answer_to_part(1)),
        ("reset_evse", call_changed("Reset", lambda p: without(p, "evseId"))),
        (
            "reset_evse",
            after_answer(
                "status",
                "Accepted",
                "StatusNotification",
                lambda r: None,
                lambda p: p["connectorStatus"] == "Unavailable",
            ),
        ),
        ("reset_evse_waits", call_changed("Reset", lambda p: without(p, "evseId"))),
        ("reset_evse_waits", call_changed("Reset", lambda p: {**p, "type": "Immediate"})),
        ("reset_evse_waits", no_answer_after("status", "Scheduled", "TransactionEvent")),
        ("reset_evse_immediate", call_changed("Reset", lambda p: without(p, "evseId"))),
        ("reset_evse_immediate", call_changed("Reset", lambda p: {**p, "type": "OnIdle"})),
        (
            "reset_evse_immediate",
            broken(
                "TransactionEvent", lambda r: None, lambda p: p["triggerReason"] == "ResetCommand"
            ),
        ),
        ("network_profile", connection_data(ocppTransport="SOAP")),
        ("network_profile", connection_data(ocppVersion="OCPP16")),
        ("network_profile", no_answer_after("status", "Accepted")),
        ("network_profile_failed", connection_data(ocppTransport="SOAP")),
        ("network_profile_failed", no_answer_after("status", "Failed")),
    )
]
V2X_HOOK_CASES += [
    (
        "v201.diagnostics.security_log",
        call_changed("GetLog", lambda p: {**p, "logType": "DiagnosticsLog"}),
    ),
    (
        "v201.diagnostics.security_log",
        broken("LogStatusNotification", lambda r: None, lambda p: p["status"] == "Uploaded"),
    ),
]


def trigger_changed(change):
    return call_changed("TriggerMessage", change)


def on_an_evse(payload):
    return {**payload, "evse": {"id": 1}}


def asks_for_heartbeat(payload):
    return {**payload, "requestedMessage": "Heartbeat"}


def availability_changed(change):
    return call_changed("ChangeAvailability", change)


def whole_evse(payload):
    return {**payload, "evse": without(payload["evse"], "connectorId")}


def other_transaction(payload):
    return {**payload, "transactionId": "some-other-transaction"}


def status_request(change):
    return call_changed("GetTransactionStatus", change)


def with_a_transaction(payload):
    return {**payload, "transactionId": "some-other-transaction"}


def silent_on(action: str, when=lambda payload: True):
    return broken(action, lambda r: None, when)


V2X_HOOK_CASES += [
    (f"v201.remote_control.{name}", case)
    for name, case in (
        ("trigger_meter_values", trigger_changed(lambda p: without(p, "evse"))),
        ("trigger_meter_values", silent_on("MeterValues")),
        ("trigger_meter_values_all", trigger_changed(on_an_evse)),
        ("trigger_meter_values_all", silent_on("MeterValues", lambda p: p["evseId"] == 0)),
        ("trigger_transaction_event", trigger_changed(lambda p: without(p, "evse"))),
        (
            "trigger_transaction_event",
            silent_on("TransactionEvent", event(triggerReason="Trigger")),
        ),
        ("trigger_transaction_event_all", trigger_changed(on_an_evse)),
        (
            "trigger_transaction_event_all",
            silent_on("TransactionEvent", event(triggerReason="Trigger")),
        ),
        ("trigger_log_status", trigger_changed(asks_for_heartbeat)),
        ("trigger_log_status", silent_on("LogStatusNotification")),
        ("trigger_firmware_status", trigger_changed(asks_for_heartbeat)),
        ("trigger_firmware_status", silent_on("FirmwareStatusNotification")),
    )
]
V2X_HOOK_CASES += [
    (f"v201.availability.{name}", case)
    for name, case in (
        ("connector_cycle", availability_changed(whole_evse)),
        (
            "connector_cycle",
            silent_on("StatusNotification", lambda p: p["connectorStatus"] == "Unavailable"),
        ),
        ("station_cycle", availability_changed(on_an_evse)),
        (
            "station_cycle",
            silent_on("StatusNotification", lambda p: p["connectorStatus"] == "Unavailable"),
        ),
        ("connector_busy", availability_changed(whole_evse)),
        ("connector_busy", no_answer_after("status", "Scheduled", "TransactionEvent")),
        ("connector_busy", broken("TransactionEvent", lambda r: {}, event(eventType="Ended"))),
        ("station_busy", availability_changed(on_an_evse)),
        ("station_busy", no_answer_after("status", "Scheduled", "TransactionEvent")),
        ("station_busy", broken("TransactionEvent", lambda r: {}, event(eventType="Ended"))),
    )
]
V2X_HOOK_CASES += [
    (f"v201.transactions.{name}", case)
    for name, case in (
        ("status_ongoing_queued", status_request(other_transaction)),
        ("status_ongoing_queued", silent_on("TransactionEvent", event(offline=True))),
        ("status_ongoing", status_request(other_transaction)),
        ("status_ongoing", no_answer_after("messagesInQueue", False, "TransactionEvent")),
        ("status_ended_queued", status_request(other_transaction)),
        ("status_ended_queued", silent_on("TransactionEvent", event(offline=True))),
        (
            "status_ended_queued",
            broken("TransactionEvent", lambda r: INVALID_ANSWER, event(eventType="Ended")),
        ),
        ("status_station_queued", status_request(with_a_transaction)),
        ("status_station_queued", silent_on("TransactionEvent", event(offline=True))),
        (
            "status_station_queued",
            broken("TransactionEvent", lambda r: INVALID_ANSWER, event(eventType="Started")),
        ),
        ("status_station", status_request(with_a_transaction)),
        ("status_station", no_answer_after("messagesInQueue", False)),
    )
]


def update_changed(**changes):
    return call_changed(
        "UpdateFirmware", lambda p: {**p, "firmware": {**p["firmware"], **changes}}
    )


def nth_update_changed(number: int, **changes):
    """Only the ``number``th UpdateFirmware of a scenario is changed."""

    async def script(station):
        correct = station._csms_calls
        sent = 0

        def calls(action, payload):
            nonlocal sent
            if action == "UpdateFirmware":
                sent += 1
                if sent == number:
                    payload = {**payload, "firmware": {**payload["firmware"], **changes}}
            correct(action, payload)

        station._csms_calls = calls

    return script


def silent_on_firmware(status: str):
    return silent_on("FirmwareStatusNotification", lambda p: p["status"] == status)


def silent_on_security_event(kind: str):
    return silent_on("SecurityEventNotification", lambda p: p["type"] == kind)


PAST = "2020-01-01T00:00:00.000Z"

V2X_HOOK_CASES += [
    (f"v201.firmware.{name}", case)
    for name, case in (
        ("installed", silent_on_firmware("SignatureVerified")),
        ("installed", silent_on_firmware("Installed")),
        ("installed", silent_on_security_event("FirmwareUpdated")),
        (
            "installed",
            after_answer(
                "status", "Accepted", "BootNotification", lambda r: {**r, "status": "Rejected"}
            ),
        ),
        ("install_scheduled", update_changed(installDateTime=PAST)),
        ("install_scheduled", silent_on_firmware("InstallScheduled")),
        ("download_scheduled", update_changed(retrieveDateTime=PAST)),
        ("download_scheduled", silent_on_firmware("DownloadScheduled")),
        ("certificate_revoked", no_answer_after("status", "RevokedCertificate")),
        (
            "certificate_invalid",
            silent_on_security_event("InvalidFirmwareSigningCertificate"),
        ),
        ("certificate_invalid", no_answer_after("status", "InvalidCertificate")),
        ("signature_invalid", silent_on_firmware("InvalidSignature")),
        ("signature_invalid", silent_on_security_event("InvalidFirmwareSignature")),
        ("download_failed", silent_on_firmware("DownloadFailed")),
        ("verification_failed", silent_on_firmware("InstallVerificationFailed")),
        ("installation_failed", silent_on_firmware("InstallationFailed")),
        ("replaced", silent_on_firmware("DownloadFailed")),
        ("replaced", silent_on_firmware("Installed")),
        ("not_replaced", no_answer_after("status", "Rejected")),
        ("not_replaced", silent_on_firmware("Installed")),
        ("waits_for_transaction", silent_on_firmware("InstallScheduled")),
        (
            "waits_for_transaction",
            broken("TransactionEvent", lambda r: {}, event(eventType="Ended")),
        ),
        (
            "waits_for_transaction",
            broken(
                "TransactionEvent", lambda r: INVALID_ANSWER, event(triggerReason="Authorized")
            ),
        ),
        ("waits_for_transaction", silent_on_firmware("Installed")),
    )
]


SIGNED_FIELDS = ("location", "signingCertificate", "signature")
CERTIFICATE_FIELDS = ("location", "signingCertificate")

#: The ``firmware`` fields each scenario asks for, one entry per UpdateFirmware it awaits.
FIRMWARE_FIELDS = {
    "installed": (SIGNED_FIELDS,),
    "install_scheduled": ((*SIGNED_FIELDS, "installDateTime"),),
    "download_scheduled": (("location", "retrieveDateTime"),),
    "certificate_revoked": (CERTIFICATE_FIELDS,),
    "certificate_invalid": (CERTIFICATE_FIELDS,),
    "signature_invalid": (SIGNED_FIELDS,),
    "download_failed": (("location",),),
    "verification_failed": (SIGNED_FIELDS,),
    "installation_failed": (SIGNED_FIELDS,),
    "replaced": (SIGNED_FIELDS, SIGNED_FIELDS),
    "not_replaced": (SIGNED_FIELDS, ("location",)),
    "waits_for_transaction": (SIGNED_FIELDS,),
}

V2X_HOOK_CASES += [
    (f"v201.firmware.{name}", nth_update_changed(number, **{field: ""}))
    for name, awaits in FIRMWARE_FIELDS.items()
    for number, fields in enumerate(awaits, start=1)
    for field in fields
]


def test_the_firmware_field_table_is_what_the_scenarios_ask_for():
    asked = {
        scenario_id.removeprefix("v201.firmware."): tuple(
            set(step.match["firmware"])
            for step in scenario.steps
            if isinstance(step, Await) and step.action == "UpdateFirmware"
        )
        for scenario_id, scenario in SCENARIOS["2.0.1"].items()
        if scenario_id.startswith("v201.firmware.") and "publish" not in scenario_id
    }
    assert asked == {
        name: tuple(set(fields) for fields in awaits) for name, awaits in FIRMWARE_FIELDS.items()
    }


# -- local firmware publishing ------------------------------------------------------------

PUBLISH_STATUS = "PublishFirmwareStatusNotification"

UNPUBLISHING = ("unpublished", "unpublish_refused")
PUBLISHED_STATUSES = ("Downloading", "Downloaded", "ChecksumVerified", "Published")
OTHER_CHECKSUM = "f" * 32

#: The statuses the station reports in each publishing scenario, in order.
PUBLISH_STATUSES = {
    **dict.fromkeys(UNPUBLISHING, PUBLISHED_STATUSES),
    "published": ("Downloading", "Downloaded", "ChecksumVerified", "Published"),
    "publish_checksum_invalid": ("Downloading", "Downloaded", "InvalidChecksum"),
    "publish_failed": ("Downloading", "Downloaded", "ChecksumVerified", "PublishFailed"),
    "publish_download_failed": ("Downloading", "DownloadPaused", "Downloading", "DownloadFailed"),
}


def silent_on_publish(status: str):
    return silent_on(PUBLISH_STATUS, lambda p: p["status"] == status)


V2X_HOOK_CASES += [
    (f"v201.firmware.{name}", silent_on_publish(status))
    for name, statuses in PUBLISH_STATUSES.items()
    for status in dict.fromkeys(statuses)
]
V2X_HOOK_CASES += [
    (f"v201.firmware.{name}", call_changed("PublishFirmware", lambda p, f=field: {**p, f: ""}))
    for name in PUBLISH_STATUSES
    for field in ("location", "checksum")
]
V2X_HOOK_CASES += [
    (f"v201.firmware.{name}", no_answer_after("status", "Accepted"))
    for name in PUBLISH_STATUSES
]
V2X_HOOK_CASES += [
    (f"v201.firmware.{name}", case)
    for name, case in (
        ("unpublished", call_changed("UnpublishFirmware", lambda p: {"checksum": ""})),
        ("unpublished", no_answer_after("status", "Unpublished")),
        ("unpublish_refused", call_changed("UnpublishFirmware", lambda p: {"checksum": ""})),
        ("unpublished", call_changed("UnpublishFirmware", lambda p: {"checksum": OTHER_CHECKSUM})),
        (
            "unpublish_refused",
            call_changed("UnpublishFirmware", lambda p: {"checksum": OTHER_CHECKSUM}),
        ),
        ("unpublish_refused", no_answer_after("status", "NoFirmware")),
        ("unpublish_refused", no_answer_after("status", "DownloadOngoing")),
    )
]


@pytest.mark.parametrize(
    ("name", "number", "status"),
    [
        (name, number, status)
        for name, statuses in PUBLISH_STATUSES.items()
        for number, status in enumerate(statuses, start=1)
    ],
)
async def test_an_unanswered_publish_status_fails_at_that_report(name, number, status, tmp_path):
    scenario = shrunk(SCENARIOS["2.0.1"][f"v201.firmware.{name}"])
    sent: list[dict] = []

    def nth(payload):
        sent.append(payload)
        return len(sent) == number

    adapter = FakeAdapter(silent_on(PUBLISH_STATUS, nth), queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "fail", result.reason
    assert PUBLISH_STATUS in result.reason, result.reason
    assert [p["status"] for p in sent] == list(PUBLISH_STATUSES[name][:number])
    assert {p["requestId"] for p in sent} == {44}
    assert all(("location" in p) == (p["status"] == "Published") for p in sent)


@pytest.mark.parametrize(
    ("name", "action", "field"),
    [
        *(
            (name, "PublishFirmware", field)
            for name in PUBLISH_STATUSES
            for field in ("location", "checksum")
        ),
        *((name, "UnpublishFirmware", "checksum") for name in UNPUBLISHING),
    ],
)
async def test_an_empty_publishing_field_fails_at_that_call(name, action, field, tmp_path):
    scenario = shrunk(SCENARIOS["2.0.1"][f"v201.firmware.{name}"], within=3)
    csms = call_changed(action, lambda p: {**p, field: ""})
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "fail", result.reason
    assert result.reason.startswith(f"1 call(s) of {action} arrived, none matched")
    assert field in result.reason, result.reason


async def test_a_csms_that_unpublishes_only_once_fails_at_the_second_refusal(tmp_path):
    scenario = shrunk(SCENARIOS["2.0.1"]["v201.firmware.unpublish_refused"], within=3)

    async def only_once(station):
        correct = station._csms_calls
        sent = []

        def calls(action, payload):
            sent.append(action)
            if sent.count("UnpublishFirmware") < 2:
                correct(action, payload)

        station._csms_calls = calls

    adapter = FakeAdapter(only_once, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "fail", result.reason
    assert "did not call UnpublishFirmware" in result.reason, result.reason
    assert adapter.calls("UnpublishFirmware", "from_csms") == 1


def nth_unpublish_changed(number: int, **changes):
    """Only the ``number``th UnpublishFirmware of a scenario is changed."""

    async def script(station):
        correct = station._csms_calls
        sent = []

        def calls(action, payload):
            sent.append(action)
            if action == "UnpublishFirmware" and sent.count(action) == number:
                payload = {**payload, **changes}
            correct(action, payload)

        station._csms_calls = calls

    return script


@pytest.mark.parametrize(
    ("name", "number"), [("unpublished", 1), ("unpublish_refused", 1), ("unpublish_refused", 2)]
)
async def test_unpublishing_another_file_fails_at_that_call(name, number, tmp_path):
    scenario = shrunk(SCENARIOS["2.0.1"][f"v201.firmware.{name}"], within=3)
    csms = nth_unpublish_changed(number, checksum=OTHER_CHECKSUM)
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "fail", result.reason
    assert result.reason.startswith("1 call(s) of UnpublishFirmware arrived, none matched")
    assert "checksum" in result.reason, result.reason
    assert adapter.calls("UnpublishFirmware", "from_csms") == number


@pytest.mark.parametrize("name", UNPUBLISHING)
async def test_a_csms_that_unpublishes_only_what_it_had_published_passes(name, tmp_path):
    scenario = SCENARIOS["2.0.1"][f"v201.firmware.{name}"]
    announced: dict[int, str] = {}
    published: set[str] = set()

    async def keeps_a_list(station):
        correct_call, correct_reply = station._csms_calls, station.default_reply

        def calls(action, payload):
            if action == "PublishFirmware":
                announced[payload["requestId"]] = payload["checksum"]
            if action != "UnpublishFirmware" or payload["checksum"] in published:
                correct_call(action, payload)

        def reply_for(action, payload):
            if action == PUBLISH_STATUS and payload["status"] == "Published":
                published.add(announced[payload["requestId"]])
            return correct_reply(action, payload)

        station._csms_calls, station.reply_for = calls, reply_for

    adapter = FakeAdapter(keeps_a_list, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "pass", result.reason
    assert published


@pytest.mark.parametrize("action", ["PublishFirmware", "UnpublishFirmware"])
@pytest.mark.parametrize("name", UNPUBLISHING)
async def test_a_csms_that_writes_the_checksum_in_another_case_passes(name, action, tmp_path):
    """A checksum is an identifierString, so its case carries nothing."""
    scenario = SCENARIOS["2.0.1"][f"v201.firmware.{name}"]
    csms = call_changed(action, lambda p: {**p, "checksum": p["checksum"].upper()})
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "pass", result.reason
    sent = {
        json.loads(text)[3]["checksum"]
        for station in adapter.stations.values()
        for direction, text in station.emitted
        if direction == "from_csms" and '"checksum"' in text
    }
    assert len(sent) == 2 and len({c.lower() for c in sent}) == 1, sent


@pytest.mark.parametrize("name", UNPUBLISHING)
async def test_an_unpublish_made_at_connect_does_not_count(name, tmp_path):
    scenario = shrunk(SCENARIOS["2.0.1"][f"v201.firmware.{name}"])
    payload = own_call("UnpublishFirmware", "unpublish_firmware")

    async def calls_at_connect(station):
        station._csms_calls("UnpublishFirmware", payload)

    adapter = FakeAdapter(calls_at_connect, queue_dir=tmp_path)
    hooks = fake_hooks(scenario, "v201", tmp_path) | {"unpublish_firmware": "true"}
    result = await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "fail", result.reason
    assert "did not call UnpublishFirmware" in result.reason, result.reason


@pytest.mark.parametrize("hook", ["publish_firmware", "unpublish_firmware"])
@pytest.mark.parametrize("name", UNPUBLISHING)
async def test_unpublishing_needs_both_hooks(name, hook):
    scenario = SCENARIOS["2.0.1"][f"v201.firmware.{name}"]
    result = await run_scenario(
        scenario, FakeAdapter(), spec("2.0.1"), profile(**{hook: "true"}), False, timing=FAST
    )
    assert result.status == "skipped", (result.status, result.reason)
    missing = ({"publish_firmware", "unpublish_firmware"} - {hook}).pop()
    assert f"hooks.{missing}" in result.reason, result.reason


# -- certificates and customer data --------------------------------------------------------


def listed(*types):
    """A GetInstalledCertificateIds that asks for these types, or for every type when none."""
    return call_changed(
        "GetInstalledCertificateIds",
        lambda p: {
            **without(p, "certificateType"),
            **({"certificateType": list(types)} if types else {}),
        },
    )


def installed_as(certificate_type: str):
    return of_type("InstallCertificate", certificate_type)


def empty_certificate():
    return call_changed("InstallCertificate", lambda p: {**p, "certificate": ""})


def customer(**changes):
    return call_changed("CustomerInformation", lambda p: {**p, **changes})


def customer_without(field: str):
    return call_changed("CustomerInformation", lambda p: without(p, field))


def silent_on_part(number: int = 0):
    return silent_on("NotifyCustomerInformation", lambda p: p["seqNo"] == number)


CSMS_ROOT = "CSMSRootCertificate"
V2G_ROOT = "V2GRootCertificate"
MO_ROOT = "MORootCertificate"
V2G_CHAIN = "V2GCertificateChain"
OTHER_TOKEN = {"idToken": "SOMEBODY-ELSE", "type": "ISO14443"}
CUSTOMER_HASH = {
    "hashAlgorithm": "SHA256",
    "issuerNameHash": "00",
    "issuerKeyHash": "00",
    "serialNumber": "1",
}

#: The invented customer certificate of the hook clear_and_report_customer_certificate.
NAMED_CERTIFICATE = {
    "hashAlgorithm": "SHA256",
    "issuerNameHash": "24683579" * 8,
    "issuerKeyHash": "97531864" * 8,
    "serialNumber": "7001",
}


def certificate_of_customer(**changes):
    return call_changed(
        "CustomerInformation",
        lambda p: {**p, "customerCertificate": {**p["customerCertificate"], **changes}},
    )


DELETE_FAULTS = (
    certificate_changed(serialNumber="9999"),
    # The serial number of one reported certificate with the hashes of the other.
    certificate_changed(serialNumber="1002"),
    certificate_changed(hashAlgorithm="SHA256"),
    certificate_changed(issuerNameHash="24682468" * 12),
    certificate_changed(issuerKeyHash="13571357" * 12),
    listed(CSMS_ROOT),
)

V2X_HOOK_CASES += [
    (f"v201.certificates.{name}", case)
    for name, cases in (
        ("install_csms_root", (
            installed_as(MANUFACTURER_ROOT), empty_certificate(),
            no_answer_after("status", "Accepted"),
        )),
        ("install_manufacturer_root", (
            installed_as(CSMS_ROOT), empty_certificate(), no_answer_after("status", "Accepted"),
        )),
        ("install_failed", (
            installed_as(MANUFACTURER_ROOT), empty_certificate(),
            no_answer_after("status", "Failed"),
        )),
        ("list_csms_root", (
            listed(MANUFACTURER_ROOT), listed(), no_answer_after("status", "Accepted"),
        )),
        ("list_manufacturer_root", (
            listed(CSMS_ROOT), listed(), no_answer_after("status", "Accepted"),
        )),
        ("list_two_types", (
            listed(CSMS_ROOT), listed(MANUFACTURER_ROOT), listed(),
            no_answer_after("status", "Accepted"),
        )),
        ("list_all", (
            listed(CSMS_ROOT),
            listed("V2GRootCertificate", "MORootCertificate", CSMS_ROOT, MANUFACTURER_ROOT),
            no_answer_after("status", "Accepted"),
        )),
        ("list_none_found", (
            listed(MANUFACTURER_ROOT), listed(), no_answer_after("status", "NotFound"),
        )),
        ("install_v2g_root", (
            installed_as(MO_ROOT), empty_certificate(), no_answer_after("status", "Accepted"),
        )),
        ("install_mo_root", (
            installed_as(V2G_ROOT), empty_certificate(), no_answer_after("status", "Accepted"),
        )),
        ("list_v2g_root", (
            listed(V2G_CHAIN), listed(MO_ROOT), listed(), no_answer_after("status", "Accepted"),
        )),
        ("list_v2g_chain", (
            listed(V2G_ROOT), listed(), no_answer_after("status", "Accepted"),
        )),
        ("list_mo_root", (
            listed(V2G_ROOT), listed(), no_answer_after("status", "Accepted"),
        )),
        ("delete", (*DELETE_FAULTS, no_heartbeat_once_answered("DeleteCertificate"))),
        ("delete_failed", (*DELETE_FAULTS, no_answer_after("status", "Failed"))),
    )
    for case in cases
]


def wrong_reference():
    """Faults in how a CustomerInformation names its customer by token."""
    return (
        customer_without("idToken"),
        customer(idToken=OTHER_TOKEN),
        customer(customerIdentifier="OTS-CUSTOMER-0001"),
        customer(customerCertificate=CUSTOMER_HASH),
    )


V2X_HOOK_CASES += [
    (f"v201.customer_data.{name}", case)
    for name, cases in (
        ("reported", (
            customer(clear=True), customer(report=False), *wrong_reference(),
            silent_on_part(0), silent_on_part(1),
        )),
        ("nothing_to_report", (
            customer(clear=True), customer(report=False), *wrong_reference(), silent_on_part(),
        )),
        ("refused", (
            customer(clear=True), customer(report=False), *wrong_reference(),
            no_answer_after("status", "Rejected"),
        )),
        ("cleared_and_reported", (
            customer(clear=False), customer(report=False), *wrong_reference(),
            silent_on_part(0), silent_on_part(1),
        )),
        ("nothing_to_clear", (
            customer(clear=False), customer(report=False), *wrong_reference(), silent_on_part(),
        )),
        ("cleared_silently", (
            customer(clear=False), customer(report=True), *wrong_reference(), silent_on_part(),
        )),
        ("by_identifier", (
            customer(clear=False), customer(report=False),
            customer_without("customerIdentifier"),
            customer(customerIdentifier="OTS-CUSTOMER-9999"),
            customer(idToken=OTHER_TOKEN),
            customer(customerCertificate=CUSTOMER_HASH),
            silent_on_part(),
        )),
        ("by_certificate", (
            customer(clear=False), customer(report=False),
            customer_without("customerCertificate"),
            certificate_of_customer(hashAlgorithm="SHA384"),
            certificate_of_customer(issuerNameHash="97531864" * 8),
            certificate_of_customer(issuerKeyHash="24683579" * 8),
            certificate_of_customer(serialNumber="7002"),
            customer(idToken=OTHER_TOKEN),
            customer(customerIdentifier="OTS-CUSTOMER-0001"),
            silent_on_part(),
        )),
    )
    for case in cases
]


async def test_a_csms_that_stops_serving_after_accepted_fails_at_the_heartbeat(tmp_path):
    scenario = SCENARIOS["2.0.1"]["v201.provisioning.network_profile"]
    csms = no_answer_after("status", "Accepted")
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "fail", result.reason
    assert result.reason.startswith("Heartbeat was answered with CallError"), result.reason


#: Only the request for Operative is wrong: the connector one loses the connector, the station one
#: names an EVSE.
OPERATIVE_FAULTS = [
    (f"v201.availability.{name}", change, reason)
    for name, change, reason in (
        ("connector_cycle", whole_evse, "evse.connectorId: missing"),
        ("connector_busy", whole_evse, "evse.connectorId: missing"),
        ("station_cycle", on_an_evse, "evse: expected nothing"),
        ("station_busy", on_an_evse, "evse: expected nothing"),
    )
]


@pytest.mark.parametrize(("scenario_id", "change", "reason"), OPERATIVE_FAULTS)
async def test_a_wrong_operative_request_fails_at_that_call(scenario_id, change, reason, tmp_path):
    scenario = shrunk(SCENARIOS["2.0.1"][scenario_id], within=3)
    csms = availability_changed(
        lambda p: change(p) if p["operationalStatus"] == "Operative" else p
    )
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "fail", result.reason
    assert result.reason.startswith("1 call(s) of ChangeAvailability arrived, none matched")
    assert reason in result.reason, result.reason
    # Both requests were made, so the run got past the Inoperative one.
    assert adapter.calls("ChangeAvailability", "from_csms") == 2


def own_call(action: str, hook: str, version: str = "v201") -> dict:
    """The payload the fake CSMS would send for ``hook``, for a call it makes by itself."""
    from acceptance.common import HOOKS

    command = {"action": action, "param": HOOKS[version][hook][1]}
    return _csms_call(version, command, None)[1]


V2X_OWN_CALLS = [
    (f"v201.provisioning.{name}", action, hook)
    for name, action, hook in (
        ("get_variables_many", "GetVariables", "get_variables_many"),
        ("set_variables_many", "SetVariables", "set_variables_many"),
        ("report_configuration", "GetBaseReport", "get_report_configuration"),
        ("report_full", "GetBaseReport", "get_report_full"),
        ("report_summary", "GetBaseReport", "get_base_report"),
        ("reset_evse", "Reset", "reset_evse_on_idle"),
        ("reset_evse_waits", "Reset", "reset_evse_on_idle"),
        ("reset_evse_immediate", "Reset", "reset_evse_immediate"),
        ("network_profile", "SetNetworkProfile", "set_network_profile"),
        ("network_profile_failed", "SetNetworkProfile", "set_network_profile"),
    )
] + [("v201.diagnostics.security_log", "GetLog", "get_security_log")]
V2X_OWN_CALLS += [
    (f"v201.{name}", action, hook)
    for name, action, hook in (
        ("remote_control.trigger_meter_values", "TriggerMessage", "trigger_meter_values"),
        ("remote_control.trigger_meter_values_all", "TriggerMessage", "trigger_meter_values_all"),
        ("remote_control.trigger_transaction_event", "TriggerMessage", "trigger_transaction_event"),
        (
            "remote_control.trigger_transaction_event_all",
            "TriggerMessage",
            "trigger_transaction_event_all",
        ),
        ("remote_control.trigger_log_status", "TriggerMessage", "trigger_log_status"),
        ("remote_control.trigger_firmware_status", "TriggerMessage", "trigger_firmware_status"),
        ("availability.connector_cycle", "ChangeAvailability", "change_connector_inoperative"),
        ("availability.station_cycle", "ChangeAvailability", "change_station_inoperative"),
        ("availability.connector_busy", "ChangeAvailability", "change_connector_inoperative"),
        ("availability.station_busy", "ChangeAvailability", "change_station_inoperative"),
        ("transactions.status_ongoing_queued", "GetTransactionStatus", "get_transaction_status"),
        ("transactions.status_ongoing", "GetTransactionStatus", "get_transaction_status"),
        ("transactions.status_ended_queued", "GetTransactionStatus", "get_transaction_status"),
        (
            "transactions.status_station_queued",
            "GetTransactionStatus",
            "get_transaction_status_all",
        ),
        ("transactions.status_station", "GetTransactionStatus", "get_transaction_status_all"),
    )
]


V2X_OWN_CALLS += [
    (f"v201.firmware.{name}", "UpdateFirmware", hook)
    for name, hook in (
        ("installed", "update_firmware"),
        ("install_scheduled", "update_firmware_install_later"),
        ("download_scheduled", "update_firmware_download_later"),
        ("certificate_revoked", "update_firmware"),
        ("certificate_invalid", "update_firmware"),
        ("signature_invalid", "update_firmware"),
        ("download_failed", "update_firmware"),
        ("verification_failed", "update_firmware"),
        ("installation_failed", "update_firmware"),
        ("replaced", "update_firmware"),
        ("not_replaced", "update_firmware"),
        ("waits_for_transaction", "update_firmware"),
    )
]


V2X_OWN_CALLS += [
    (f"v201.firmware.{name}", action, hook)
    for name, action, hook in (
        ("published", "PublishFirmware", "publish_firmware"),
        ("publish_checksum_invalid", "PublishFirmware", "publish_firmware"),
        ("publish_failed", "PublishFirmware", "publish_firmware"),
        ("publish_download_failed", "PublishFirmware", "publish_firmware"),
        ("unpublished", "PublishFirmware", "publish_firmware"),
        ("unpublish_refused", "PublishFirmware", "publish_firmware"),
    )
]


V2X_OWN_CALLS += [
    ("v201.certificates.install_csms_root", "InstallCertificate", "install_csms_root"),
    (
        "v201.certificates.install_manufacturer_root",
        "InstallCertificate",
        "install_manufacturer_root",
    ),
    ("v201.certificates.install_failed", "InstallCertificate", "install_csms_root"),
    ("v201.certificates.list_csms_root", "GetInstalledCertificateIds", "list_csms_root"),
    (
        "v201.certificates.list_manufacturer_root",
        "GetInstalledCertificateIds",
        "list_manufacturer_root",
    ),
    (
        "v201.certificates.list_two_types",
        "GetInstalledCertificateIds",
        "list_two_certificate_types",
    ),
    ("v201.certificates.list_all", "GetInstalledCertificateIds", "list_all_certificates"),
    ("v201.certificates.list_none_found", "GetInstalledCertificateIds", "list_csms_root"),
    ("v201.certificates.delete", "GetInstalledCertificateIds", "list_manufacturer_root"),
    ("v201.certificates.install_v2g_root", "InstallCertificate", "install_v2g_root"),
    ("v201.certificates.install_mo_root", "InstallCertificate", "install_mo_root"),
    ("v201.certificates.list_v2g_root", "GetInstalledCertificateIds", "list_v2g_root"),
    ("v201.certificates.list_v2g_chain", "GetInstalledCertificateIds", "list_v2g_chain"),
    ("v201.certificates.list_mo_root", "GetInstalledCertificateIds", "list_mo_root"),
    ("v201.certificates.delete_failed", "GetInstalledCertificateIds", "list_manufacturer_root"),
    ("v201.customer_data.reported", "CustomerInformation", "report_customer"),
    ("v201.customer_data.nothing_to_report", "CustomerInformation", "report_customer"),
    ("v201.customer_data.refused", "CustomerInformation", "report_customer"),
    ("v201.customer_data.cleared_and_reported", "CustomerInformation", "clear_and_report_customer"),
    ("v201.customer_data.nothing_to_clear", "CustomerInformation", "clear_and_report_customer"),
    ("v201.customer_data.cleared_silently", "CustomerInformation", "clear_customer"),
    ("v201.customer_data.by_identifier", "CustomerInformation", "clear_and_report_customer_id"),
    (
        "v201.customer_data.by_certificate",
        "CustomerInformation",
        "clear_and_report_customer_certificate",
    ),
]


@pytest.mark.parametrize(
    ("scenario_id", "action", "hook"),
    V2X_OWN_CALLS
    + [
        (i.replace("v201.", "v21.", 1), action, hook)
        for i, action, hook in V2X_OWN_CALLS
        if i.replace("v201.", "v21.", 1) in OWN_FILE_V21
    ],
)
async def test_a_call_the_csms_makes_at_connect_does_not_count_for_a_2_x_hook(
    scenario_id, action, hook
):
    ocpp = "2.1" if scenario_id.startswith("v21.") else "2.0.1"
    scenario = shrunk(SCENARIOS[ocpp][scenario_id])
    payload = own_call(action, hook)

    async def calls_at_connect(station):
        station._csms_calls(action, payload)

    adapter = FakeAdapter(calls_at_connect)
    hooks = {s.hook: "true" for s in scenario.steps if type(s).__name__ == "Trigger"}
    assert hook in hooks
    result = await run_scenario(
        scenario, adapter, spec(ocpp), profile(**hooks), False, timing=FAST
    )
    assert adapter.calls(action, "from_csms") == 1
    assert result.status == "fail", result.reason
    assert f"did not call {action}" in result.reason


@pytest.mark.parametrize("status", ["Accepted", "Invalid", "Expired", "Unknown"])
async def test_a_csms_may_let_the_token_lapse_with_a_remote_start_no_cable_followed(
    status, tmp_path
):
    scenario = SCENARIOS["2.0.1"]["v201.remote_control.request_start_no_plug"]
    csms = broken("Authorize", lambda r: {"idTokenInfo": {"status": status}})
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "pass", result.reason


# -- local list and reservation (OCPP 2.0.1) -----------------------------------------

LIST_GROUP = {"idToken": "PARENT-1", "type": "Central"}
PAST = "2020-01-01T00:00:00.000Z"
OTHER_DRIVER = {"idToken": "SOMEBODY-ELSE", "type": "ISO14443"}


def fields_changed(action: str, **changed):
    """``action`` with fields of its own; ``None`` leaves a field out."""

    def change(payload):
        merged = {**payload, **changed}
        return {k: v for k, v in merged.items() if v is not None}

    return call_changed(action, change)


def list_changed(**changed):
    return fields_changed("SendLocalList", **changed)


def reservation(**changed):
    return fields_changed("ReserveNow", **changed)


def list_entries(change):
    """A SendLocalList whose entries pass through ``change``; ``None`` drops an entry."""

    def rewrite(payload):
        entries = [change(e) for e in payload["localAuthorizationList"]]
        return {**payload, "localAuthorizationList": [e for e in entries if e is not None]}

    return call_changed("SendLocalList", rewrite)


def entry_info(token=None, **info):
    """Entries (only the one of ``token``, when given) with other ``idTokenInfo`` fields."""

    def change(entry):
        if token is not None and entry["idToken"]["idToken"] != token:
            return entry
        merged = {**entry.get("idTokenInfo", {}), **info}
        return {**entry, "idTokenInfo": {k: v for k, v in merged.items() if v is not None}}

    return list_entries(change)


def entry_without_info(entry):
    return {"idToken": entry["idToken"]}


def entry_of_another_token(entry):
    return {**entry, "idToken": {**entry["idToken"], "idToken": "SOMEBODY-ELSE"}}


def entry_of_another_type(entry):
    return {**entry, "idToken": {**entry["idToken"], "type": "Central"}}


def without_entry(token):
    return list_entries(lambda e: None if e["idToken"]["idToken"] == token else e)


def wrong_reservation():
    """Faults every reservation for the valid token has in common."""
    return (reservation(expiryDateTime=PAST), reservation(idToken=OTHER_DRIVER))


def refuses_the_reserved_transaction():
    return broken(
        "TransactionEvent",
        lambda r: {"idTokenInfo": {"status": "Invalid"}},
        lambda p: "reservationId" in p,
    )


def no_answer_to_the_reserved_transaction():
    return broken("TransactionEvent", lambda r: None, lambda p: "reservationId" in p)


def refuses_the_report(status: str):
    return broken(
        "ReservationStatusUpdate",
        lambda r: None,
        lambda p: p["reservationUpdateStatus"] == status,
    )


def refuses_the_token_after_report(status: str):
    """Once the reservation is reported over, the CSMS no longer accepts the token."""

    def change(action, payload, reply, seen):
        reported = any(
            a == "ReservationStatusUpdate" and p["reservationUpdateStatus"] == status
            for a, p in seen
        )
        if reported and action == "Authorize":
            return {"idTokenInfo": {"status": "Invalid"}}
        return reply

    return stateful(change)


def sibling_answer(action: str, change, when=lambda payload: True):
    """The answer to ``action`` for the second token of the group has its idTokenInfo changed."""
    return broken(
        action,
        lambda r: {**r, "idTokenInfo": change(r["idTokenInfo"])},
        lambda p: (p.get("idToken") or {}).get("idToken") == SIBLING and when(p),
    )


def foreign_group(info):
    return {**info, "groupIdToken": {"idToken": "OTHER-GROUP", "type": "Central"}}


V2X_HOOK_CASES += [
    (f"v201.authorization.local_list_{name}", case)
    for name, cases in (
        ("full", (
            list_changed(updateType="Differential"), list_entries(entry_without_info),
            list_entries(entry_of_another_token), list_entries(entry_of_another_type),
            entry_info(status="Invalid"), no_answer_after("status", "Accepted"),
        )),
        ("update", (
            list_changed(updateType="Full"), list_entries(entry_without_info),
            list_entries(entry_of_another_token), entry_info(status="Blocked"),
            no_answer_after("status", "Accepted"),
        )),
        ("remove", (
            list_changed(updateType="Full"), entry_info(status="Accepted"),
            list_entries(entry_of_another_token), no_answer_after("status", "Accepted"),
        )),
        ("emptied", (
            list_changed(updateType="Differential"),
            list_changed(localAuthorizationList=[
                {"idToken": {"idToken": VALID, "type": "ISO14443"},
                 "idTokenInfo": {"status": "Accepted"}},
            ]),
            no_answer_after("status", "Accepted"),
        )),
        ("group", (
            entry_info(groupIdToken=None),
            entry_info(VALID, groupIdToken={**LIST_GROUP, "idToken": "OTHER-GROUP"}),
            entry_info(SIBLING, groupIdToken={**LIST_GROUP, "idToken": "OTHER-GROUP"}),
            entry_info(groupIdToken={**LIST_GROUP, "type": "ISO14443"}),
            sibling_answer("TransactionEvent", retyped_group),
            entry_info(SIBLING, status="Invalid"), without_entry(SIBLING), without_entry(VALID),
            sibling_answer("TransactionEvent", no_group),
            sibling_answer("TransactionEvent", refused),
        )),
        ("blocked", (
            entry_info(status="Accepted"), list_entries(entry_of_another_token),
            list_entries(entry_without_info),
            token_answer(accepted, BLOCKED, "Authorize"),
        )),
    )
    for case in cases
]


V2X_HOOK_CASES += [
    (f"v201.reservation.{name}", case)
    for name, cases in (
        ("used", (
            *wrong_reservation(), reservation(evseId=2), reservation(evseId=None),
            reservation(idToken={"idToken": VALID, "type": "Central"}),
            refuses_the_reserved_transaction(), no_answer_to_the_reserved_transaction(),
        )),
        ("expired", (
            *wrong_reservation(), reservation(evseId=2), refuses_the_report("Expired"),
            refuses_the_token_after_report("Expired"),
        )),
        ("any_evse", (
            *wrong_reservation(), reservation(evseId=1), refuses_the_reserved_transaction(),
            no_answer_to_the_reserved_transaction(),
        )),
        ("connector_type", (
            *wrong_reservation(), reservation(evseId=1), reservation(connectorType=None),
            refuses_the_reserved_transaction(), no_answer_to_the_reserved_transaction(),
        )),
        ("cancelled", (
            *wrong_reservation(),
            call_changed("CancelReservation", lambda p: {"reservationId": p["reservationId"] + 1}),
            no_answer_after("status", "Accepted"),
        )),
        ("used_by_group", (
            *wrong_reservation(), reservation(groupIdToken=None),
            reservation(groupIdToken={"idToken": "OTHER-GROUP", "type": "Central"}),
            reservation(groupIdToken={**LIST_GROUP, "type": "ISO14443"}),
            sibling_answer("Authorize", retyped_group),
            sibling_answer("Authorize", refused), sibling_answer("Authorize", no_group),
            sibling_answer("TransactionEvent", foreign_group),
            sibling_answer("TransactionEvent", refused, lambda p: "reservationId" in p),
        )),
        ("removed_on_fault", (
            *wrong_reservation(), reservation(evseId=2), refuses_the_report("Removed"),
            refuses_the_token_after_report("Removed"),
        )),
        ("refused", (
            reservation(evseId=2), reservation(idToken=OTHER_DRIVER),
            reservation(expiryDateTime=PAST), no_answer_after("status", "Rejected"),
        )),
    )
    for case in cases
]


V2X_OWN_CALLS += [
    (f"v201.authorization.local_list_{name}", "SendLocalList", f"send_local_list_{hook}")
    for name, hook in (
        ("full", "full"), ("update", "differential"), ("remove", "remove"), ("emptied", "empty"),
        ("group", "group"), ("blocked", "blocked"),
    )
] + [
    (f"v201.reservation.{name}", "ReserveNow", hook)
    for name, hook in (
        ("used", "reserve_now"), ("expired", "reserve_now_short"),
        ("any_evse", "reserve_now_station"), ("connector_type", "reserve_now_connector_type"),
        ("cancelled", "reserve_now"), ("used_by_group", "reserve_now_parent"),
        ("removed_on_fault", "reserve_now"), ("refused", "reserve_now"),
    )
]


def set_profile(change, when=lambda p: True):
    """A CSMS whose SetChargingProfile payload is changed: ``change(evse, profile)`` alters the
    two in place."""

    def apply(payload):
        if not when(payload):
            return payload
        changed = copy.deepcopy(payload)
        change(changed, changed["chargingProfile"])
        return changed

    return call_changed("SetChargingProfile", apply)


def on_evse(evse: int, when=lambda p: True):
    return set_profile(lambda p, profile: p.update(evseId=evse), when)


def profile_value(when=lambda p: True, **changes):
    return set_profile(lambda p, profile: profile.update(changes), when)


def profile_missing(field: str, when=lambda p: True):
    return set_profile(lambda p, profile: profile.pop(field), when)


def schedule_value(when=lambda p: True, **changes):
    return set_profile(lambda p, profile: profile["chargingSchedule"][0].update(changes), when)


def schedule_missing(field: str, when=lambda p: True):
    return set_profile(lambda p, profile: profile["chargingSchedule"][0].pop(field), when)


def of_purpose(purpose: str):
    return lambda p: p["chargingProfile"]["chargingProfilePurpose"] == purpose


LATE_PERIOD = [{"startPeriod": 60, "limit": 16}]
EARLY = "2020-01-01T00:00:00.000Z"


def on_the_second_send(change):
    """A CSMS whose second SetChargingProfile is changed; the first is as it should be."""

    async def script(station):
        correct = station._csms_calls
        sent = []

        def calls(called, payload):
            if called == "SetChargingProfile":
                sent.append(called)
                if len(sent) == 2:
                    payload = copy.deepcopy(payload)
                    change(payload, payload["chargingProfile"])
            correct(called, payload)

        station._csms_calls = calls

    return script


def clears_before_it_sets(clears_when_asked: bool):
    """Drops the older profile before each set; it may ignore the request to clear."""

    async def script(station):
        correct = station._csms_calls

        def calls(called, payload):
            if called == "ClearChargingProfile" and not clears_when_asked:
                return
            if called == "SetChargingProfile":
                number = payload["chargingProfile"]["id"]
                correct("ClearChargingProfile", {"chargingProfileId": number})
            correct(called, payload)

        station._csms_calls = calls

    return script


def wrong_default_profile():
    return (
        profile_value(chargingProfilePurpose="ChargingStationMaxProfile"),
        profile_value(transactionId="tx-1"),
        schedule_value(chargingSchedulePeriod=LATE_PERIOD),
        schedule_value(startSchedule=EARLY),  # a relative profile has none
        profile_value(chargingProfileKind="Absolute"),  # an absolute one needs one
    )


V2X_HOOK_CASES += [
    (f"v201.smart_charging.{name}", case)
    for name, cases in (
        ("default_profile", (*wrong_default_profile(), on_evse(2), on_evse(0))),
        ("default_profile_all", (*wrong_default_profile(), on_evse(1))),
        ("station_maximum", (
            on_evse(1, of_purpose("ChargingStationMaxProfile")),
            profile_value(of_purpose("ChargingStationMaxProfile"), chargingProfileKind="Relative"),
            schedule_missing("startSchedule", of_purpose("ChargingStationMaxProfile")),
            schedule_value(of_purpose("ChargingStationMaxProfile"),
                           chargingSchedulePeriod=LATE_PERIOD),
            profile_value(of_purpose("ChargingStationMaxProfile"), transactionId="tx-1"),
            on_evse(2, of_purpose("TxDefaultProfile")),
            profile_value(
                of_purpose("TxDefaultProfile"), chargingProfilePurpose="ChargingStationMaxProfile"
            ),
        )),
        ("recurring_profile", (
            profile_value(chargingProfileKind="Absolute"), profile_missing("recurrencyKind"),
            schedule_missing("startSchedule"), schedule_value(chargingSchedulePeriod=LATE_PERIOD),
            profile_value(chargingProfilePurpose="ChargingStationMaxProfile"),
            profile_value(transactionId="tx-1"), on_evse(2),
        )),
        ("transaction_profile", (
            profile_value(transactionId="tx-other"), profile_missing("transactionId"),
            profile_value(chargingProfilePurpose="TxDefaultProfile"), on_evse(0), on_evse(2),
            schedule_value(chargingSchedulePeriod=LATE_PERIOD),
            schedule_value(startSchedule=EARLY),
            broken("TransactionEvent", lambda r: INVALID_ANSWER, lambda p: "idToken" in p),
            no_answer_after("status", "Accepted"),
        )),
        ("profile_refused", (
            profile_value(transactionId="tx-other"), on_evse(0),
            profile_value(chargingProfilePurpose="TxDefaultProfile"),
            no_answer_after("status", "Rejected"),
        )),
        ("profile_replaced", (
            set_profile(lambda p, profile: profile.update(id=profile["id"] + 1)),
            on_evse(2), profile_value(chargingProfilePurpose="ChargingStationMaxProfile"),
            no_answer_after("status", "Accepted"),
            on_the_second_send(lambda p, profile: p.update(evseId=2)),
        )),
    )
    for case in cases
]


V2X_OWN_CALLS += [
    (f"v201.smart_charging.{name}", "SetChargingProfile", hook)
    for name, hook in (
        ("default_profile", "set_default_profile"),
        ("default_profile_all", "set_default_profile_all"),
        ("station_maximum", "set_default_profile"),
        ("recurring_profile", "set_recurring_profile"),
        ("transaction_profile", "set_transaction_profile"),
        ("profile_refused", "set_transaction_profile"),
        ("profile_replaced", "set_default_profile"),
    )
]


def clear_criteria(**changes):
    """A CSMS whose ClearChargingProfile criteria differ; ``None`` leaves a field out."""

    def change(payload):
        criteria = {**payload["chargingProfileCriteria"], **changes}
        kept = {k: v for k, v in criteria.items() if v is not None}
        return {**payload, "chargingProfileCriteria": kept}

    return call_changed("ClearChargingProfile", change)


def wrong_criteria():
    return (
        clear_criteria(chargingProfilePurpose="ChargingStationMaxProfile"),
        clear_criteria(chargingProfilePurpose=None),
        clear_criteria(stackLevel=None),
        call_changed("ClearChargingProfile", lambda p: {**p, "chargingProfileId": 1}),
        call_changed("ClearChargingProfile", lambda p: {"chargingProfileId": 1}),
    )


V2X_HOOK_CASES += [
    (f"v201.smart_charging.{name}", case)
    for name, cases in (
        ("cleared_by_id", (
            call_changed(
                "ClearChargingProfile",
                lambda p: {"chargingProfileId": p["chargingProfileId"] + 1},
            ),
            call_changed(
                "ClearChargingProfile",
                lambda p: {"chargingProfileCriteria": {"stackLevel": 0}},
            ),
            on_evse(2),
            no_answer_after("status", "Accepted"),
        )),
        ("cleared_by_criteria", (*wrong_criteria(), no_answer_after("status", "Accepted"))),
        ("nothing_to_clear", (*wrong_criteria(), no_answer_after("status", "Unknown"))),
    )
    for case in cases
]


V2X_OWN_CALLS += [
    ("v201.smart_charging.cleared_by_id", "SetChargingProfile", "set_default_profile"),
    (
        "v201.smart_charging.cleared_by_criteria",
        "ClearChargingProfile",
        "clear_charging_profile_criteria",
    ),
    (
        "v201.smart_charging.nothing_to_clear",
        "ClearChargingProfile",
        "clear_charging_profile_criteria",
    ),
]


def request_changed(action: str, **changes):
    """``call_changed`` for top-level fields; ``None`` leaves a field out."""

    def change(payload):
        changed = {**payload, **changes}
        return {k: v for k, v in changed.items() if v is not None}

    return call_changed(action, change)


def criteria_sent(**changes):
    """A CSMS whose GetChargingProfiles criteria differ; ``None`` leaves a field out."""

    def change(payload):
        criteria = {**payload["chargingProfile"], **changes}
        kept = {k: v for k, v in criteria.items() if v is not None}
        return {**payload, "chargingProfile": kept}

    return call_changed("GetChargingProfiles", change)


def refuses_the_report(when=lambda p: True):
    return broken("ReportChargingProfiles", lambda r: None, when)


def start_profile(change):
    """A CSMS whose RequestStartTransaction profile is changed in place by ``change``."""

    def apply(payload):
        changed = copy.deepcopy(payload)
        change(changed["chargingProfile"])
        return changed

    return call_changed("RequestStartTransaction", apply)


V2X_HOOK_CASES += [
    (f"v201.smart_charging.{name}", case)
    for name, cases in (
        ("profiles_of_station", (
            request_changed("GetChargingProfiles", evseId=1),
            request_changed("GetChargingProfiles", evseId=None),
            criteria_sent(chargingProfilePurpose="TxDefaultProfile"),
            criteria_sent(chargingProfileId=[1]),
            refuses_the_report(),
            no_heartbeat_once_answered("GetChargingProfiles"),
        )),
        ("profiles_of_evse", (
            request_changed("GetChargingProfiles", evseId=0),
            criteria_sent(chargingProfilePurpose="ChargingStationMaxProfile"),
            criteria_sent(stackLevel=0),
            criteria_sent(chargingLimitSource=["CSO"]),
            refuses_the_report(lambda p: p.get("tbc") is True),
            refuses_the_report(lambda p: p.get("tbc") is False),
        )),
        ("profiles_of_evse_level", (
            criteria_sent(stackLevel=None),
            criteria_sent(chargingProfilePurpose=None),
            request_changed("GetChargingProfiles", evseId=2),
            refuses_the_report(),
        )),
        ("profiles_by_id", (
            criteria_sent(chargingProfileId=None, chargingProfilePurpose="TxDefaultProfile"),
            request_changed("GetChargingProfiles", evseId=1),
            criteria_sent(stackLevel=0),
            criteria_sent(chargingProfilePurpose="TxDefaultProfile"),
            criteria_sent(chargingLimitSource=["CSO"]),
            refuses_the_report(),
        )),
        ("profiles_by_source", (
            criteria_sent(chargingLimitSource=["CSO"]),
            criteria_sent(chargingLimitSource=None, stackLevel=0),
            criteria_sent(chargingProfileId=[1]),
            criteria_sent(stackLevel=0),
            criteria_sent(chargingProfilePurpose="TxDefaultProfile"),
            request_changed("GetChargingProfiles", evseId=0),
            refuses_the_report(),
        )),
        ("start_with_profile", (
            start_profile(lambda p: p.update(chargingProfilePurpose="TxDefaultProfile")),
            start_profile(lambda p: p.update(transactionId="tx-1")),
            start_profile(lambda p: p.update(chargingProfileKind="Absolute")),
            start_profile(
                lambda p: p["chargingSchedule"][0].update(chargingSchedulePeriod=LATE_PERIOD)
            ),
            request_changed("RequestStartTransaction", chargingProfile=None),
            request_changed("RequestStartTransaction", evseId=None),
            broken("TransactionEvent", lambda r: INVALID_ANSWER, lambda p: p.get("seqNo") == 0),
            broken("TransactionEvent", lambda r: None, lambda p: p.get("eventType") == "Ended"),
        )),
        ("composite_schedule", (
            request_changed("GetCompositeSchedule", evseId=0),
            no_heartbeat_once_answered("GetCompositeSchedule"),
        )),
        ("composite_schedule_station", (
            request_changed("GetCompositeSchedule", evseId=1),
            no_heartbeat_once_answered("GetCompositeSchedule"),
        )),
    )
    for case in cases
]


V2X_OWN_CALLS += [
    (f"v201.smart_charging.{name}", action, hook)
    for name, action, hook in (
        ("profiles_of_station", "GetChargingProfiles", "get_charging_profiles_station"),
        ("profiles_of_evse", "GetChargingProfiles", "get_charging_profiles_evse"),
        ("profiles_of_evse_level", "GetChargingProfiles", "get_charging_profiles_evse_level"),
        ("profiles_by_id", "GetChargingProfiles", "get_charging_profiles_by_id"),
        ("profiles_by_source", "GetChargingProfiles", "get_charging_profiles_by_source"),
        ("start_with_profile", "RequestStartTransaction", "request_start_with_profile"),
        ("composite_schedule", "GetCompositeSchedule", "get_composite_schedule"),
        ("composite_schedule_station", "GetCompositeSchedule", "get_composite_schedule_station"),
    )
]


V2X_HOOK_CASES += [
    ("v201.smart_charging.external_limit_reported", case)
    for case in (
        broken("NotifyChargingLimit", lambda r: None),
        broken("ClearedChargingLimit", lambda r: None),
        criteria_sent(chargingLimitSource=["CSO"]),
        criteria_sent(chargingProfileId=[1]),
        criteria_sent(stackLevel=0),
        criteria_sent(chargingProfilePurpose="TxDefaultProfile"),
        request_changed("GetChargingProfiles", evseId=1),
        refuses_the_report(),
    )
]


V2X_OWN_CALLS += [
    (
        "v201.smart_charging.external_limit_reported",
        "GetChargingProfiles",
        "get_charging_profiles_by_source",
    )
]


V2X_HOOK_CASES += [
    (f"v201.smart_charging.{name}", case)
    for name, cases in (
        ("csms_renegotiates", (
            broken("NotifyEVChargingSchedule", lambda r: None),
            refuses_the_charging_report(),
            *wrong_vehicle_profile(send=2),
        )),
        ("csms_renegotiates_needs", (
            refuses_the_charging_report(),
            *wrong_vehicle_profile(send=2),
            *wrong_vehicle_profile(send=3),
        )),
    )
    for case in cases
]


@pytest.mark.parametrize("sends", [(), ("Started",)])
@pytest.mark.parametrize("name", ["csms_renegotiates", "csms_renegotiates_needs"])
async def test_a_profile_only_at_the_start_does_not_answer_the_needs(name, sends, tmp_path):
    scenario = shrunk(SCENARIOS["2.0.1"][f"v201.smart_charging.{name}"], within=1)
    hooks = fake_hooks(scenario, "v201", tmp_path)
    adapter = FakeAdapter(vehicle_profiles(*sends), queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "fail"
    assert "did not call SetChargingProfile" in result.reason


async def renegotiates_needs(csms, tmp_path):
    scenario = shrunk(SCENARIOS["2.0.1"]["v201.smart_charging.csms_renegotiates_needs"], within=1)
    hooks = fake_hooks(scenario, "v201", tmp_path)
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    return await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )


@pytest.mark.parametrize("status", ["Accepted", "Rejected"])
async def test_the_profile_of_the_hook_does_not_answer_the_second_needs(status, tmp_path):
    only_the_first = vehicle_profiles("NotifyEVChargingNeeds")
    answers = needs_answered(status, second_needs)

    async def csms(station):
        await only_the_first(station)
        await answers(station)

    result = await renegotiates_needs(csms, tmp_path)
    assert result.status == "fail"
    assert "did not call SetChargingProfile after the last send" in result.reason


@pytest.mark.parametrize("status", ["Accepted", "Rejected", "Processing"])
async def test_a_csms_may_answer_the_second_needs_with_any_status(status, tmp_path):
    result = await renegotiates_needs(needs_answered(status, second_needs), tmp_path)
    assert result.status == "pass", result.reason


@pytest.mark.parametrize("name", ["csms_renegotiates", "csms_renegotiates_needs"])
async def test_the_vehicle_profile_does_not_count_for_the_csms_renegotiation(name, tmp_path):
    scenario = shrunk(SCENARIOS["2.0.1"][f"v201.smart_charging.{name}"], within=1)
    prof = profile(set_transaction_profile="true")
    adapter = FakeAdapter(CsmsBehavior(), queue_dir=tmp_path)
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "fail"
    assert "did not call SetChargingProfile" in result.reason


async def test_the_hook_of_a_csms_renegotiation_gets_the_id_of_the_vehicle_profile(tmp_path):
    scenario = SCENARIOS["2.0.1"]["v201.smart_charging.csms_renegotiates"]
    hooks = fake_hooks(scenario, "v201", tmp_path)
    adapter = FakeAdapter(CsmsBehavior(), queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "pass", result.reason
    queued = [json.loads(line) for line in (tmp_path / "CP1.jsonl").read_text().splitlines()]
    sent = [
        json.loads(text)[3]["chargingProfile"]["id"]
        for station in adapter.stations.values()
        for direction, text in station.emitted
        if direction == "from_csms" and '"SetChargingProfile"' in text
    ]
    assert [int(queued[0]["charging_profile_id"]), sent[1]] == [sent[0], sent[0]]


@pytest.mark.parametrize("status", ["Accepted", "Processing"])
async def test_a_csms_may_send_the_vehicle_profile_before_it_answers(status):
    async def script(station):
        station.after_answer = lambda action, payload: None
        correct = station.default_reply

        def reply_for(called, payload):
            if called != "NotifyEVChargingNeeds":
                return correct(called, payload)
            station.send_vehicle_profile(payload["evseId"])
            return {"status": status}

        station.reply_for = reply_for

    result = await verdict("2.0.1", "v201.smart_charging.ev_renegotiates", script)
    assert result.status == "pass", result.reason


@pytest.mark.parametrize("name", ["ev_schedule", "ev_schedule_over_limit"])
async def test_a_csms_may_reject_the_vehicle_schedule_it_has_read(name):
    csms = broken("NotifyEVChargingSchedule", lambda r: {"status": "Rejected"})
    result = await verdict("2.0.1", f"v201.smart_charging.{name}", csms)
    assert result.status == "pass", result.reason


def fake_hooks(scenario, version: str, queue_dir: Path) -> dict[str, str]:
    """Hook commands that make the fake CSMS send the call each trigger step is for."""
    from acceptance.common import HOOKS  # the hook name -> fake CSMS call table

    hooks = {}
    for step in scenario.steps:
        if type(step).__name__ == "Trigger":
            action, param = HOOKS[version][step.hook]
            hooks[step.hook] = (
                f"FAKE_CSMS_QUEUE={shlex.quote(str(queue_dir))} sh {shlex.quote(str(HOOK))} "
                f"{action} {param}"
            ).strip()
    return hooks


@pytest.mark.parametrize("clears_when_asked", [True, False])
async def test_a_clear_sent_before_the_profile_does_not_count_for_the_clear_hook(
    clears_when_asked, tmp_path
):
    scenario = shrunk(SCENARIOS["2.0.1"]["v201.smart_charging.cleared_by_id"], within=3)
    hooks = fake_hooks(scenario, "v201", tmp_path)
    adapter = FakeAdapter(clears_before_it_sets(clears_when_asked), queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )
    if clears_when_asked:
        assert result.status == "pass", result.reason
    else:
        assert result.status == "fail"
        assert "did not call ClearChargingProfile" in result.reason


def monitoring_report(**changes):
    return request_changed("GetMonitoringReport", **changes)


def only_first(action: str, *fields: str):
    """A CSMS whose ``action`` carries only the first item of each of ``fields``."""
    return call_changed(action, lambda p: {**p, **{f: p[f][:1] for f in fields}})


def first_element(action: str, field: str, **changes):
    """A CSMS whose first ``field`` element of ``action`` differs in ``changes``."""

    def change(payload):
        first, *rest = payload[field]
        return {**payload, field: [{**first, **changes}, *rest]}

    return call_changed(action, change)


def refuses_the_part(action: str, number: int):
    return broken(action, lambda r: None, lambda p: p["seqNo"] == number)


_POWER = {"component": {"name": "ChargingStation"}, "variable": {"name": "Power"}}
_CRITERIA = ["ThresholdMonitoring", "DeltaMonitoring", "PeriodicMonitoring"]

V2X_HOOK_CASES += [
    (f"v201.{name}", case)
    for name, cases in (
        ("monitoring.report_all", (
            monitoring_report(monitoringCriteria=_CRITERIA),
            monitoring_report(componentVariable=[_POWER]),
            *(refuses_the_part("NotifyMonitoringReport", n) for n in range(3)),
        )),
        ("monitoring.report_by_criteria", (
            monitoring_report(monitoringCriteria=None),
            *(monitoring_report(monitoringCriteria=[c for c in _CRITERIA if c != left_out])
              for left_out in _CRITERIA),
            monitoring_report(componentVariable=[_POWER]),
            refuses_the_part("NotifyMonitoringReport", 1),
        )),
        ("monitoring.report_by_variable", (
            monitoring_report(componentVariable=None),
            monitoring_report(monitoringCriteria=["ThresholdMonitoring"]),
            first_element("GetMonitoringReport", "componentVariable",
                          component={"name": "EVSE", "evse": {"id": 1}}),
            first_element("GetMonitoringReport", "componentVariable",
                          component={"name": "ChargingStation", "evse": {"id": 1}}),
            first_element("GetMonitoringReport", "componentVariable",
                          variable={"name": "ACCurrent"}),
            first_element("GetMonitoringReport", "componentVariable",
                          variable={"name": "Power", "instance": "Offered"}),
            refuses_the_part("NotifyMonitoringReport", 0),
        )),
        ("monitoring.report_by_both", (
            monitoring_report(monitoringCriteria=None),
            monitoring_report(componentVariable=None),
            only_first("GetMonitoringReport", "monitoringCriteria"),
            only_first("GetMonitoringReport", "componentVariable"),
            call_changed("GetMonitoringReport", lambda p: {**p, "componentVariable": [
                _POWER, {**_POWER, "component": {"name": "EVSE", "evse": {"id": 2}}}]}),
            refuses_the_part("NotifyMonitoringReport", 1),
        )),
        ("provisioning.report_custom", (
            request_changed("GetReport", componentCriteria=None),
            request_changed("GetReport", componentVariable=None),
            only_first("GetReport", "componentCriteria"),
            only_first("GetReport", "componentVariable"),
            first_element("GetReport", "componentVariable", variable={"name": "Power"}),
            refuses_the_part("NotifyReport", 0),
            refuses_the_part("NotifyReport", 1),
        )),
    )
    for case in cases
]


V2X_OWN_CALLS += [
    (f"v201.{name}", action, hook)
    for name, action, hook in (
        ("monitoring.report_all", "GetMonitoringReport", "get_monitoring_report_all"),
        ("monitoring.report_by_criteria", "GetMonitoringReport", "get_monitoring_report_criteria"),
        ("monitoring.report_by_variable", "GetMonitoringReport", "get_monitoring_report_variable"),
        ("monitoring.report_by_both", "GetMonitoringReport", "get_monitoring_report_both"),
        ("provisioning.report_custom", "GetReport", "get_report_custom"),
    )
]


def heartbeat_lost_after(action: str, answers: int = 1):
    """``no_heartbeat_once_answered`` that also takes a CallError for the station's answer. It
    starts once the station has answered ``answers`` calls of ``action``."""

    async def script(station):
        correct = station.default_reply

        def reply_for(called, payload):
            frames = [(direction, json.loads(text)) for direction, text in station.emitted]
            asked = {f[1] for d, f in frames if d == "from_csms" and f[0] == 2 and f[2] == action}
            replies = sum(d == "to_csms" and f[0] in (3, 4) and f[1] in asked for d, f in frames)
            lost = called == "Heartbeat" and replies >= answers
            return None if lost else correct(called, payload)

        station.reply_for = reply_for

    return script


def monitor_changed(index: int, **changes):
    """A CSMS whose ``index``-th monitor differs in ``changes``."""

    def change(payload):
        entries = [dict(entry) for entry in payload["setMonitoringData"]]
        entries[index].update(changes)
        return {**payload, "setMonitoringData": entries}

    return call_changed("SetVariableMonitoring", change)


_EVSE_1 = {"name": "EVSE", "evse": {"id": 1}}

V2X_HOOK_CASES += [
    (f"v201.monitoring.{name}", case)
    for name, cases in (
        ("base", (
            request_changed("SetMonitoringBase", monitoringBase="FactoryDefault"),
            request_changed("SetMonitoringBase", monitoringBase="HardWiredOnly"),
            heartbeat_lost_after("SetMonitoringBase"),
        )),
        ("set_one", (
            monitor_changed(0, type="LowerThreshold"),
            monitor_changed(0, severity=5),
            monitor_changed(0, component=_EVSE_1),
            monitor_changed(0, variable={"name": "ACCurrent"}),
            monitor_changed(0, id=7),
            heartbeat_lost_after("SetVariableMonitoring"),
        )),
        ("set_many", (
            only_first("SetVariableMonitoring", "setMonitoringData"),
            monitor_changed(0, type="Delta"),
            monitor_changed(1, type="Delta"),
            monitor_changed(1, severity=5),
            monitor_changed(1, component={"name": "EVSE", "evse": {"id": 2}}),
            monitor_changed(1, id=7),
            heartbeat_lost_after("SetVariableMonitoring"),
        )),
        ("level", (
            request_changed("SetMonitoringLevel", severity=10),
            request_changed("SetMonitoringLevel", severity=-1),
            heartbeat_lost_after("SetMonitoringLevel"),
        )),
        ("level_refused", (
            request_changed("SetMonitoringLevel", severity=10),
            heartbeat_lost_after("SetMonitoringLevel"),
        )),
        ("clear_refused", (
            request_changed("ClearVariableMonitoring", id=[99]),
            heartbeat_lost_after("ClearVariableMonitoring"),
        )),
        ("clear_error", (
            request_changed("ClearVariableMonitoring", id=[99]),
            heartbeat_lost_after("ClearVariableMonitoring"),
        )),
    )
    for case in cases
]


V2X_OWN_CALLS += [
    (f"v201.monitoring.{name}", action, hook)
    for name, action, hook in (
        ("base", "SetMonitoringBase", "set_monitoring_base"),
        ("set_one", "SetVariableMonitoring", "set_variable_monitoring"),
        ("set_many", "SetVariableMonitoring", "set_variable_monitoring_many"),
        ("level", "SetMonitoringLevel", "set_monitoring_level"),
        ("level_refused", "SetMonitoringLevel", "set_monitoring_level"),
        ("clear_refused", "ClearVariableMonitoring", "clear_variable_monitoring"),
        ("clear_error", "ClearVariableMonitoring", "clear_variable_monitoring"),
    )
]


def refuses_the_event(when=lambda p: True):
    return broken("NotifyEvent", lambda r: None, when)


def cleared(payload) -> bool:
    return bool(payload["eventData"][0].get("cleared"))


def rejects_the_boot_after_an_alert(action, payload, reply, seen):
    if action == "BootNotification" and any(a == "NotifyEvent" for a, _ in seen):
        return {**reply, "status": "Rejected"}
    return reply


V2X_HOOK_CASES += [
    ("v201.monitoring.periodic", case)
    for case in (
        monitor_changed(0, type="PeriodicClockAligned"),
        monitor_changed(0, severity=4),
        monitor_changed(0, component=_EVSE_1),
        monitor_changed(0, variable={"name": "ACCurrent"}),
        monitor_changed(0, id=7),
        refuses_the_event(lambda p: p["eventData"][0]["eventId"] == 1),
        refuses_the_event(lambda p: p["eventData"][0]["eventId"] == 2),
        broken("NotifyEvent", lambda r: {"status": "Accepted"}),
    )
]


V2X_OWN_CALLS += [
    (
        "v201.monitoring.periodic",
        "SetVariableMonitoring",
        "set_variable_monitoring_periodic",
    )
]


WIRE_CASES += [
    ("2.0.1", f"v201.monitoring.{name}", csms, "fail")
    for name, cases in (
        ("alert_without_value", (
            refuses_the_event(),
            broken("NotifyEvent", lambda r: {"status": "Accepted"}),
            broken("Heartbeat", lambda r: None),
        )),
        ("alert_cleared_after_reboot", (
            refuses_the_event(lambda p: not cleared(p)),
            refuses_the_event(cleared),
            broken("NotifyEvent", lambda r: {"status": "Accepted"}, cleared),
            stateful(rejects_the_boot_after_an_alert),
        )),
    )
    for csms in cases
]


async def test_a_csms_may_ask_for_the_monitors_after_the_reboot():
    """The station here forgets its set replies when it disconnects, as ocpp-cp-simulator does."""
    answers = []

    async def script(station):
        boots = []

        def after(action, payload):
            if action == "BootNotification":
                boots.append(action)
                if len(boots) == 2:
                    station._csms_calls("GetMonitoringReport", {"requestId": 5})
                    answers.append(json.loads(station.emitted[-1][1])[2])

        station.after_answer = after
        close = station.close

        def close_and_forget(code, reason):
            station.overrides.clear()
            close(code, reason)

        station.close = close_and_forget

    result = await verdict("2.0.1", "v201.monitoring.alert_cleared_after_reboot", script)
    assert result.status == "pass", result.reason
    assert answers == [{"status": "Rejected"}]


@pytest.mark.parametrize("name", ["all", "by_criteria", "by_variable", "by_both"])
def test_a_monitoring_report_part_names_a_component_and_variable_once(name):
    scenario = SCENARIOS["2.0.1"][f"v201.monitoring.report_{name}"]
    parts = [
        step.payload["monitor"]
        for step in scenario.steps
        if getattr(step, "action", None) == "NotifyMonitoringReport"
    ]
    assert parts
    for monitors in parts:
        named = [
            json.dumps([m["component"], m["variable"]], sort_keys=True) for m in monitors
        ]
        assert len(named) == len(set(named)), named


# The files of v21/: the monitoring reports keep every fault of their 2.0.1 twins. 2.1 ignores
# ocppVersion, and the list of every certificate type is one type longer.
V2X_HOOK_CASES += [
    (scenario_id.replace("v201.", "v21.", 1), case)
    for scenario_id, case in V2X_HOOK_CASES
    if scenario_id.startswith("v201.monitoring.report_")
]
FIVE_TYPES = (V2G_ROOT, MO_ROOT, CSMS_ROOT, V2G_CHAIN, MANUFACTURER_ROOT)
V2X_HOOK_CASES += [
    (f"v21.{name}", case)
    for name, case in (
        ("provisioning.network_profile", connection_data(ocppTransport="SOAP")),
        ("provisioning.network_profile", no_answer_after("status", "Accepted")),
        ("provisioning.network_profile_failed", connection_data(ocppTransport="SOAP")),
        ("provisioning.network_profile_failed", no_answer_after("status", "Failed")),
        ("certificates.list_all", listed(CSMS_ROOT)),
        ("certificates.list_all", listed(*FIVE_TYPES)),
        ("certificates.list_all", no_answer_after("status", "Accepted")),
    )
]


def message_changed(**changes):
    """A CSMS whose SetDisplayMessage message differs; ``None`` leaves a field out."""

    def change(payload):
        message = {**payload["message"], **changes}
        return {"message": {k: v for k, v in message.items() if v is not None}}

    return call_changed("SetDisplayMessage", change)


def nth_message_changed(number: int, **changes):
    """``message_changed`` for the ``number``-th SetDisplayMessage only, counted from 1."""

    async def script(station):
        correct = station._csms_calls
        sent = []

        def calls(called, payload):
            if called == "SetDisplayMessage":
                sent.append(payload)
                if len(sent) == number:
                    message = {**payload["message"], **changes}
                    payload = {"message": {k: v for k, v in message.items() if v is not None}}
            correct(called, payload)

        station._csms_calls = calls

    return script


# 2.1 refuses a display message for one reason more than 2.0.1 does.
V2X_HOOK_CASES += [
    ("v21.display.message_refused", case)
    for case in (
        call_changed(
            "SetDisplayMessage",
            lambda p: {"message": {**p["message"], "priority": "InFront"}},
        ),
        # Only the fifth message is wrong, the one for the refusal 2.1 adds.
        nth_message_changed(5, priority="InFront"),
        *(
            call_changed("SetDisplayMessage", lambda p, f=field: {"message": {**p["message"], **f}})
            for field in ({"state": "Charging"}, {"transactionId": "42"})
        ),
        *(
            no_answer_after("status", status)
            for status in (
                "NotSupportedPriority",
                "NotSupportedMessageFormat",
                "NotSupportedState",
                "Rejected",
                "LanguageNotSupported",
            )
        ),
    )
]


def test_every_v21_file_has_its_own_broken_csms_rows():
    assert set(OWN_FILE_V21) <= {scenario_id for scenario_id, _ in V2X_HOOK_CASES}


@pytest.mark.parametrize(("scenario_id", "csms"), HOOK_CASES + V2X_HOOK_CASES)
async def test_a_hook_scenario_goes_red_on_the_csms_it_is_about(scenario_id, csms, tmp_path):
    version = scenario_id.split(".")[0]
    ocpp = next(o for o, folder in VERSION_DIR.items() if folder == version)
    scenario = SCENARIOS[ocpp][scenario_id]

    async def run(scenario, behavior, queue: Path):
        queue.mkdir()
        adapter = FakeAdapter(behavior, queue_dir=queue)
        prof = profile(**fake_hooks(scenario, version, queue))
        return await run_scenario(scenario, adapter, spec(ocpp), prof, False, timing=FAST)

    correct = await run(scenario, CsmsBehavior(), tmp_path / "correct")
    assert correct.status == "pass", correct.reason
    # A wrong call never matches, so the broken run would sit out the whole ``within``.
    result = await run(shrunk(scenario, within=3), csms, tmp_path / "broken")
    assert result.status == "fail", (scenario_id, result.status, result.reason)
    assert "did not call" not in result.reason, (scenario_id, result.reason)


_PAST = "2020-01-01T00:00:00.000Z"
_SET_HEARTBEAT = heartbeat_lost_after("SetDisplayMessage")
_NOT_AS_ASKED = (
    message_changed(priority="InFront"),
    message_changed(transactionId="42"),
    _SET_HEARTBEAT,
)
_NOT_IN_THE_TRANSACTION = (
    message_changed(transactionId=None),
    message_changed(transactionId="42"),
    message_changed(priority="AlwaysFront"),
    _SET_HEARTBEAT,
)
_NOT_SCHEDULED = (
    message_changed(startDateTime=None),
    message_changed(endDateTime=None),
    message_changed(startDateTime=_PAST),
    message_changed(endDateTime=_PAST),
    _SET_HEARTBEAT,
)

V2X_HOOK_CASES += [
    (f"v201.display.{name}", case)
    for name, cases in (
        ("message_set", (
            *_NOT_AS_ASKED,
            message_changed(state="Idle"),
            message_changed(message={"format": "UTF8", "language": "en-US", "content": ""}),
        )),
        ("message_for_state", (
            *_NOT_AS_ASKED,
            message_changed(state=None),
            message_changed(state="Charging"),
        )),
        ("message_for_transaction", (
            *_NOT_IN_THE_TRANSACTION,
            broken("TransactionEvent", lambda r: None, lambda p: p["eventType"] == "Ended"),
        )),
        ("transaction_unknown", _NOT_IN_THE_TRANSACTION),
        ("message_replaced", (
            nth_message_changed(2, id=99),
            nth_message_changed(2, priority="InFront"),
            _SET_HEARTBEAT,
            no_answer_after("status", "Accepted"),
        )),
        ("message_scheduled", (*_NOT_SCHEDULED, message_changed(transactionId="42"))),
        ("message_scheduled_transaction", (
            *_NOT_SCHEDULED,
            message_changed(transactionId=None),
            message_changed(transactionId="42"),
        )),
        ("message_refused", (
            message_changed(priority="InFront"),
            nth_message_changed(3, state=None),
            nth_message_changed(3, state="Charging"),
            *(no_answer_after("status", status) for status in (
                "NotSupportedPriority", "NotSupportedMessageFormat", "NotSupportedState",
                "Rejected",
            )),
        )),
    )
    for case in cases
]


V2X_OWN_CALLS += [
    (f"v201.display.{name}", "SetDisplayMessage", hook)
    for name, hook in (
        ("message_set", "set_display_message"),
        ("message_for_state", "set_display_message_state"),
        ("message_for_transaction", "set_display_message_transaction"),
        ("transaction_unknown", "set_display_message_transaction"),
        ("message_replaced", "set_display_message"),
        ("message_scheduled", "set_display_message_scheduled"),
        ("message_scheduled_transaction", "set_display_message_scheduled_transaction"),
        ("message_refused", "set_display_message"),
    )
]


def messages_request(**changes):
    return request_changed("GetDisplayMessages", **changes)


def refuses_the_message_part(number: int):
    """A CSMS that answers the ``number``-th NotifyDisplayMessages with a CallError."""

    def change(action, payload, reply, seen):
        parts = sum(a == "NotifyDisplayMessages" for a, _ in seen)
        return None if action == "NotifyDisplayMessages" and parts == number else reply

    return stateful(change)


_GET_HEARTBEAT = heartbeat_lost_after("GetDisplayMessages")

V2X_HOOK_CASES += [
    (f"v201.display.{name}", case)
    for name, cases in (
        ("list_all", (
            messages_request(id=[4711]),
            messages_request(priority="NormalCycle"),
            messages_request(state="Idle"),
            *(refuses_the_message_part(n) for n in range(3)),
            message_changed(priority="InFront"),
        )),
        ("list_none", (
            messages_request(id=[4711]),
            messages_request(priority="NormalCycle"),
            messages_request(state="Idle"),
            _GET_HEARTBEAT,
        )),
        ("list_by_id", (
            messages_request(id=None),
            messages_request(id=[5]),
            messages_request(priority="NormalCycle"),
            messages_request(state="Idle"),
            refuses_the_message_part(0),
        )),
        ("list_by_priority", (
            messages_request(priority=None),
            messages_request(priority="InFront"),
            messages_request(id=[4711]),
            messages_request(state="Idle"),
            refuses_the_message_part(0),
        )),
        ("list_by_state", (
            messages_request(state=None),
            messages_request(state="Charging"),
            messages_request(id=[4711]),
            messages_request(priority="NormalCycle"),
            refuses_the_message_part(0),
            message_changed(state=None),
        )),
        ("list_no_match", (
            messages_request(id=None),
            messages_request(id=[5]),
            messages_request(priority="NormalCycle"),
            messages_request(state="Idle"),
            _GET_HEARTBEAT,
        )),
        ("message_cleared", (
            request_changed("ClearDisplayMessage", id=5),
            message_changed(priority="InFront"),
            heartbeat_lost_after("ClearDisplayMessage"),
        )),
        ("clear_unknown", (
            request_changed("ClearDisplayMessage", id=5),
            heartbeat_lost_after("ClearDisplayMessage"),
        )),
    )
    for case in cases
]


V2X_OWN_CALLS += [
    (f"v201.display.{name}", action, hook)
    for name, action, hook in (
        ("list_all", "SetDisplayMessage", "set_display_message"),
        ("list_none", "GetDisplayMessages", "get_display_messages_all"),
        ("list_by_id", "SetDisplayMessage", "set_display_message"),
        ("list_by_priority", "SetDisplayMessage", "set_display_message"),
        ("list_by_state", "SetDisplayMessage", "set_display_message_state"),
        ("list_no_match", "GetDisplayMessages", "get_display_messages_by_id"),
        ("message_cleared", "SetDisplayMessage", "set_display_message"),
        ("clear_unknown", "ClearDisplayMessage", "clear_display_message"),
    )
]


@pytest.mark.parametrize(
    "name", ["list_all", "list_by_id", "list_by_priority", "list_by_state"]
)
async def test_the_station_reports_the_message_the_csms_set(name, tmp_path):
    scenario = SCENARIOS["2.0.1"][f"v201.display.{name}"]
    hooks = fake_hooks(scenario, "v201", tmp_path)
    reported = []

    def note(action, payload, reply, seen):
        if action == "NotifyDisplayMessages":
            reported.append(payload)
        return reply

    adapter = FakeAdapter(stateful(note), queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "pass", result.reason
    assert {part["requestId"] for part in reported} == {61}
    more = [part["tbc"] for part in reported]
    assert more == [True] * (len(more) - 1) + [False]
    infos = [info for part in reported for info in part["messageInfo"]]
    assert infos[0]["id"] == 4711
    ids = [info["id"] for info in infos]
    assert len(ids) == len(set(ids))


def of_event(kind: str):
    return lambda payload: payload["eventType"] == kind


V2X_HOOK_CASES += [
    ("v201.cost.running_total", case)
    for case in (
        request_changed("CostUpdated", transactionId="other"),
        heartbeat_lost_after("CostUpdated"),
        broken("TransactionEvent", lambda r: None, of_event("Updated")),
        broken("TransactionEvent", lambda r: None, of_event("Ended")),
    )
]

V2X_OWN_CALLS += [("v201.cost.running_total", "CostUpdated", "cost_updated")]


def without_total_cost(reply):
    return {k: v for k, v in reply.items() if k != "totalCost"}


WIRE_CASES += [
    ("2.0.1", "v201.cost.final_total", csms, "fail")
    for csms in (
        broken("TransactionEvent", without_total_cost, of_event("Ended")),
        broken("TransactionEvent", lambda r: None, of_event("Ended")),
        broken("TransactionEvent", lambda r: {**r, "idTokenInfo": {"status": "Invalid"}},
               of_event("Ended")),
    )
]


async def test_a_free_transaction_has_a_total_cost_of_zero():
    csms = broken("TransactionEvent", lambda r: {**r, "totalCost": 0}, of_event("Ended"))
    result = await verdict("2.0.1", "v201.cost.final_total", csms)
    assert result.status == "pass", result.reason


def test_the_final_total_needs_the_feature():
    assert "features.total_cost" in SCENARIOS["2.0.1"]["v201.cost.final_total"].requires


def sends_the_cost_after_the_started_event(answers: list):
    """A CSMS that sends CostUpdated as soon as it has answered the event that starts a
    transaction. ``answers`` collects what the station answers to it."""

    async def script(station):
        def after(action, payload):
            if action == "TransactionEvent" and payload["eventType"] == "Started":
                running = payload["transactionInfo"]["transactionId"]
                station._csms_calls("CostUpdated", {"totalCost": 1.5, "transactionId": running})
                answers.append(json.loads(station.emitted[-1][1]))

        station.after_answer = after

    return script


@pytest.mark.parametrize(
    "name", ["message_for_transaction", "transaction_unknown", "message_scheduled_transaction"]
)
async def test_a_cost_sent_right_after_the_start_is_accepted(name, tmp_path):
    scenario = SCENARIOS["2.0.1"][f"v201.display.{name}"]
    hooks = fake_hooks(scenario, "v201", tmp_path)
    answers = []
    adapter = FakeAdapter(sends_the_cost_after_the_started_event(answers), queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "pass", result.reason
    assert [(answer[0], answer[2]) for answer in answers] == [(3, {})]


async def test_the_refusals_are_skipped_without_the_state_hook():
    scenario = SCENARIOS["2.0.1"]["v201.display.message_refused"]
    result = await run_scenario(
        scenario,
        FakeAdapter(CsmsBehavior()),
        spec("2.0.1"),
        profile(set_display_message="true"),
        False,
        timing=FAST,
    )
    assert result.status == "skipped", result.reason
    assert "hooks.set_display_message_state" in result.reason


async def test_the_station_stopped_before_the_message_it_does_not_know(tmp_path):
    """The Ended event is sent late and carries the time of the stop, before the request."""
    scenario = SCENARIOS["2.0.1"]["v201.display.transaction_unknown"]
    hooks = fake_hooks(scenario, "v201", tmp_path)
    asked, ended = [], []

    async def script(station):
        calls, correct = station._csms_calls, station.default_reply

        def note_call(action, payload):
            if action == "SetDisplayMessage":
                asked.append(time.time())
            calls(action, payload)

        def note_event(action, payload):
            if action == "TransactionEvent" and payload["eventType"] == "Ended":
                stamp = payload["timestamp"].replace("Z", "+00:00")
                ended.append(datetime.fromisoformat(stamp).timestamp())
            return correct(action, payload)

        station._csms_calls, station.reply_for = note_call, note_event

    adapter = FakeAdapter(script, queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "pass", result.reason
    assert ended[0] < asked[0]


@pytest.mark.parametrize(
    ("name", "request_of_its_own"),
    [
        ("list_none", {"requestId": 7}),
        ("list_no_match", {"requestId": 7, "id": [1]}),
    ],
)
async def test_a_request_made_after_registration_cannot_pass_for_the_hook(
    name, request_of_its_own
):
    """The CSMS sends it half a second after the station registered, and its hook does nothing."""
    scenario = shrunk(SCENARIOS["2.0.1"][f"v201.display.{name}"])

    async def script(station):
        def after(action, payload):
            if action == "StatusNotification":
                loop = asyncio.get_running_loop()
                loop.call_later(0.5, station._csms_calls, "GetDisplayMessages", request_of_its_own)

        station.after_answer = after

    hooks = {s.hook: "true" for s in scenario.steps if type(s).__name__ == "Trigger"}
    adapter = FakeAdapter(script)
    result = await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )
    assert adapter.calls("GetDisplayMessages", "from_csms") == 1
    assert result.status == "fail", result.reason
    assert "did not call GetDisplayMessages" in result.reason


def asks_for_the_messages_after_each_change():
    """A CSMS that asks for the station's messages once a set or clear was accepted."""

    async def script(station):
        correct = station._csms_calls

        def calls(called, payload):
            correct(called, payload)
            if called in ("SetDisplayMessage", "ClearDisplayMessage"):
                answer = json.loads(station.emitted[-1][1])
                if answer[0] == 3 and answer[2]["status"] == "Accepted":
                    correct("GetDisplayMessages", {"requestId": 9000})

        station._csms_calls = calls

    return script


DISPLAY_SCENARIOS = sorted(i for i in SCENARIOS["2.0.1"] if i.startswith("v201.display."))


@pytest.mark.parametrize("scenario_id", DISPLAY_SCENARIOS)
async def test_a_csms_may_ask_for_the_messages_after_a_change(scenario_id, tmp_path):
    scenario = SCENARIOS["2.0.1"][scenario_id]
    hooks = fake_hooks(scenario, "v201", tmp_path)
    adapter = FakeAdapter(asks_for_the_messages_after_each_change(), queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("2.0.1"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "pass", result.reason


def hook_scenarios(ocpp: str) -> list[str]:
    """Every packaged scenario that triggers a hook and then awaits a CSMS call."""
    out = []
    for scenario_id, scenario in SCENARIOS[ocpp].items():
        if any(type(step).__name__ == "Trigger" for step in scenario.steps):
            out.append(scenario_id)
    return sorted(out)


def shrunk(scenario, within: float = 0.3):
    """The same scenario with short waits, so a missing CSMS call fails in a blink."""
    steps = tuple(
        dataclasses.replace(step, within=within) if isinstance(step, Await) else step
        for step in scenario.steps
    )
    return dataclasses.replace(scenario, steps=steps)


@pytest.mark.parametrize(
    ("ocpp", "scenario_id"),
    [(o, i) for o in VERSIONS for i in hook_scenarios(o)],
)
async def test_a_hook_scenario_fails_when_the_csms_never_makes_the_call(ocpp, scenario_id):
    scenario = shrunk(SCENARIOS[ocpp][scenario_id])
    hooks = {step.hook: "true" for step in scenario.steps if type(step).__name__ == "Trigger"}
    awaited = [step.action for step in scenario.steps if isinstance(step, Await)]
    result = await run_scenario(
        scenario, FakeAdapter(CsmsBehavior()), spec(ocpp), profile(**hooks), False, timing=FAST
    )
    assert result.status == "fail", (scenario_id, result.reason)
    assert awaited[0] in result.reason, (scenario_id, awaited, result.reason)


@pytest.mark.parametrize(
    ("ocpp", "scenario_id"),
    [(o, i) for o in VERSIONS for i in hook_scenarios(o)],
)
async def test_a_hook_scenario_passes_when_the_csms_makes_the_call(ocpp, scenario_id, tmp_path):
    scenario = SCENARIOS[ocpp][scenario_id]
    hooks = fake_hooks(scenario, VERSION_DIR[ocpp], tmp_path)
    adapter = FakeAdapter(CsmsBehavior(), queue_dir=tmp_path)
    result = await run_scenario(scenario, adapter, spec(ocpp), profile(**hooks), False, timing=FAST)
    assert result.status == "pass", (scenario_id, result.reason)


def matches_the_transaction_id(value) -> bool:
    """Whether an awaited match pins the transaction id somewhere inside it."""
    if isinstance(value, dict):
        return "{{transaction_id}}" in str(value.get("transactionId")) or any(
            matches_the_transaction_id(item) for item in value.values()
        )
    return isinstance(value, list) and any(matches_the_transaction_id(item) for item in value)


def in_capitals(value):
    """The payload with every transaction id in it written in capitals."""
    if isinstance(value, dict):
        return {
            k: v.upper() if k == "transactionId" and isinstance(v, str) else in_capitals(v)
            for k, v in value.items()
        }
    return [in_capitals(item) for item in value] if isinstance(value, list) else value


TRANSACTION_ID_AWAITS = [
    (ocpp, scenario_id)
    for ocpp in ("2.0.1", "2.1")
    for scenario_id, scenario in sorted(SCENARIOS[ocpp].items())
    if any(isinstance(s, Await) and matches_the_transaction_id(s.match) for s in scenario.steps)
]


@pytest.mark.parametrize(("ocpp", "scenario_id"), TRANSACTION_ID_AWAITS)
async def test_a_csms_that_writes_the_transaction_id_in_capitals_passes(
    ocpp, scenario_id, tmp_path
):
    """The transaction id is an identifierString, so its case carries nothing."""
    changed = []

    async def csms(station):
        correct = station._csms_calls

        def calls(action, payload):
            sent = in_capitals(payload)
            changed.append(sent != payload)
            correct(action, sent)

        station._csms_calls = calls

    scenario = SCENARIOS[ocpp][scenario_id]
    hooks = fake_hooks(scenario, VERSION_DIR[ocpp], tmp_path)
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    result = await run_scenario(scenario, adapter, spec(ocpp), profile(**hooks), False, timing=FAST)
    assert result.status == "pass", (scenario_id, result.reason)
    assert any(changed)


#: The same command with the other value, so a hook that names the wrong thing is a real call.
OTHER_PARAM = {
    "oem-root": "v2g-root",
    "FreqDroop": "VoltVar",
    "given-token": "another-token",
    "languages": "shown",
    "target-delta": "stream",
    "stream": "target-delta",
    "priority-on": "priority-off",
    "Inoperative": "Operative",
    "Operative": "Inoperative",
    "Heartbeat": "StatusNotification",
    "StatusNotification": "Heartbeat",
    "Soft": "Hard",
    "Hard": "Soft",
    "OnIdle": "Immediate",
    "Immediate": "OnIdle",
    "all": "HeartbeatInterval",
    "HeartbeatInterval": "OtherSetting",
    "99": "1",
    "all-TxDefaultProfile": "TxDefaultProfile",
    "ChargingStationMaxProfile": "TxDefaultProfile",
    "recurring": "TxDefaultProfile",
    "by-id": "by-criteria",
    "by-criteria": "by-id",
    "short": "",
    "station": "",
    "connector_type": "",
    "remove": "Differential",
    "empty": "Full",
    "group": "Full",
    "blocked": "Full",
    "parent": "",
    "profile": "",
    "TxDefaultProfile": "TxProfile",
    "TxProfile": "TxDefaultProfile",
    "Full": "Differential",
    "Differential": "Full",
    "MeterValues": "Heartbeat",
    "DiagnosticsStatusNotification": "FirmwareStatusNotification",
    "FirmwareStatusNotification": "DiagnosticsStatusNotification",
    "ManufacturerRootCertificate": "CentralSystemRootCertificate",
    "CentralSystemRootCertificate": "ManufacturerRootCertificate",
    "1001": "9999",
    "SecurityLog": "DiagnosticsLog",
    "many": "",
    "shown": "shown-idle",
    "shown-idle": "shown",
    "in-transaction": "shown",
    "scheduled": "shown",
    "scheduled-in-transaction": "scheduled",
    "messages-all": "messages-priority",
    "messages-id": "messages-all",
    "messages-priority": "messages-state",
    "messages-state": "messages-priority",
    "message-id": "other-message-id",
    "running": "other-transaction",
    "JSON": "SOAP",
    "ConfigurationInventory": "FullInventory",
    "FullInventory": "ConfigurationInventory",
    "SummaryInventory": "FullInventory",
    "evse-OnIdle": "evse-Immediate",
    "evse-Immediate": "evse-OnIdle",
    "all-MeterValues": "MeterValues",
    "all-TransactionEvent": "TransactionEvent",
    "TransactionEvent": "Heartbeat",
    "LogStatusNotification": "Heartbeat",
    "install-later": "",
    "download-later": "",
    "station-Inoperative": "station-Operative",
    "station-Operative": "station-Inoperative",
    "csms-root": "manufacturer-root",
    "manufacturer-root": "csms-root",
    "two-types": "csms-root",
    "every-type": "csms-root",
    "report": "clear",
    "clear": "report",
    "clear-report": "report",
    "clear-report-id": "clear-report",
    "clear-report-certificate": "clear-report",
    "v2g-root": "mo-root",
    "mo-root": "v2g-root",
    "v2g-chain": "v2g-root",
    "evse": "station",
    "level": "evse",
    "ids": "source",
    "source": "ids",
    "unfiltered": "criteria",
    "criteria": "variable",
    "variable": "both",
    "both": "unfiltered",
    "All": "FactoryDefault",
    "one": "periodic",
    "periodic": "one",
    "4": "99",
    "given-id": "other-id",
    "of-transaction": "no-transaction",
    "no-transaction": "of-transaction",
    "NetworkConfiguration": "OCPPCommCtrlr",
    "ImmediateAndResume": "Immediate",
    "custom": "other-custom",
    "DataCollectorLog": "DiagnosticsLog",
    "of-tariff": "other-tariff",
}


#: Scenarios whose match this mutation cannot reach: the reset scenarios accept both reset types
#: on purpose, and the stop scenarios match a transaction id the scenario captured itself.
NOT_REACHED_BY_THE_MUTATION = {
    "v16.core.remote_stop",
    "v16.remote.remote_stop_refused",
    "v201.remote_control.request_stop",
    "v201.provisioning.reset_on_idle",
    "v201.provisioning.reset_with_transaction",
    "v21.remote_control.request_stop",
    "v21.provisioning.reset_on_idle",
    "v21.provisioning.reset_with_transaction",
    # The signed update hook names no connector and no variant: only empty fields are wrong.
    "v16.security.signed_firmware",
    "v16.security.signed_firmware_bad_signature",
    # Likewise the 2.0.1 firmware updates that ask for no later date.
    "v201.firmware.installed",
    "v201.firmware.certificate_revoked",
    "v201.firmware.certificate_invalid",
    "v201.firmware.signature_invalid",
    "v201.firmware.download_failed",
    "v201.firmware.verification_failed",
    "v201.firmware.installation_failed",
    "v201.firmware.replaced",
    "v201.firmware.not_replaced",
    "v201.firmware.waits_for_transaction",
    # The local publishing hooks name no connector and no variant either.
    "v201.firmware.published",
    "v201.firmware.publish_checksum_invalid",
    "v201.firmware.publish_failed",
    "v201.firmware.publish_download_failed",
    "v201.firmware.unpublished",
    "v201.firmware.unpublish_refused",
}
# The 2.1 runs of the firmware files are the same files.
NOT_REACHED_BY_THE_MUTATION |= {
    scenario_id.replace("v201.", "v21.", 1)
    for scenario_id in NOT_REACHED_BY_THE_MUTATION
    if scenario_id.startswith("v201.firmware.")
}


def awaits_with_a_match(ocpp: str) -> list[str]:
    return [
        scenario_id
        for scenario_id in hook_scenarios(ocpp)
        if scenario_id not in NOT_REACHED_BY_THE_MUTATION
        and any(isinstance(s, Await) and s.match for s in SCENARIOS[ocpp][scenario_id].steps)
    ]


@pytest.mark.parametrize(
    ("ocpp", "scenario_id"),
    [(o, i) for o in VERSIONS for i in awaits_with_a_match(o)],
)
async def test_a_hook_scenario_fails_when_the_csms_calls_with_the_wrong_target(
    ocpp, scenario_id, tmp_path
):
    """Same call, other connector, EVSE and parameter: the scenario's match must not accept it."""
    scenario = shrunk(SCENARIOS[ocpp][scenario_id])
    version = VERSION_DIR[ocpp]
    from acceptance.common import HOOKS

    hooks = {}
    for step in scenario.steps:
        if type(step).__name__ == "Trigger":
            action, param = HOOKS[version][step.hook]
            hooks[step.hook] = (
                f"FAKE_CSMS_QUEUE={shlex.quote(str(tmp_path))} OCPP_CONNECTOR_ID=99 "
                f"OCPP_EVSE_ID=99 sh {shlex.quote(str(HOOK))} {action} "
                f"{OTHER_PARAM.get(param, param)}"
            ).strip()
    adapter = FakeAdapter(CsmsBehavior(), queue_dir=tmp_path)
    result = await run_scenario(scenario, adapter, spec(ocpp), profile(**hooks), False, timing=FAST)
    assert result.status == "fail", (scenario_id, result.reason)


#: Every way the protocol lets a CSMS name the default profile it wants gone.
CLEARED_BY = [
    {"id": 7},
    {"id": 7, "connectorId": 9, "stackLevel": 9},
    {},
    {"chargingProfilePurpose": "TxDefaultProfile"},
    {"connectorId": 1},
    {"stackLevel": 2},
    {"connectorId": 1, "chargingProfilePurpose": "TxDefaultProfile", "stackLevel": 2},
]


@pytest.mark.parametrize("criteria", CLEARED_BY)
async def test_every_way_of_naming_the_profile_to_clear_passes(criteria, tmp_path):
    scenario = SCENARIOS["1.6"]["v16.smart_charging.clear_profile"]
    hooks = fake_hooks(scenario, "v16", tmp_path)
    csms = call_changed("ClearChargingProfile", lambda p: criteria)
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("1.6"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "pass", result.reason


async def test_a_default_profile_for_connector_0_can_be_set_and_cleared_there(tmp_path):
    async def on_connector_0(station):
        correct = station._csms_calls

        def calls(action, payload):
            if action == "SetChargingProfile":
                payload = {**payload, "connectorId": 0}
            if action == "ClearChargingProfile":
                payload = {"connectorId": 0}
            correct(action, payload)

        station._csms_calls = calls

    for name in ("default_profile", "clear_profile"):
        scenario = SCENARIOS["1.6"][f"v16.smart_charging.{name}"]
        queue = tmp_path / name
        queue.mkdir()
        adapter = FakeAdapter(on_connector_0, queue_dir=queue)
        prof = profile(**fake_hooks(scenario, "v16", queue))
        result = await run_scenario(scenario, adapter, spec("1.6"), prof, False, timing=FAST)
        assert result.status == "pass", result.reason


def test_the_expiry_scenario_waits_out_the_longest_reservation_its_hook_allows():
    scenario = SCENARIOS["1.6"]["v16.reservation.reservation_expired"]
    assert 60 in [s.seconds for s in scenario.steps if isinstance(s, Sleep)]


def calls_on_its_own(action: str, payload: dict, delay: float):
    """A CSMS script that calls the station by itself once the station has registered."""

    async def script(station):
        correct = station.default_reply

        def reply_for(called, sent):
            if called == "StatusNotification" and sent["connectorId"] == 1:
                loop = asyncio.get_running_loop()
                loop.call_later(delay, station._csms_calls, action, payload)
                station.reply_for = correct
            return correct(called, sent)

        station.reply_for = reply_for

    return script


OWN_CALLS = [
    ("v16.configuration.read_all_settings", "GetConfiguration", {}),
    ("v16.configuration.read_one_setting", "GetConfiguration", {"key": ["HeartbeatInterval"]}),
    ("v16.remote_trigger.trigger_all", "TriggerMessage", {"requestedMessage": "MeterValues"}),
    (
        "v16.security.install_manufacturer_root",
        "InstallCertificate",
        {"certificateType": MANUFACTURER_ROOT, "certificate": "stand-in"},
    ),
    (
        "v16.security.delete_certificate",
        "GetInstalledCertificateIds",
        {"certificateType": MANUFACTURER_ROOT},
    ),
    (
        "v16.security.security_log",
        "GetLog",
        {"logType": "SecurityLog", "requestId": 7, "log": {"remoteLocation": "ftp://a.invalid"}},
    ),
    (
        "v16.security.signed_firmware_bad_signature",
        "SignedUpdateFirmware",
        {
            "requestId": 7,
            "firmware": {
                "location": "https://a.invalid/f.bin",
                "retrieveDateTime": "2020-01-01T00:00:00.000Z",
                "signingCertificate": "stand-in",
                "signature": "stand-in",
            },
        },
    ),
]


#: A default profile of the CSMS's own, unlike the one its hook sends.
OWN_PROFILE = {
    "connectorId": 0,
    "csChargingProfiles": {
        "chargingProfileId": 999,
        "stackLevel": 5,
        "chargingProfilePurpose": "TxDefaultProfile",
        "chargingProfileKind": "Relative",
        "chargingSchedule": {
            "chargingRateUnit": "A",
            "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 32}],
        },
    },
}


@pytest.mark.parametrize("name", ["default_profile", "clear_profile"])
async def test_a_default_profile_pushed_after_registration_does_not_break_the_scenario(
    name, tmp_path
):
    scenario = SCENARIOS["1.6"][f"v16.smart_charging.{name}"]
    # A real hook takes a while, so the CSMS's own call would arrive before the one it causes.
    hooks = {k: f"sleep 1; {v}" for k, v in fake_hooks(scenario, "v16", tmp_path).items()}
    csms = calls_on_its_own("SetChargingProfile", OWN_PROFILE, 0.5)
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("1.6"), profile(**hooks), False, timing=FAST
    )
    assert adapter.calls("SetChargingProfile", "from_csms") == 2
    assert result.status == "pass", result.reason


@pytest.mark.parametrize("delay", [0, 0.5])
@pytest.mark.parametrize(("scenario_id", "action", "payload"), OWN_CALLS)
async def test_a_call_the_csms_makes_after_registration_does_not_count_for_the_hook(
    scenario_id, action, payload, delay
):
    scenario = shrunk(SCENARIOS["1.6"][scenario_id])
    hooks = {step.hook: "true" for step in scenario.steps if type(step).__name__ == "Trigger"}
    adapter = FakeAdapter(calls_on_its_own(action, payload, delay))
    result = await run_scenario(
        scenario, adapter, spec("1.6"), profile(**hooks), False, timing=FAST
    )
    assert adapter.calls(action, "from_csms") == 1
    assert result.status == "fail", result.reason
    assert f"did not call {action}" in result.reason


@pytest.mark.parametrize(("scenario_id", "action", "payload"), OWN_CALLS)
async def test_a_call_the_csms_makes_after_registration_does_not_break_the_scenario(
    scenario_id, action, payload, tmp_path
):
    scenario = SCENARIOS["1.6"][scenario_id]
    hooks = fake_hooks(scenario, "v16", tmp_path)
    other = {"key": ["AuthorizeRemoteTxRequests"]} if action == "GetConfiguration" else payload
    adapter = FakeAdapter(calls_on_its_own(action, other, 0), queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("1.6"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "pass", result.reason


def stores_the_report_late(delay: float):
    """A CSMS that stores the reported certificates ``delay`` after the station's answer and
    deletes only what it has stored."""

    async def script(station):
        correct = station._csms_calls
        stored_at = float("inf")

        def calls(action, payload):
            nonlocal stored_at
            if action == "DeleteCertificate" and time.monotonic() < stored_at:
                return  # it knows no such certificate yet, so it declines
            correct(action, payload)
            if action == "GetInstalledCertificateIds":
                stored_at = time.monotonic() + delay

        station._csms_calls = calls

    return script


async def test_a_csms_that_stores_the_report_after_half_a_second_can_still_delete(tmp_path):
    scenario = shrunk(SCENARIOS["1.6"]["v16.security.delete_certificate"], within=3)
    hooks = fake_hooks(scenario, "v16", tmp_path)
    adapter = FakeAdapter(stores_the_report_late(0.5), queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("1.6"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "pass", result.reason


def syncs_both_types_and_keeps_central_roots(delay: float, own_answers: list):
    """A CSMS that asks for both types by itself ``delay`` after the boot, holds what the latest
    answer for a type said, and deletes nothing it holds as a central system root."""

    async def script(station):
        correct_calls, correct_reply = station._csms_calls, station.default_reply
        held: dict[str, set[str]] = {}

        def calls(action, payload):
            central = held.get(CENTRAL_ROOT, set())
            if action == "DeleteCertificate":
                if payload["certificateHashData"]["serialNumber"] in central:
                    return
            correct_calls(action, payload)
            if action == "GetInstalledCertificateIds":
                answer = json.loads(station.emitted[-1][1])[2]
                reported = answer.get("certificateHashData", [])
                held[payload["certificateType"]] = {e["serialNumber"] for e in reported}

        def sync():
            for certificate_type in (CENTRAL_ROOT, MANUFACTURER_ROOT):
                calls("GetInstalledCertificateIds", {"certificateType": certificate_type})
                own_answers.append(json.loads(station.emitted[-1][1])[2]["status"])

        def reply_for(called, sent):
            if called == "StatusNotification" and sent["connectorId"] == 1:
                asyncio.get_running_loop().call_later(delay, sync)
                station.reply_for = correct_reply
            return correct_reply(called, sent)

        station._csms_calls, station.reply_for = calls, reply_for

    return script


@pytest.mark.parametrize(
    "name", ["delete_certificate", "install_manufacturer_root", "install_central_root"]
)
async def test_a_csms_that_lists_both_types_by_itself_passes_and_learns_nothing(name, tmp_path):
    scenario = shrunk(SCENARIOS["1.6"][f"v16.security.{name}"], within=3)
    hooks = fake_hooks(scenario, "v16", tmp_path)
    own_answers: list[str] = []
    csms = syncs_both_types_and_keeps_central_roots(0.5, own_answers)
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    result = await run_scenario(
        scenario, adapter, spec("1.6"), profile(**hooks), False, timing=FAST
    )
    assert result.status == "pass", result.reason
    assert own_answers == ["NotFound", "NotFound"]


def puts_off_the_second_boot(action, payload, reply, seen):
    boots = sum(a == "BootNotification" for a, _ in seen)
    if action == "BootNotification" and boots == 1:
        return {**reply, "status": "Pending", "interval": 1}
    return reply


@pytest.mark.parametrize(
    ("ocpp", "scenario_id"),
    [
        ("1.6", "v16.connection.reconnect_reboot"),
        ("1.6", "v16.firmware.firmware_installed"),
        ("1.6", "v16.offline.power_loss_stop"),
        ("2.0.1", "v201.connection.reconnect_reboot"),
        ("2.1", "v21.connection.reconnect_reboot"),
    ],
)
async def test_a_csms_that_answers_the_boot_after_a_restart_with_pending_once_passes(
    ocpp, scenario_id, tmp_path
):
    scenario = SCENARIOS[ocpp][scenario_id]
    hooks = fake_hooks(scenario, VERSION_DIR[ocpp], tmp_path)
    adapter = FakeAdapter(stateful(puts_off_the_second_boot), queue_dir=tmp_path)
    result = await run_scenario(scenario, adapter, spec(ocpp), profile(**hooks), False, timing=FAST)
    assert result.status == "pass", result.reason
    assert adapter.calls("BootNotification") == 3


async def test_a_backdated_start_is_stopped_with_the_id_the_csms_chose():
    async def slow_start_987(station):
        correct = station.default_reply
        prompt = station.behavior

        def reply_for(action, payload):
            reply = correct(action, payload)
            station.behavior = prompt
            if action == "StartTransaction" and backdated(payload):
                station.behavior = dataclasses.replace(prompt, reply_delay_s=0.5)
                return {**reply, "transactionId": 987}
            return reply

        station.reply_for = reply_for

    adapter = FakeAdapter(slow_start_987)
    scenario = SCENARIOS["1.6"]["v16.offline.offline_whole_session"]
    result = await run_scenario(scenario, adapter, spec("1.6"), profile(), False, timing=FAST)

    assert result.status == "pass", result.reason
    stops = [
        json.loads(text)[3]
        for station in adapter.stations.values()
        for direction, text in station.emitted
        if direction == "to_csms" and '"StopTransaction"' in text
    ]
    assert [stop["transactionId"] for stop in stops] == [987]


def test_a_profile_without_expired_and_blocked_tokens_skips_those_scenarios(tmp_path, monkeypatch):
    path = tmp_path / "ocpp-test.yaml"
    path.write_text(yaml.safe_dump({"id_tokens": {"valid": VALID, "invalid": INVALID}}))
    monkeypatch.setattr(adapters, "load_adapter", lambda name: FakeAdapter())
    ids = ("v16.core.authorize_expired", "v16.core.authorize_blocked")
    result = CliRunner().invoke(
        main,
        [
            "run", "--csms-url", "wss://csms.example.test/ocpp", "--cp-id", "CP1",
            "--ocpp", "1.6", "--simulator", "fake", "--no-color",
            "--profile", str(path), "--select", ids[0], "--select", ids[1],
        ],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    for scenario_id in ids:
        assert f"SKIP  {scenario_id}" in result.output
    needs = result.output.split("Skipped scenarios need: ")[1].splitlines()[0]
    assert "id_token.expired" in needs and "id_token.blocked" in needs


@pytest.mark.parametrize("name", ["certificate_revoked", "certificate_invalid"])
async def test_a_refused_certificate_needs_no_signature_from_the_csms(name, tmp_path):
    """The station refuses at the certificate, before it would look at a signature."""
    scenario = SCENARIOS["2.0.1"][f"v201.firmware.{name}"]
    adapter = FakeAdapter(update_changed(signature=""), queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v201", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.0.1"), prof, False, timing=FAST)
    assert result.status == "pass", result.reason


# -- OCPP 2.1 --------------------------------------------------------------------------


def frame_problems(adapter: FakeAdapter) -> tuple[int, list]:
    """How many of the station's frames were checked against the 2.1 schemas, and what failed."""
    known = known_actions("2.1")
    checked, problems, asked = 0, [], {}
    for station in adapter.stations.values():
        for direction, text in station.emitted:
            try:
                frame = json.loads(text)
                kind, call_id = frame[0], frame[1]
            except (ValueError, IndexError):
                continue  # a deliberately broken frame
            if direction == "from_csms" and kind == 2:
                asked[call_id] = frame[2]
            elif direction == "to_csms" and kind == 2 and frame[2] in known:
                checked += 1
                problems += validate("2.1", frame[2], "request", frame[3])
            elif direction == "to_csms" and kind == 3 and call_id in asked:
                checked += 1
                problems += validate("2.1", asked[call_id], "response", frame[2])
    return checked, problems


@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS["2.1"]))
async def test_a_2_1_scenario_passes_on_the_correct_csms_and_sends_2_1_messages(
    scenario_id, tmp_path
):
    scenario = SCENARIOS["2.1"][scenario_id]
    adapter = FakeAdapter(CsmsBehavior(), queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v21", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.1"), prof, False, timing=FAST)
    assert result.status == "pass", result.reason
    checked, problems = frame_problems(adapter)
    assert checked and not problems, problems
    # A reply for a call the CSMS may also leave out is not among the frames: check it as written.
    # One with a placeholder has no value until it is sent, so its call must have been made.
    for step in scenario.steps:
        if not isinstance(step, SetReply) or step.reply is None:
            continue
        if step.action == "GetTariffs" and "{{" in json.dumps(step.reply):
            # The CSMS may leave this call out, so the reply is checked with sample values.
            sample = render(step.reply, {"tariff_id": "tariff-1", "profile": {"evse_id": 1}})
            assert validate("2.1", step.action, "response", sample) == [], step.action
        elif "{{" in json.dumps(step.reply):
            assert adapter.calls(step.action, "from_csms"), step.action
        else:
            assert validate("2.1", step.action, "response", step.reply) == [], step.action


@pytest.mark.parametrize("name", ["network_profile", "network_profile_failed"])
@pytest.mark.parametrize("version", [None, "OCPP201", "OCPP21"])
async def test_a_2_1_csms_may_leave_out_or_choose_the_ocpp_version_of_a_network_profile(
    name, version, tmp_path
):
    def rewritten(payload):
        data = without(payload["connectionData"], "ocppVersion")
        if version:
            data["ocppVersion"] = version
        return {**payload, "connectionData": data}

    scenario = SCENARIOS["2.1"][f"v21.provisioning.{name}"]
    adapter = FakeAdapter(call_changed("SetNetworkProfile", rewritten), queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v21", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.1"), prof, False, timing=FAST)
    assert result.status == "pass", result.reason


async def test_a_2_1_csms_may_name_all_six_certificate_types(tmp_path):
    scenario = SCENARIOS["2.1"]["v21.certificates.list_all"]
    csms = listed(*FIVE_TYPES, "OEMRootCertificate")
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v21", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.1"), prof, False, timing=FAST)
    assert result.status == "pass", result.reason


#: The scenarios that read a charging profile. The 2.1 schemas let a period go without a ``limit``,
#: which a station in the default operation mode, ChargingOnly, needs.
LIMIT_SCENARIOS = (
    "cleared_by_id",
    "csms_renegotiates",
    "csms_renegotiates_needs",
    "default_profile",
    "default_profile_all",
    "ev_renegotiates",
    "ev_schedule",
    "ev_schedule_over_limit",
    "profile_refused",
    "profile_replaced",
    "recurring_profile",
    "start_with_profile",
    "station_maximum",
    "transaction_profile",
)


def with_limits(value, limit):
    """``value`` with every ``limit`` set to ``limit``, or left out when that is ``None``."""
    if isinstance(value, dict):
        changed = {k: with_limits(v, limit) for k, v in value.items() if k != "limit"}
        return changed if limit is None or "limit" not in value else {**changed, "limit": limit}
    return [with_limits(v, limit) for v in value] if isinstance(value, list) else value


async def run_2_1_with_limits(name: str, limit, tmp_path: Path):
    scenario = shrunk(SCENARIOS["2.1"][f"v21.smart_charging.{name}"], within=3)
    action = "RequestStartTransaction" if name == "start_with_profile" else "SetChargingProfile"
    csms = call_changed(action, lambda p: with_limits(p, limit))
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v21", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.1"), prof, False, timing=FAST)
    assert adapter.calls(action, "from_csms"), "the CSMS never sent a profile"
    return result


@pytest.mark.parametrize("name", LIMIT_SCENARIOS)
async def test_a_2_1_profile_without_a_limit_fails(name, tmp_path):
    result = await run_2_1_with_limits(name, None, tmp_path)
    assert result.status == "fail", result.reason
    assert "did not call" not in result.reason, result.reason


@pytest.mark.parametrize("name", LIMIT_SCENARIOS)
async def test_a_2_1_profile_with_a_limit_of_0_passes(name, tmp_path):
    result = await run_2_1_with_limits(name, 0, tmp_path)
    assert result.status == "pass", result.reason


# -- what is new in OCPP 2.1: tariffs, payment, limits, reset with resume ---------------


def answered(action: str, change, when=lambda payload: True):
    """``action`` answered with the correct reply passed through ``change``."""
    return broken(action, lambda r: change(dict(r)), when)


def refused(action: str, when=lambda payload: True):
    return broken(action, lambda r: None, when)


def invalid(action: str, when=lambda payload: True):
    return broken(action, lambda r: GARBAGE, when)


def token_invalid(**wanted):
    return reply_on({"idTokenInfo": {"status": "Invalid"}}, **wanted)


def sends(action: str, change):
    """The CSMS's ``action`` call with its payload passed through ``change``."""
    return call_changed(action, change)


def limit_answered(key: str, value):
    """A CSMS that answers the report of a limit with a limit of its own of that kind."""

    def change(action, payload, reply, seen):
        limit = (payload.get("transactionInfo") or {}).get("transactionLimit") or {}
        return {**reply, "transactionLimit": {key: value}} if key in limit else reply

    return stateful(change)


def variable(name: str, value: str | None = None):
    """The network variables with ``name`` left out, or set to ``value``."""

    def change(payload):
        data = [d for d in payload["setVariableData"] if d["variable"]["name"] != name]
        if value is not None:
            data.append(
                {
                    "component": payload["setVariableData"][0]["component"],
                    "variable": {"name": name},
                    "attributeValue": value,
                }
            )
        return {**payload, "setVariableData": data}

    return sends("SetVariables", change)


def network_component(**component):
    def change(payload):
        data = [
            {**d, "component": {k: v for k, v in {**d["component"], **component}.items() if v}}
            for d in payload["setVariableData"]
        ]
        return {**payload, "setVariableData": data}

    return sends("SetVariables", change)


def tariff_changed(action: str, **fields):
    return sends(action, lambda p: {**p, "tariff": {**p["tariff"], **fields}})


def with_token_status(reply, status: str):
    """``reply`` with another idTokenInfo status and everything else as it was."""
    return {**reply, "idTokenInfo": {**reply["idTokenInfo"], "status": status}}


def refuses_the_token_at_the_end():
    def change(reply):
        return with_token_status(reply, "Invalid")

    return answered("TransactionEvent", change, of_event("Ended"))


def settlement(status: str):
    return refused("NotifySettlement", lambda p: p["status"] == status)


def request(action: str, **fields):
    return sends(action, lambda p: {**p, **fields})


# -- what is new in OCPP 2.1: smart charging, event streams and their neighbours -------


def changed(node: dict, fields: dict) -> dict:
    """``node`` with ``fields``; a field set to ``None`` is left out."""
    return {k: v for k, v in {**node, **fields}.items() if v is not None}


def profile_fields(**fields):
    def change(payload):
        return {**payload, "chargingProfile": changed(payload["chargingProfile"], fields)}

    return change


def schedule_fields(**fields):
    def change(payload):
        given = payload["chargingProfile"]
        schedules = [changed(s, fields) for s in given["chargingSchedule"]]
        return {**payload, "chargingProfile": {**given, "chargingSchedule": schedules}}

    return change


def period_fields(**fields):
    def change(payload):
        given = payload["chargingProfile"]
        schedules = []
        for s in given["chargingSchedule"]:
            periods = [changed(q, fields) for q in s["chargingSchedulePeriod"]]
            schedules.append({**s, "chargingSchedulePeriod": periods})
        return {**payload, "chargingProfile": {**given, "chargingSchedule": schedules}}

    return change


def with_profile(change):
    return sends("SetChargingProfile", change)


def monitor(**fields):
    """A CSMS whose monitor differs in ``fields``; a field set to ``None`` is left out."""

    def change(payload):
        return {"setMonitoringData": [changed(payload["setMonitoringData"][0], fields)]}

    return sends("SetVariableMonitoring", change)


def display_fields(**fields):
    return sends("SetDisplayMessage", lambda p: {"message": changed(p["message"], fields)})


_STARTS = "2020-01-01T00:00:00.000Z"


def absolute(change=lambda payload: payload):
    """``change`` on an Absolute profile with a start time, the other kind a CSMS may send."""

    def to_absolute(payload):
        started = schedule_fields(startSchedule=_STARTS)(payload)
        return change(profile_fields(chargingProfileKind="Absolute")(started))

    return with_profile(to_absolute)


#: What has to be noticed on an Absolute profile too, whatever its purpose.
_ABSOLUTE_FAULTS = (
    absolute(profile_fields(chargingProfilePurpose="ChargingStationMaxProfile")),
    absolute(profile_fields(transactionId="42")),
    absolute(period_fields(startPeriod=60)),
    absolute(period_fields(limit=None)),
    absolute(period_fields(operationMode="CentralSetpoint")),
)
_DEFAULT_PROFILE_FAULTS = (
    with_profile(profile_fields(chargingProfilePurpose="ChargingStationMaxProfile")),
    with_profile(profile_fields(transactionId="42")),
    with_profile(profile_fields(chargingProfileKind="Absolute")),
    with_profile(schedule_fields(startSchedule=_STARTS)),
    with_profile(period_fields(startPeriod=60)),
    with_profile(period_fields(limit=None)),
    with_profile(period_fields(operationMode="CentralSetpoint")),
    request("SetChargingProfile", evseId=9),
    heartbeat_lost_after("SetChargingProfile"),
)
_STREAM_FAULTS = (
    monitor(periodicEventStream=None),
    monitor(periodicEventStream={}),
    monitor(severity=4),
    monitor(type="UpperThreshold"),
    monitor(id=401),
    monitor(variable={"name": "ACCurrent"}),
    monitor(component={"name": "EVSE"}),
    monitor(component={"name": "ChargingStation", "instance": "1"}),
    monitor(component={"name": "ChargingStation", "evse": {"id": 1}}),
    monitor(variable={"name": "Power", "instance": "1"}),
    heartbeat_lost_after("SetVariableMonitoring"),
)


V21_CASES: list[tuple[str, object]] = [
    (f"v21.{name}", case)
    for name, cases in (
        ("provisioning.network_profile_by_variables", (
            network_component(name="OCPPCommCtrlr"),
            network_component(instance=None),
            *(variable(n) for n in (
                "OcppCsmsUrl", "OcppTransport", "SecurityProfile", "MessageTimeout",
                "OcppInterface", "ApnEnabled", "VpnEnabled",
            )),
            variable("OcppTransport", "SOAP"),
            variable("ApnEnabled", "true"),
            variable("VpnEnabled", "true"),
            heartbeat_lost_after("SetVariables"),
        )),
        ("provisioning.reset_and_resume", (
            request("Reset", type="Immediate"),
            request("Reset", evseId=1),
            token_invalid(eventType="Started"),
            refused("TransactionEvent", event(triggerReason="ResetCommand")),
            refused("TransactionEvent", event(triggerReason="TxResumed")),
            token_invalid(eventType="Ended"),
            stateful(
                lambda action, payload, reply, seen: (
                    {**reply, "status": "Rejected"}
                    if action == "BootNotification" and any(a == action for a, _ in seen)
                    else reply
                )
            ),
        )),
        ("transactions.limits", (
            limit_answered("maxEnergy", 5000),
            limit_answered("maxTime", 600),
            limit_answered("maxCost", 25),
            refused("TransactionEvent", event(triggerReason="EnergyLimitReached")),
            refused("TransactionEvent", event(triggerReason="TimeLimitReached")),
            refused("TransactionEvent", event(triggerReason="CostLimitReached")),
            invalid("TransactionEvent", event(eventType="Ended")),
        )),
        ("transactions.resumed", (
            refused("TransactionEvent", event(triggerReason="TxResumed")),
            invalid("TransactionEvent", event(triggerReason="TxResumed")),
            refused("TransactionEvent", event(eventType="Ended")),
            stateful(
                lambda action, payload, reply, seen: (
                    {**reply, "status": "Rejected"}
                    if action == "BootNotification" and any(a == action for a, _ in seen)
                    else reply
                )
            ),
        )),
        ("remote_control.trigger_custom", (
            request("TriggerMessage", requestedMessage="Heartbeat"),
            request("TriggerMessage", customTrigger="SomethingElse"),
            heartbeat_lost_after("TriggerMessage"),
        )),
        ("diagnostics.data_collector_log", (
            request("GetLog", logType="DiagnosticsLog"),
            request("GetLog", log={"remoteLocation": ""}),
            refused("LogStatusNotification", lambda p: p["status"] == "Uploading"),
            refused("LogStatusNotification", lambda p: p["status"] == "Uploaded"),
        )),
        ("tariff.default_set", (
            refuses_the_token_at_the_end(),
            request("SetDefaultTariff", evseId=9),
            tariff_changed("SetDefaultTariff", tariffId=""),
            tariff_changed("SetDefaultTariff", currency=""),
            sends("SetDefaultTariff", lambda p: {**p, "tariff": without(p["tariff"], "currency")}),
            sends("SetDefaultTariff", lambda p: {**p, "tariff": without(p["tariff"], "energy")}),
            token_invalid(eventType="Started"),
            refused("TransactionEvent", event(eventType="Ended")),
        )),
        ("tariff.default_refused", (
            request("SetDefaultTariff", evseId=9),
            heartbeat_lost_after("SetDefaultTariff"),
            heartbeat_lost_after("SetDefaultTariff", answers=2),
        )),
        ("tariff.default_cleared", (
            request("ClearTariffs", tariffIds=["another-tariff"]),
            request("ClearTariffs", evseId=9),
            heartbeat_lost_after("ClearTariffs"),
        )),
        ("tariff.transaction_changed", (
            request("ChangeTransactionTariff", transactionId="another"),
            tariff_changed("ChangeTransactionTariff", tariffId=""),
            tariff_changed("ChangeTransactionTariff", currency=""),
            sends(
                "ChangeTransactionTariff",
                lambda p: {**p, "tariff": without(p["tariff"], "currency")},
            ),
            token_invalid(eventType="Started"),
            refused("TransactionEvent", event(triggerReason="TariffChanged")),
            token_invalid(eventType="Ended"),
        )),
        ("tariff.change_refused", (
            request("ChangeTransactionTariff", transactionId="another"),
            tariff_changed("ChangeTransactionTariff", currency=""),
            sends(
                "ChangeTransactionTariff",
                lambda p: {**p, "tariff": without(p["tariff"], "currency")},
            ),
            heartbeat_lost_after("ChangeTransactionTariff"),
            heartbeat_lost_after("ChangeTransactionTariff", answers=2),
            token_invalid(eventType="Ended"),
        )),
        ("tariff.cost_details", (
            refused("TransactionEvent", event(eventType="Started")),
            refused("TransactionEvent", event(eventType="Ended")),
            invalid("TransactionEvent", event(eventType="Ended")),
        )),
        ("payment.vat_number", (
            answered("VatNumberValidation", lambda r: {**r, "status": "Accepted"}),
            answered("VatNumberValidation", lambda r: {**r, "vatNumber": "OTHER"}),
            answered("VatNumberValidation", lambda r: {**r, "evseId": 9}),
            answered("VatNumberValidation", lambda r: without(r, "evseId")),
            refused("VatNumberValidation"),
        )),
        ("payment.settled", (
            refuses_the_token_at_the_end(),
            broken("Authorize", lambda r: {"idTokenInfo": {"status": "Unknown"}}),
            token_invalid(eventType="Started"),
            settlement("Settled"),
            invalid("NotifySettlement"),
        )),
        ("payment.cancelled", (
            refuses_the_token_at_the_end(),
            token_invalid(eventType="Started"),
            answered("TransactionEvent", lambda r: {**r, "totalCost": 2.5}, of_event("Ended")),
            answered("TransactionEvent", lambda r: without(r, "totalCost"), of_event("Ended")),
            settlement("Canceled"),
        )),
        ("payment.not_settled", (
            refuses_the_token_at_the_end(),
            token_invalid(eventType="Started"),
            settlement("Failed"),
            settlement("Rejected"),
        )),
        ("payment.central_cost", (
            refuses_the_token_at_the_end(),
            token_invalid(eventType="Started"),
            answered("TransactionEvent", lambda r: without(r, "totalCost"), of_event("Ended")),
            settlement("Settled"),
        )),
        ("payment.web_payment", (
            request("NotifyWebPaymentStarted", evseId=9),
            heartbeat_lost_after("NotifyWebPaymentStarted"),
        )),
        ("authorization.no_credit", (
            answered("Authorize", lambda r: with_token_status(r, "Accepted")),
            answered("Authorize", lambda r: with_token_status(r, "Invalid")),
            broken("Authorize", lambda r: {"idTokenInfo": {"status": "NoCredit"}}),
        )),
        ("smart_charging.offline_duration", (
            *_DEFAULT_PROFILE_FAULTS,
            with_profile(profile_fields(maxOfflineDuration=None)),
            with_profile(profile_fields(maxOfflineDuration=60)),
            with_profile(profile_fields(invalidAfterOfflineDuration=None)),
            with_profile(profile_fields(invalidAfterOfflineDuration=False)),
            *_ABSOLUTE_FAULTS,
            absolute(profile_fields(maxOfflineDuration=None)),
            absolute(profile_fields(invalidAfterOfflineDuration=None)),
        )),
        ("smart_charging.limit_at_soc", (
            *_DEFAULT_PROFILE_FAULTS,
            with_profile(schedule_fields(limitAtSoC=None)),
            with_profile(schedule_fields(limitAtSoC={"soc": 70, "limit": 6})),
            with_profile(schedule_fields(limitAtSoC={"soc": 80})),
            *_ABSOLUTE_FAULTS,
            absolute(schedule_fields(limitAtSoC=None)),
            absolute(schedule_fields(limitAtSoC={"soc": 70, "limit": 6})),
        )),
        ("smart_charging.randomized_delay", (
            *_DEFAULT_PROFILE_FAULTS,
            with_profile(schedule_fields(randomizedDelay=None)),
            with_profile(schedule_fields(randomizedDelay=60)),
            *_ABSOLUTE_FAULTS,
            absolute(schedule_fields(randomizedDelay=None)),
        )),
        ("smart_charging.priority_profile", (
            with_profile(profile_fields(chargingProfilePurpose="TxDefaultProfile")),
            with_profile(profile_fields(transactionId="42")),
            with_profile(profile_fields(chargingProfileKind="Absolute")),
            with_profile(schedule_fields(startSchedule=_STARTS)),
            with_profile(schedule_fields(duration=3600)),
            *_ABSOLUTE_FAULTS,
            absolute(schedule_fields(duration=3600)),
            with_profile(period_fields(startPeriod=60)),
            with_profile(period_fields(limit=None)),
            with_profile(period_fields(operationMode="CentralSetpoint")),
            request("SetChargingProfile", evseId=9),
            heartbeat_lost_after("SetChargingProfile"),
        )),
        ("smart_charging.priority_requested", (
            request("UsePriorityCharging", activate=False),
            request("UsePriorityCharging", transactionId="another"),
            refused("NotifyPriorityCharging", lambda p: p["activated"]),
            refused("NotifyPriorityCharging", lambda p: not p["activated"]),
            token_invalid(eventType="Started"),
            token_invalid(eventType="Ended"),
        )),
        ("certificates.install_oem_root", (
            request("InstallCertificate", certificateType="V2GRootCertificate"),
            request("InstallCertificate", certificate=""),
            heartbeat_lost_after("InstallCertificate"),
        )),
        ("monitoring.target_delta", (
            monitor(type="Delta"),
            monitor(severity=5),
            monitor(component={"name": "EVSE"}),
            monitor(component={"name": "ChargingStation", "instance": "1"}),
            monitor(component={"name": "ChargingStation", "evse": {"id": 1}}),
            monitor(variable={"name": "ACCurrent"}),
            monitor(variable={"name": "Power", "instance": "1"}),
            monitor(value=None),
            monitor(id=402),
            refused("NotifyEvent", lambda p: not p["eventData"][0]["cleared"]),
            refused("NotifyEvent", lambda p: p["eventData"][0]["cleared"]),
            heartbeat_lost_after("SetVariableMonitoring"),
        )),
        ("monitoring.event_stream_opened", (
            *_STREAM_FAULTS,
            answered("OpenPeriodicEventStream", lambda r: {**r, "status": "Rejected"}),
            refused("OpenPeriodicEventStream"),
            refused("ClosePeriodicEventStream"),
            CsmsBehavior(send_answer="error"),
            CsmsBehavior(send_answer="close"),
        )),
        ("monitoring.event_stream_refused", _STREAM_FAULTS),
        ("monitoring.event_streams", (
            heartbeat_lost_after("GetPeriodicEventStream"),
        )),
        ("display.driver_language", (
            display_fields(messageExtra=None),
            display_fields(messageExtra=[{"format": "UTF8", "content": "Deneme"}]),
            display_fields(message={"format": "UTF8", "content": "Test message"}),
            display_fields(message={"format": "UTF8", "content": "", "language": "en-US"}),
            display_fields(messageExtra=[{"format": "UTF8", "content": "", "language": "tr-TR"}]),
            display_fields(priority="InFront"),
            display_fields(state="Idle"),
            display_fields(transactionId="42"),
            heartbeat_lost_after("SetDisplayMessage"),
        )),
    )
    for case in cases
]


# -- bidirectional power transfer, DER control and battery swapping --------------------


def tx_default(change=lambda payload: payload):
    """``change`` on a TxDefaultProfile, the other purpose a CSMS may send a V2X mode in."""

    def to_default(payload):
        fields = profile_fields(chargingProfilePurpose="TxDefaultProfile", transactionId=None)
        return change(fields(payload))

    return with_profile(to_default)


def _v2x_faults(*extra_period_faults):
    """What every V2X profile row has to notice, on either purpose."""
    return (
        with_profile(profile_fields(transactionId="42")),
        with_profile(profile_fields(chargingProfilePurpose="ChargingStationMaxProfile")),
        with_profile(profile_fields(chargingProfilePurpose="TxDefaultProfile")),
        request("SetChargingProfile", evseId=9),
        tx_default(lambda p: {**p, "evseId": 9}),
        with_profile(period_fields(startPeriod=60)),
        with_profile(period_fields(operationMode=None)),
        with_profile(period_fields(operationMode="ChargingOnly")),
        tx_default(period_fields(operationMode="ChargingOnly")),
        tx_default(profile_fields(chargingProfilePurpose="ChargingStationMaxProfile")),
        tx_default(period_fields(startPeriod=60)),
        heartbeat_lost_after("SetChargingProfile"),
        token_invalid(eventType="Started"),
        token_invalid(eventType="Ended"),
        *(with_profile(period_fields(**fault)) for fault in extra_period_faults),
        *(tx_default(period_fields(**fault)) for fault in extra_period_faults),
    )


def _phases(*names, value=1):
    return [{f"{name}{phase}": value} for name in names for phase in ("", "_L2", "_L3")]


_LIMITS = [*_phases("limit"), *_phases("dischargeLimit", value=-1)]
_SETPOINTS = [*_phases("setpoint"), *_phases("setpointReactive")]
_UPDATE_FAULTS = (
    request("UpdateDynamicSchedule", chargingProfileId=1),
    request("UpdateDynamicSchedule", scheduleUpdate={}),
    request("UpdateDynamicSchedule", scheduleUpdate={"limit": 10}),
    heartbeat_lost_after("UpdateDynamicSchedule"),
)
_PUSH_FAULTS = (
    with_profile(profile_fields(chargingProfileKind="Absolute")),
    with_profile(period_fields(setpoint=None)),
    tx_default(profile_fields(chargingProfileKind="Absolute")),
    tx_default(period_fields(setpoint=None)),
    *_UPDATE_FAULTS,
)


def one_point(curve: str):
    def change(payload):
        schedule = payload["chargingProfile"]["chargingSchedule"][0]
        return period_fields(**{curve: schedule["chargingSchedulePeriod"][0][curve][:1]})(payload)

    return with_profile(change)


def _droop(**fields):
    return sends("SetDERControl", lambda p: {**p, "freqDroop": changed(p["freqDroop"], fields)})


_CURVE = {"priority": 0, "yUnit": "PctMaxW", "curveData": [{"x": 1, "y": 1}]}
_OTHER_CONTROLS = {
    "curve": _CURVE,
    "enterService": {
        "priority": 0, "highVoltage": 253, "lowVoltage": 207, "highFreq": 50.2, "lowFreq": 49.8,
    },
    "fixedPFAbsorb": {"priority": 0, "displacement": 0.95, "excitation": True},
    "fixedPFInject": {"priority": 0, "displacement": 0.95, "excitation": True},
    "fixedVar": {"priority": 0, "setpoint": 10, "unit": "PctMaxVar"},
    "gradient": {"priority": 0, "gradient": 1, "softGradient": 1},
    "limitMaxDischarge": {"priority": 0},
}
_OTHER_TOKEN = {"idToken": "OTHER-DRIVER", "type": "ISO14443"}


V21_CASES += [
    (f"v21.{name}", case)
    for name, cases in (
        ("v2x.central_push", (*_v2x_faults(), *_PUSH_FAULTS)),
        ("v2x.external_setpoint", _v2x_faults()),
        ("v2x.external_limit", _v2x_faults()),
        ("v2x.idle", _v2x_faults(*_LIMITS, *_SETPOINTS)),
        ("v2x.load_balancing", _v2x_faults()),
        ("v2x.central_schedule", (
            *_v2x_faults(),
            with_profile(period_fields(setpoint=None)),
            tx_default(period_fields(setpoint=None)),
            refused("TransactionEvent", event(triggerReason="OperationModeChanged")),
            invalid("TransactionEvent", event(triggerReason="OperationModeChanged")),
        )),
        ("v2x.frequency_push", (*_v2x_faults(*_LIMITS), *_PUSH_FAULTS)),
        ("v2x.frequency_signal", (
            *_v2x_faults(),
            with_profile(period_fields(v2xSignalWattCurve=None)),
            tx_default(period_fields(v2xSignalWattCurve=None)),
            one_point("v2xSignalWattCurve"),
            request("AFRRSignal", signal=0),
            heartbeat_lost_after("AFRRSignal"),
        )),
        ("v2x.frequency_local", (
            *_v2x_faults(*_LIMITS, *_SETPOINTS),
            with_profile(schedule_fields(chargingRateUnit="A")),
            with_profile(period_fields(v2xBaseline=None)),
            with_profile(period_fields(v2xFreqWattCurve=None)),
            tx_default(schedule_fields(chargingRateUnit="A")),
            tx_default(period_fields(v2xBaseline=None)),
            tx_default(period_fields(v2xFreqWattCurve=None)),
            one_point("v2xFreqWattCurve"),
        )),
        ("der.control_set", (
            request("SetDERControl", isDefault=False),
            request("SetDERControl", controlType="VoltVar"),
            sends("SetDERControl", lambda p: without(p, "freqDroop")),
            _droop(startTime="2030-01-01T00:00:00.000Z"),
            _droop(duration=60),
            *(request("SetDERControl", **{key: value}) for key, value in _OTHER_CONTROLS.items()),
            request("GetDERControl", isDefault=False),
            request("GetDERControl", controlType="VoltVar"),
            request("GetDERControl", controlId="another"),
            request("ClearDERControl", isDefault=False),
            request("ClearDERControl", controlType="VoltVar"),
            request("ClearDERControl", controlId="another"),
            refused("ReportDERControl"),
            invalid("ReportDERControl"),
            heartbeat_lost_after("ClearDERControl"),
        )),
        ("der.event", (
            refused("NotifyDERStartStop", lambda p: p["started"]),
            refused("NotifyDERStartStop", lambda p: not p["started"]),
            invalid("NotifyDERStartStop", lambda p: p["started"]),
            refused("NotifyDERAlarm", lambda p: not p["alarmEnded"]),
            refused("NotifyDERAlarm", lambda p: p["alarmEnded"]),
            invalid("NotifyDERAlarm"),
            refused("Heartbeat"),
        )),
        ("battery_swap.refused", (
            request("RequestBatterySwap", idToken=_OTHER_TOKEN),
            heartbeat_lost_after("RequestBatterySwap"),
        )),
        ("battery_swap.completed", (
            request("RequestBatterySwap", idToken=_OTHER_TOKEN),
            refused("BatterySwap", lambda p: p["eventType"] == "BatteryIn"),
            refused("BatterySwap", lambda p: p["eventType"] == "BatteryOut"),
            invalid("BatterySwap"),
            refused("NotifyEvent", lambda p: p["eventData"][0]["actualValue"] == "Occupied"),
            refused("NotifyEvent", lambda p: p["eventData"][0]["actualValue"] == "Available"),
            heartbeat_lost_after("RequestBatterySwap"),
        )),
    )
    for case in cases
]


def test_every_2_1_only_scenario_has_broken_csms_rows():
    assert {scenario_id for scenario_id, _ in V21_CASES} == V21_ONLY_IDS


async def run_2_1(scenario, behavior, queue: Path):
    queue.mkdir()
    adapter = FakeAdapter(behavior, queue_dir=queue)
    prof = profile(**fake_hooks(scenario, "v21", queue))
    return await run_scenario(scenario, adapter, spec("2.1"), prof, False, timing=FAST)


@pytest.mark.parametrize(("scenario_id", "csms"), V21_CASES)
async def test_a_2_1_only_scenario_goes_red_on_the_csms_it_is_about(scenario_id, csms, tmp_path):
    scenario = SCENARIOS["2.1"][scenario_id]
    result = await run_2_1(shrunk(scenario, within=3), csms, tmp_path / "broken")
    assert result.status == "fail", (scenario_id, result.status, result.reason)
    assert "did not call" not in result.reason, (scenario_id, result.reason)


def asks_for_the_tariffs_after(action: str):
    """A CSMS that reads the tariffs back once it has set or cleared one."""

    async def script(station):
        correct = station._csms_calls

        def calls(called, payload):
            correct(called, payload)
            if called == action:
                correct("GetTariffs", {"evseId": 0})

        station._csms_calls = calls

    return script


async def reads_before_it_clears(station):
    """A CSMS that reads the tariffs before it clears them, and clears only what is there."""
    correct = station._csms_calls

    def calls(called, payload):
        if called == "ClearTariffs":
            correct("GetTariffs", {"evseId": 0})
            answer = json.loads(station.emitted[-1][1])[2]
            if answer["status"] != "Accepted":
                return
            payload = {**payload, "tariffIds": [answer["tariffAssignments"][0]["tariffId"]]}
        correct(called, payload)

    station._csms_calls = calls


#: What a correct CSMS may choose instead of what the fake does by default.
V21_ALLOWED = [
    *(
        (f"smart_charging.{name}", case)
        for name in ("offline_duration", "limit_at_soc", "randomized_delay", "priority_profile")
        for case in (
            absolute(),
            absolute(profile_fields(chargingProfileKind="Recurring", recurrencyKind="Daily")),
        )
    ),
    # A CSMS that echoes the limit the station reported has not raised it (E16.FR.08).
    *(("transactions.limits", limit_answered(k, 0)) for k in ("maxEnergy", "maxTime", "maxCost")),
    ("provisioning.reset_and_resume", request("Reset", evseId=0)),
    ("tariff.default_set", request("SetDefaultTariff", evseId=0)),
    ("tariff.default_set", asks_for_the_tariffs_after("SetDefaultTariff")),
    ("tariff.default_refused", asks_for_the_tariffs_after("SetDefaultTariff")),
    ("tariff.default_cleared", sends("ClearTariffs", lambda p: {})),
    ("tariff.default_cleared", sends("ClearTariffs", lambda p: {**p, "evseId": 0})),
    ("tariff.default_cleared", sends("ClearTariffs", lambda p: {**p, "evseId": 1})),
    ("tariff.default_cleared", asks_for_the_tariffs_after("ClearTariffs")),
    ("tariff.default_cleared", reads_before_it_clears),
    ("tariff.default_set", tariff_changed("SetDefaultTariff", currency="TRY")),
    ("tariff.transaction_changed", tariff_changed("ChangeTransactionTariff", currency="TRY")),
    ("tariff.change_refused", tariff_changed("ChangeTransactionTariff", currency="TRY")),
    (
        "provisioning.network_profile_by_variables",
        sends(
            "SetVariables",
            lambda p: {
                **p,
                "setVariableData": [
                    {
                        **d,
                        "component": {**d["component"], "name": d["component"]["name"].upper()},
                        "variable": {"name": d["variable"]["name"].lower()},
                    }
                    for d in p["setVariableData"]
                ],
            },
        ),
    ),
    ("transactions.limits", answered("TransactionEvent", lambda r: {**r, "totalCost": 1.5})),
    (
        "transactions.limits",
        answered(
            "TransactionEvent",
            lambda r: {**r, "transactionLimit": {"maxCost": 50}},
            event(eventType="Started"),
        ),
    ),
    (
        "payment.cancelled",
        answered("TransactionEvent", lambda r: {**r, "totalCost": 0.0}, of_event("Ended")),
    ),
    *(
        (f"smart_charging.{name}", case)
        for name in ("offline_duration", "limit_at_soc", "randomized_delay")
        for case in (
            request("SetChargingProfile", evseId=0),
            with_profile(
                lambda p: schedule_fields(startSchedule=_STARTS)(
                    profile_fields(chargingProfileKind="Absolute")(p)
                )
            ),
            with_profile(period_fields(operationMode="ChargingOnly", numberPhases=1)),
        )
    ),
    ("smart_charging.priority_profile", request("SetChargingProfile", evseId=0)),
    (
        "smart_charging.priority_requested",
        sends("UsePriorityCharging", lambda p: {**p, "transactionId": p["transactionId"].upper()}),
    ),
    ("monitoring.target_delta", monitor(variable={"name": "power"})),
    ("monitoring.event_stream_opened", monitor(periodicEventStream={"values": 10})),
]


def upper_case_transaction(payload):
    profile = payload["chargingProfile"]
    return profile_fields(transactionId=profile["transactionId"].upper())(payload)


def two_periods(payload):
    given = payload["chargingProfile"]
    schedule = given["chargingSchedule"][0]
    first = schedule["chargingSchedulePeriod"][0]
    periods = [first, {**first, "startPeriod": 600}]
    changed_schedule = {**schedule, "chargingSchedulePeriod": periods}
    return {**payload, "chargingProfile": {**given, "chargingSchedule": [changed_schedule]}}


_V2X_PUSHED = ("central_push", "frequency_push")
_V2X_ANY_KIND = (
    "external_setpoint", "external_limit", "idle", "load_balancing", "central_schedule",
    "frequency_signal", "frequency_local",
)

V21_ALLOWED += [
    *(
        (f"v2x.{name}", case)
        for name in (*_V2X_PUSHED, *_V2X_ANY_KIND)
        for case in (
            tx_default(),
            tx_default(lambda p: {**p, "evseId": 0}),
            with_profile(upper_case_transaction),
        )
    ),
    *(
        (f"v2x.{name}", case)
        for name in _V2X_ANY_KIND
        for case in (
            absolute(),
            absolute(profile_fields(chargingProfileKind="Recurring", recurrencyKind="Daily")),
            with_profile(profile_fields(chargingProfileKind="Dynamic")),
            with_profile(two_periods),
        )
    ),
    ("v2x.idle", with_profile(period_fields(preconditioningRequest=True, evseSleep=True))),
    ("v2x.external_setpoint", with_profile(period_fields(limit=11000, dischargeLimit=-11000))),
    ("v2x.external_limit", with_profile(period_fields(limit=11000))),
    ("v2x.load_balancing", with_profile(period_fields(limit=11000))),
    ("v2x.central_schedule", with_profile(period_fields(limit=11000, dischargeLimit=-11000))),
    ("v2x.central_schedule", with_profile(period_fields(setpoint=0))),
    ("v2x.frequency_local", with_profile(period_fields(v2xSignalWattCurve=None))),
    ("der.control_set", sends("GetDERControl", lambda p: {"requestId": p["requestId"]})),
    ("der.control_set", request("GetDERControl", isDefault=True, controlId="DROOP-1")),
    ("der.control_set", sends("ClearDERControl", lambda p: {"isDefault": True})),
    (
        "der.control_set",
        sends("ClearDERControl", lambda p: {"isDefault": True, "controlId": "DROOP-1"}),
    ),
    (
        "battery_swap.completed",
        request("RequestBatterySwap", idToken={"idToken": "valid-token-1", "type": "Central"}),
    ),
    (
        "battery_swap.refused",
        request("RequestBatterySwap", idToken={"idToken": "valid-token-1", "type": "Central"}),
    ),
]


@pytest.mark.parametrize(("name", "csms"), V21_ALLOWED)
async def test_a_2_1_only_scenario_passes_the_allowed_variants(name, csms, tmp_path):
    result = await run_2_1(SCENARIOS["2.1"][f"v21.{name}"], csms, tmp_path / "allowed")
    assert result.status == "pass", result.reason


def reads_the_tariffs_when(action: str, wanted, answers: list):
    """A CSMS that sends GetTariffs once it has answered an ``action`` that ``wanted`` picks.
    ``answers`` collects what the station says."""

    async def script(station):
        def after(called, payload):
            if called == action and wanted(station, payload):
                station._csms_calls("GetTariffs", {"evseId": 0})
                answers.append(json.loads(station.emitted[-1][1])[2])

        station.after_answer = after

    return script


async def test_a_2_1_csms_that_reads_a_set_default_tariff_gets_it(tmp_path):
    answers, ids = [], []

    def wanted(station, payload):
        if payload["eventType"] != "Started":
            return False
        ids.append(payload["transactionInfo"]["tariffId"])
        return True

    csms = reads_the_tariffs_when("TransactionEvent", wanted, answers)
    result = await run_2_1(SCENARIOS["2.1"]["v21.tariff.default_set"], csms, tmp_path / "read")
    assert result.status == "pass", result.reason
    (answer,), (tariff_id,) = answers, ids
    assert answer["status"] == "Accepted"
    assert [a["tariffId"] for a in answer["tariffAssignments"]] == [tariff_id]


async def test_a_2_1_csms_that_reads_after_clearing_gets_no_tariff(tmp_path):
    answers = []

    def wanted(station, payload):
        return any(d == "from_csms" and '"ClearTariffs"' in text for d, text in station.emitted)

    csms = reads_the_tariffs_when("Heartbeat", wanted, answers)
    result = await run_2_1(SCENARIOS["2.1"]["v21.tariff.default_cleared"], csms, tmp_path / "read")
    assert result.status == "pass", result.reason
    assert [a["status"] for a in answers] == ["NoTariff"]


@pytest.mark.parametrize(
    ("name", "starts_with"),
    [
        ("tariff.cost_details", lambda p: p["transactionInfo"].get("chargingState") == "Charging"),
        ("tariff.default_set", of_event("Started")),
        ("tariff.transaction_changed", lambda p: p["triggerReason"] == "TariffChanged"),
        ("payment.settled", of_event("Started")),
        ("payment.not_settled", of_event("Started")),
    ],
)
async def test_a_charging_period_starts_when_its_tariff_does(name, starts_with, tmp_path):
    """``startPeriod`` is the start of the period, not the time the transaction ends."""
    events = []

    async def csms(station):
        correct = station.default_reply

        def reply_for(called, payload):
            if called == "TransactionEvent":
                events.append(payload)
                time.sleep(0.005)  # so that two events never share a millisecond
            return correct(called, payload)

        station.reply_for = reply_for

    result = await run_2_1(SCENARIOS["2.1"][f"v21.{name}"], csms, tmp_path / "periods")
    assert result.status == "pass", result.reason
    start = next(p for p in events if starts_with(p))
    assert start["eventType"] != "Ended"
    (period,) = events[-1]["costDetails"]["chargingPeriods"]
    assert period["startPeriod"] == start["timestamp"]


# -- the case of component and variable names, and the operation mode of a plain profile ---


def with_periods(value, **fields):
    """``value`` with ``fields`` added to every period of every charging schedule."""
    if isinstance(value, dict):
        changed = {k: with_periods(v, **fields) for k, v in value.items()}
        return {**changed, **fields} if "startPeriod" in value else changed
    return [with_periods(v, **fields) for v in value] if isinstance(value, list) else value


async def run_2_1_with_mode(name: str, mode: str, tmp_path: Path):
    scenario = shrunk(SCENARIOS["2.1"][f"v21.smart_charging.{name}"], within=3)
    action = "RequestStartTransaction" if name == "start_with_profile" else "SetChargingProfile"
    csms = call_changed(action, lambda p: with_periods(p, operationMode=mode))
    adapter = FakeAdapter(csms, queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, "v21", tmp_path))
    result = await run_scenario(scenario, adapter, spec("2.1"), prof, False, timing=FAST)
    assert adapter.calls(action, "from_csms"), "the CSMS never sent a profile"
    return result


@pytest.mark.parametrize("name", LIMIT_SCENARIOS)
async def test_a_2_1_profile_in_another_operation_mode_fails(name, tmp_path):
    result = await run_2_1_with_mode(name, "CentralSetpoint", tmp_path)
    assert result.status == "fail", result.reason
    assert "did not call" not in result.reason, result.reason


@pytest.mark.parametrize("name", LIMIT_SCENARIOS)
async def test_a_2_1_profile_may_name_the_default_operation_mode(name, tmp_path):
    result = await run_2_1_with_mode(name, "ChargingOnly", tmp_path)
    assert result.status == "pass", result.reason


def with_other_case(value):
    """``value`` with the names of every component and variable in another case."""
    if isinstance(value, dict):
        changed = {k: with_other_case(v) for k, v in value.items()}
        for key in ("component", "variable"):
            if isinstance(changed.get(key), dict):
                name = changed[key]["name"]
                changed[key] = {**changed[key], "name": name.swapcase()}
        return changed
    return [with_other_case(v) for v in value] if isinstance(value, list) else value


OTHER_CASE = [
    *(
        (f"monitoring.{name}", action)
        for name, action in (
            ("periodic", "SetVariableMonitoring"),
            ("report_by_both", "GetMonitoringReport"),
            ("report_by_variable", "GetMonitoringReport"),
            ("set_many", "SetVariableMonitoring"),
            ("set_one", "SetVariableMonitoring"),
        )
    ),
    ("provisioning.get_variables_many", "GetVariables"),
    ("provisioning.report_custom", "GetReport"),
    ("provisioning.set_variables_many", "SetVariables"),
]


@pytest.mark.parametrize("version", ["2.0.1", "2.1"])
@pytest.mark.parametrize(("name", "action"), OTHER_CASE)
async def test_a_csms_may_write_names_in_another_case(name, action, version, tmp_path):
    folder = VERSION_DIR[version]
    scenario = shrunk(SCENARIOS[version][f"{folder}.{name}"], within=3)
    adapter = FakeAdapter(call_changed(action, with_other_case), queue_dir=tmp_path)
    prof = profile(**fake_hooks(scenario, folder, tmp_path))
    result = await run_scenario(scenario, adapter, spec(version), prof, False, timing=FAST)
    assert adapter.calls(action, "from_csms")
    assert result.status == "pass", result.reason
