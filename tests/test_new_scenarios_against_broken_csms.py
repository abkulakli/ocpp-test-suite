"""Each wire scenario added after release 0.2 fails (or warns) on a CSMS that breaks its rule.

A scenario that cannot go red proves nothing, so every one of them runs here twice against the
fake adapter: against a correct CSMS (it passes) and against a CSMS broken in exactly the way
the scenario checks (it fails, or warns where the scenario says a warning is the right verdict).
The scenarios that wait for a CSMS-initiated call run with a hook that does nothing, so the CSMS
never calls and the awaited action is named in the failure.
"""

from __future__ import annotations

import dataclasses
import shlex
from pathlib import Path

import pytest
from fake_adapter import CsmsBehavior, FakeAdapter

from ocpp_test_suite.adapters import StationSpec
from ocpp_test_suite.executor import Timing, run_scenario
from ocpp_test_suite.loader import load_scenarios
from ocpp_test_suite.model import Await
from ocpp_test_suite.profile import Profile
from ocpp_test_suite.runner import packaged_root

FAST = Timing(poll_interval=0.01, grace=0.3, boot_interval_bounds=(0.0, 0.05))
VALID = "VALID-TOKEN-1"
INVALID = "INVALID-TOKEN-1"
GARBAGE = {"unexpected": "garbage"}
HOOK = Path(__file__).parent / "acceptance" / "hooks" / "fake_csms_call.sh"


VERSION_DIR = {"1.6": "v16", "2.0.1": "v201", "2.1": "v21"}
VERSIONS = tuple(VERSION_DIR)


def scenarios(ocpp: str) -> dict[str, object]:
    return {s.id: s for s in load_scenarios(packaged_root(), VERSION_DIR[ocpp])}


SCENARIOS = {ocpp: scenarios(ocpp) for ocpp in VERSIONS}


def profile(**hooks: str) -> Profile:
    return Profile(
        id_tokens={"valid": VALID, "invalid": INVALID},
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


async def verdict(ocpp: str, scenario_id: str, behavior=None, prof: Profile | None = None):
    scenario = SCENARIOS[ocpp][scenario_id]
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
]


# OCPP 2.1 keeps these rules, so each 2.0.1 row has a 2.1 twin: the same CSMS fault, the v21 id.
WIRE_CASES += [
    ("2.1", scenario_id.replace("v201.", "v21.", 1), csms, expected)
    for ocpp, scenario_id, csms, expected in WIRE_CASES
    if ocpp == "2.0.1"
]


def test_every_wire_scenario_with_a_row_in_2_0_1_has_the_same_row_in_2_1():
    rows = {(o, i) for o, i, _, _ in WIRE_CASES}
    assert {i for o, i in rows if o == "2.1"} == {
        i.replace("v201.", "v21.", 1) for o, i in rows if o == "2.0.1"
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


def hook_scenarios(ocpp: str) -> list[str]:
    """Every packaged scenario that triggers a hook and then awaits a CSMS call."""
    out = []
    for scenario_id, scenario in SCENARIOS[ocpp].items():
        if any(type(step).__name__ == "Trigger" for step in scenario.steps):
            out.append(scenario_id)
    return sorted(out)


def shrunk(scenario):
    """The same scenario with short waits, so a missing CSMS call fails in a blink."""
    steps = tuple(
        dataclasses.replace(step, within=0.3) if isinstance(step, Await) else step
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
    version = VERSION_DIR[ocpp]
    from acceptance.common import HOOKS  # the hook name -> fake CSMS call table

    hooks = {}
    for step in scenario.steps:
        if type(step).__name__ == "Trigger":
            action, param = HOOKS[version][step.hook]
            hooks[step.hook] = (
                f"FAKE_CSMS_QUEUE={shlex.quote(str(tmp_path))} sh {shlex.quote(str(HOOK))} "
                f"{action} {param}"
            ).strip()
    adapter = FakeAdapter(CsmsBehavior(), queue_dir=tmp_path)
    result = await run_scenario(scenario, adapter, spec(ocpp), profile(**hooks), False, timing=FAST)
    assert result.status == "pass", (scenario_id, result.reason)


#: The same command with the other value, so a hook that names the wrong thing is a real call.
OTHER_PARAM = {
    "Inoperative": "Operative",
    "Operative": "Inoperative",
    "Heartbeat": "StatusNotification",
    "StatusNotification": "Heartbeat",
    "Soft": "Hard",
    "Hard": "Soft",
    "OnIdle": "Immediate",
    "Immediate": "OnIdle",
}


#: Scenarios whose match this mutation cannot reach: the reset scenarios accept both reset types
#: on purpose, and the stop scenarios match a transaction id the scenario captured itself.
NOT_REACHED_BY_THE_MUTATION = {
    "v16.core.remote_stop",
    "v201.remote_control.request_stop",
    "v201.provisioning.reset_on_idle",
    "v201.provisioning.reset_with_transaction",
    "v21.remote_control.request_stop",
    "v21.provisioning.reset_on_idle",
    "v21.provisioning.reset_with_transaction",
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
