"""The end-to-end rig under nightly/: profiles, hooks, compose files and the results page."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml
from test_distribution import BANNED
from test_packaged_scenarios import V21_ONLY_HOOKS

from ocpp_test_suite.model import Trigger
from ocpp_test_suite.profile import FEATURES, load_profile
from ocpp_test_suite.runner import collect_scenarios

REPO = Path(__file__).resolve().parents[1]
NIGHTLY = REPO / "nightly"
E2E = REPO / "docs" / "e2e-phase1.md"
CSMS = {
    "steve": ("1.6", NIGHTLY / "hooks" / "steve.sh"),
    "citrineos": ("2.0.1", NIGHTLY / "hooks" / "citrineos.sh"),
    "citrineos-21": ("2.1", NIGHTLY / "hooks" / "citrineos.sh"),
}


def _hooks_used(ocpp: str) -> set[str]:
    scenarios = collect_scenarios(ocpp)
    return {step.hook for s in scenarios for step in s.steps if isinstance(step, Trigger)}


#: What a 2.1 scenario can require that CitrineOS does not serve, and why. The scenarios that
#: need one of these are skipped in the 2.1 run. A new entry needs a try on the rig.
CITRINEOS_LACKS = {
    "hooks.reset_and_resume": "its reset route refuses the type ImmediateAndResume",
    "hooks.trigger_custom": "its triggerMessage route refuses CustomTrigger",
    "hooks.get_data_collector_log": "its getLog route refuses DataCollectorLog",
    "hooks.clear_tariffs": "it has no route that sends ClearTariffs",
    "hooks.change_transaction_tariff": "it has no route that sends ChangeTransactionTariff",
    "hooks.notify_web_payment": "it has no route that sends NotifyWebPaymentStarted",
    "features.payment_terminal": "it answers a DirectPayment token it has not seen with Unknown",
    "hooks.use_priority_charging": "it has no route that sends UsePriorityCharging",
    "hooks.get_periodic_event_streams": "it has no route that sends GetPeriodicEventStream",
    "hooks.install_oem_root": "its installCertificate route refuses OEMRootCertificate",
    "hooks.set_variable_monitoring_target_delta": "its monitoring route refuses TargetDelta",
    "hooks.set_priority_profile": "its profile route refuses the purpose PriorityCharging",
    "hooks.set_v2x_central_push": "its profile route refuses the kind Dynamic",
    "hooks.set_v2x_central_frequency": "its profile route refuses the kind Dynamic",
    "hooks.update_dynamic_schedule": "it has no route that sends UpdateDynamicSchedule",
    "hooks.set_v2x_idle": "its profile route requires a limit, which an Idle period must not have",
    "hooks.set_v2x_frequency": "its profile route requires a limit, which LocalFrequency forbids",
    "hooks.afrr_signal": "it has no route that sends AFRRSignal",
    "hooks.set_der_control": "it has no route that sends SetDERControl",
    "hooks.get_der_control": "it has no route that sends GetDERControl",
    "hooks.clear_der_control": "it has no route that sends ClearDERControl",
    "hooks.request_battery_swap": "it has no route that sends RequestBatterySwap",
    "features.der_control": "it answers NotifyDERStartStop and NotifyDERAlarm with a CallError",
    "features.battery_swap": "it answers BatterySwap with a CallError",
}

ONLY_21_FEATURES = ("payment_terminal", "der_control", "battery_swap")


def _lacked(kind: str) -> set[str]:
    """The names of one kind (``hooks`` or ``features``) in CITRINEOS_LACKS."""
    return {key.partition(".")[2] for key in CITRINEOS_LACKS if key.startswith(kind + ".")}


# -- profiles ------------------------------------------------------------------------------


@pytest.mark.parametrize("name", CSMS)
def test_each_profile_loads_and_defines_every_hook_its_scenarios_use(name):
    ocpp, script = CSMS[name]
    profile = load_profile(NIGHTLY / "profiles" / f"{name}.yaml")
    lacked = _lacked("hooks") if name == "citrineos-21" else set()
    assert set(profile.hooks) == _hooks_used(ocpp) - lacked
    prefix = "CITRINEOS_OCPP=2.1 " if name == "citrineos-21" else ""
    for command in profile.hooks.values():
        assert command.startswith(f"{prefix}nightly/hooks/{script.name} ")


@pytest.mark.parametrize("name", CSMS)
def test_every_hook_in_a_profile_has_a_branch_in_its_script(name):
    _, script = CSMS[name]
    profile = load_profile(NIGHTLY / "profiles" / f"{name}.yaml")
    text = script.read_text(encoding="utf-8")
    for hook in profile.hooks:
        assert re.search(rf"^\s+{hook}\)", text, re.M), hook


@pytest.mark.parametrize("name", ["citrineos", "citrineos-21"])
def test_the_citrineos_tokens_pass_the_iso14443_format_check(name):
    profile = load_profile(NIGHTLY / "profiles" / f"{name}.yaml")
    for token in profile.id_tokens.values():
        assert re.fullmatch(r"[0-9A-Fa-f]{8}|[0-9A-Fa-f]{14}", token)


CITRINEOS_TOKENS = ("valid", "invalid", "expired", "blocked", "sibling", "master")


def test_every_entry_of_the_citrineos_gap_list_is_still_needed():
    profile = load_profile(NIGHTLY / "profiles" / "citrineos-21.yaml")
    required = {key for s in collect_scenarios("2.1") for key in s.requires}
    for key, reason in CITRINEOS_LACKS.items():
        assert reason
        assert key in required, f"no 2.1 scenario requires {key} any more"
        assert not profile.has(key), f"the profile serves {key}, take it off the list"
    missing = sorted(key for key in required if not profile.has(key))
    assert missing == sorted(CITRINEOS_LACKS)


def run_seed(tmp_path, *args):
    """Run seed.sh with a ``docker`` that keeps the SQL; return the result and the SQL or None."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    sql = tmp_path / "seed.sql"
    sql.unlink(missing_ok=True)
    docker = bin_dir / "docker"
    docker.write_text(f'#!/bin/sh\ncat > "{sql}"\n')
    docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
    done = subprocess.run(
        ["sh", str(NIGHTLY / "citrineos" / "seed.sh"), *args],
        env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=20,
    )
    return done, sql.read_text() if sql.exists() else None


#: One row of the VALUES list: token, status and the group token it belongs to.
SEED_ROW = re.compile(r"\('([0-9A-Fa-f]+)', '(\w+)', (NULL|'[0-9A-F]+')\)")


def test_the_seed_adds_every_known_token_of_the_2_0_1_profile_and_the_group(tmp_path):
    tokens = load_profile(NIGHTLY / "profiles" / "citrineos.yaml").id_tokens
    assert set(tokens) == set(CITRINEOS_TOKENS)
    assert len(set(tokens.values())) == len(tokens)
    done, sql = run_seed(tmp_path)
    assert done.returncode == 0, done.stderr
    assert sorted(SEED_ROW.findall(sql)) == sorted(
        [
            (tokens["valid"], "Accepted", "'C0DE0001'"),
            (tokens["sibling"], "Accepted", "'C0DE0001'"),
            # A token of the master group may not start a transaction, so it has its own group.
            (tokens["master"], "Accepted", "'C0DE0002'"),
            (tokens["expired"], "Expired", "NULL"),
            (tokens["blocked"], "Blocked", "NULL"),
        ]
    )
    for group in ("C0DE0001", "C0DE0002"):
        assert f"('{group}', 'Central', 'Accepted', 1, now(), now())" in sql
    assert """g."idToken" = t.group_token""" in sql
    # A second run moves a row that already exists to its group.
    assert '"groupAuthorizationId" = EXCLUDED."groupAuthorizationId"' in sql


def test_the_seed_takes_another_valid_token(tmp_path):
    done, sql = run_seed(tmp_path, "0123ABCD")
    assert done.returncode == 0, done.stderr
    assert ("0123ABCD", "Accepted", "'C0DE0001'") in SEED_ROW.findall(sql)


def test_the_seed_refuses_a_token_that_is_not_hexadecimal(tmp_path):
    done, sql = run_seed(tmp_path, "0123ABCG")
    assert done.returncode == 1 and sql is None, "nothing may be written"
    assert "seed.sh: the token must be hexadecimal" in done.stderr


def test_a_second_seed_run_restores_the_status_of_an_existing_row(tmp_path):
    done, sql = run_seed(tmp_path)
    assert done.returncode == 0, done.stderr
    update = sql.split('ON CONFLICT ("tenantId", "idToken", "idTokenType") DO UPDATE')[1]
    assert "SET status = EXCLUDED.status," in update


@pytest.mark.parametrize(
    "token",
    ["A1B2C3D5", "a1b2c3d6", "DEADBEE1", "deadbee1", "B10CBEEF", "b10cBeef", "c0de000f"]
)
def test_the_seed_refuses_a_valid_token_it_already_uses_for_another_role(tmp_path, token):
    done, sql = run_seed(tmp_path, token)
    assert done.returncode == 1 and sql is None, "nothing may be written"
    assert f"seed.sh: {token} is already the" in done.stderr


def test_the_two_citrineos_profiles_differ_in_hook_prefix_and_station_serial():
    one = load_profile(NIGHTLY / "profiles" / "citrineos.yaml")
    two = load_profile(NIGHTLY / "profiles" / "citrineos-21.yaml")
    assert one.station["serial"] != two.station["serial"], "CitrineOS keeps one record per id"
    assert {**one.station, "serial": None} == {**two.station, "serial": None}
    # The 2.1 set holds the 2.0.1 scenarios, so it needs the same tokens, EVSEs and features.
    for field in ("id_token_type", "connector_id", "evse_id", "second_evse_id"):
        assert getattr(one, field) == getattr(two, field), field
    # What only 2.1 has comes on top: one token and the hooks of its new scenarios.
    assert two.id_tokens == {**one.id_tokens, "no_credit": "C0DE000F"}
    # The 2.0.1 profile leaves out the features of 2.1 whatever 2.1 lacks.
    assert one.features == tuple(name for name in FEATURES if name not in ONLY_21_FEATURES)
    assert two.features == tuple(name for name in FEATURES if name not in _lacked("features"))
    shared = {k: v for k, v in two.hooks.items() if k not in V21_ONLY_HOOKS}
    assert {k: v.removeprefix("CITRINEOS_OCPP=2.1 ") for k, v in shared.items()} == one.hooks


def test_the_citrineos_profile_turns_on_every_optional_feature():
    features = load_profile(NIGHTLY / "profiles" / "citrineos.yaml").features
    # This 2.0.1 profile leaves out what only OCPP 2.1 has.
    assert features == tuple(name for name in FEATURES if name not in ONLY_21_FEATURES)


def test_the_citrineos_rig_cannot_reach_the_outside_certificate_services():
    compose = yaml.safe_load((NIGHTLY / "citrineos" / "docker-compose.yml").read_text("utf-8"))
    hosts = compose["services"]["citrine"]["extra_hosts"]
    assert sorted(hosts) == [
        "acme-staging-v02.api.letsencrypt.org:127.0.0.1",
        "acme-v02.api.letsencrypt.org:127.0.0.1",
        "hubject.stoplight.io:127.0.0.1",
        "open.plugncharge-test.hubject.com:127.0.0.1",
    ]


# -- hook scripts, with curl replaced by a recorder -----------------------------------------


@pytest.fixture
def fake_curl(tmp_path):
    """A curl that records its arguments and answers 200 with a body the test chooses."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "curl.json"
    script = bin_dir / "curl"
    script.write_text(
        "#!/bin/sh\n"
        'out=""; status="${FAKE_CURL_STATUS:-200}"; write=\n'
        'for a in "$@"; do\n'
        '  if [ "$prev" = -o ]; then out=$a; fi\n'
        '  if [ "$a" = -w ]; then write=1; fi\n'
        "  prev=$a\n"
        "done\n"
        f'python3 -I -c \'import json,sys; json.dump(sys.argv[1:], open("{log}", "w"))\' "$@"\n'
        'printf "%s" "$FAKE_CURL_BODY" > "$out"\n'
        # Like curl, print the status only when -w asks for it.
        '[ -z "$write" ] || printf "%s" "$status"\n'
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)

    def run(script_path, hook, env=None, body='[{"success":true}]', status="200"):
        full = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "FAKE_CURL_BODY": body,
            "FAKE_CURL_STATUS": status,
            **(env or {}),
        }
        done = subprocess.run(
            ["sh", str(script_path), hook], env=full, capture_output=True, text=True, timeout=20
        )
        args = json.loads(log.read_text()) if log.exists() else None
        log.unlink(missing_ok=True)
        return done, args

    return run


CIT_ENV = {
    "OCPP_CP_ID": "CP1",
    "OCPP_EVSE_ID": "2",
    "OCPP_CONNECTOR_ID": "3",
    "OCPP_ID_TOKEN": "A1B2C3D4",
    "OCPP_TRANSACTION_ID": "tx-1",
}
STEVE_ENV = {
    **CIT_ENV,
    "STEVE_PASSWORD": "pw",
    "OCPP_TRANSACTION_ID": "42",
    "OCPP_RESERVATION_ID": "7",
    "STEVE_DEFAULT_PROFILE_PK": "11",
    "STEVE_TX_PROFILE_PK": "12",
}
STEVE_OK = '{"successResponses":[{"chargeBoxId":"CP1","response":{"status":"Accepted"}}]}'


def _body(args):
    return json.loads(args[args.index("-d") + 1])


def _url(args):
    return args[-1]


@pytest.mark.parametrize(
    ("hook", "path", "expected"),
    [
        ("reset_on_idle", "configuration/reset", {"type": "OnIdle"}),
        ("reset_with_transaction", "configuration/reset", {"type": "Immediate"}),
        ("request_stop", "evdriver/requestStopTransaction", {"transactionId": "tx-1"}),
        (
            "trigger_status_notification",
            "configuration/triggerMessage",
            {"requestedMessage": "StatusNotification", "evse": {"id": 2, "connectorId": 3}},
        ),
        *[
            (
                hook,
                "configuration/triggerMessage",
                {"requestedMessage": message, **where},
            )
            for hook, message, where in (
                ("trigger_meter_values", "MeterValues", {"evse": {"id": 2}}),
                ("trigger_meter_values_all", "MeterValues", {}),
                ("trigger_transaction_event", "TransactionEvent", {"evse": {"id": 2}}),
                ("trigger_transaction_event_all", "TransactionEvent", {}),
                ("trigger_log_status", "LogStatusNotification", {}),
                ("trigger_firmware_status", "FirmwareStatusNotification", {}),
            )
        ],
        *[
            (
                f"change_{what}_{status.lower()}",
                "configuration/changeAvailability",
                {"operationalStatus": status, **where},
            )
            for what, where in (
                ("connector", {"evse": {"id": 2, "connectorId": 3}}),
                ("station", {}),
            )
            for status in ("Inoperative", "Operative")
        ],
        (
            "get_transaction_status",
            "transactions/getTransactionStatus",
            {"transactionId": "tx-1"},
        ),
        ("get_transaction_status_all", "transactions/getTransactionStatus", {}),
        ("reset_evse_on_idle", "configuration/reset", {"type": "OnIdle", "evseId": 2}),
        ("reset_evse_immediate", "configuration/reset", {"type": "Immediate", "evseId": 2}),
        (
            "get_variables_many",
            "monitoring/getVariables",
            {
                "getVariableData": [
                    {
                        "component": {"name": "OCPPCommCtrlr"},
                        "variable": {"name": "HeartbeatInterval"},
                    },
                    {"component": {"name": "AuthCtrlr"}, "variable": {"name": "Enabled"}},
                ]
            },
        ),
        (
            "set_variables_many",
            "monitoring/setVariables",
            {
                "setVariableData": [
                    {
                        "attributeValue": "300",
                        "component": {"name": "OCPPCommCtrlr"},
                        "variable": {"name": "HeartbeatInterval"},
                    },
                    {
                        "attributeValue": "60",
                        "component": {"name": "SampledDataCtrlr"},
                        "variable": {"name": "TxUpdatedInterval"},
                    },
                ]
            },
        ),
        (
            "set_network_profile",
            "configuration/setNetworkProfile",
            {
                "configurationSlot": 1,
                "connectionData": {
                    "ocppVersion": "OCPP20",
                    "ocppTransport": "JSON",
                    "ocppCsmsUrl": "wss://csms.example.invalid/ocpp",
                    "messageTimeout": 30,
                    "securityProfile": 2,
                    "ocppInterface": "Wired0",
                },
            },
        ),
    ],
)
def test_citrineos_hooks_send_the_documented_request(fake_curl, hook, path, expected):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == f"http://127.0.0.1:18080/ocpp/2.0.1/{path}?identifier=CP1&tenantId=1"
    assert _body(args) == expected


CIT_21_ENV = {**CIT_ENV, "CITRINEOS_OCPP": "2.1"}
CIT_21_URL = "http://127.0.0.1:18080/ocpp/2.1/"


def test_citrineos_network_variables_hook_writes_the_whole_connection_in_one_request(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "set_network_variables", CIT_21_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == f"{CIT_21_URL}monitoring/setVariables?identifier=CP1&tenantId=1"
    values = {
        "OcppCsmsUrl": "wss://csms.example.invalid/ocpp",
        "OcppTransport": "JSON",
        "OcppInterface": "Wired0",
        "MessageTimeout": "30",
        "SecurityProfile": "2",
        "ApnEnabled": "false",
        "VpnEnabled": "false",
    }
    component = {"name": "NetworkConfiguration", "instance": "2"}
    assert _body(args) == {
        "setVariableData": [
            {"attributeValue": value, "component": component, "variable": {"name": name}}
            for name, value in values.items()
        ]
    }


@pytest.mark.parametrize(
    ("hook", "purpose", "kind", "limit", "profile_members", "schedule_members"),
    [
        (
            "set_profile_offline_duration",
            "TxDefaultProfile",
            "Relative",
            16,
            {"maxOfflineDuration": 600, "invalidAfterOfflineDuration": True},
            {},
        ),
        (
            "set_profile_limit_at_soc",
            "TxDefaultProfile",
            "Relative",
            16,
            {},
            {"limitAtSoC": {"soc": 80, "limit": 6}},
        ),
        (
            "set_profile_randomized_delay",
            "TxDefaultProfile",
            "Relative",
            16,
            {},
            {"randomizedDelay": 600},
        ),
    ],
)
def test_citrineos_2_1_profile_hooks_send_the_documented_request(
    fake_curl, hook, purpose, kind, limit, profile_members, schedule_members
):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_21_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == f"{CIT_21_URL}smartcharging/setChargingProfile?identifier=CP1&tenantId=1"
    body = _body(args)
    profile = body["chargingProfile"]
    (schedule,) = profile["chargingSchedule"]
    for number in (profile.pop("id"), schedule.pop("id")):
        assert type(number) is int and 0 < number < 2**31
    expected = _profile(purpose, kind, limit, **profile_members)
    expected["chargingSchedule"][0].update(schedule_members)
    assert body == {"evseId": 2, "chargingProfile": expected}


@pytest.mark.parametrize(
    ("hook", "period"),
    [
        ("set_v2x_external_setpoint", {"operationMode": "ExternalSetpoint"}),
        ("set_v2x_external_limit", {"operationMode": "ExternalLimits"}),
        ("set_v2x_load_balancing", {"operationMode": "LocalLoadBalancing"}),
        ("set_v2x_central_schedule", {"operationMode": "CentralSetpoint", "setpoint": -5000}),
    ],
)
@pytest.mark.parametrize("running", [None, "tx-9"])
def test_citrineos_v2x_hooks_send_the_documented_request(fake_curl, hook, period, running):
    env = {**CIT_21_ENV, "OCPP_TRANSACTION_ID": running or ""}
    done, args = fake_curl(CSMS["citrineos"][1], hook, env)
    assert done.returncode == 0, done.stderr
    assert _url(args) == f"{CIT_21_URL}smartcharging/setChargingProfile?identifier=CP1&tenantId=1"
    body = _body(args)
    profile = body["chargingProfile"]
    (schedule,) = profile["chargingSchedule"]
    assert args[args.index("-d") + 1].count("operationMode") == 1
    assert profile.pop("id") == 4002
    number = schedule.pop("id")
    assert type(number) is int and 0 < number < 2**31
    tx = {"transactionId": running} if running else {}
    assert body == {
        "evseId": 2,
        "chargingProfile": {
            "stackLevel": 0,
            "chargingProfilePurpose": "TxProfile" if running else "TxDefaultProfile",
            "chargingProfileKind": "Relative",
            **tx,
            "chargingSchedule": [
                {
                    "chargingRateUnit": "W",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 11000, **period}],
                }
            ],
        },
    }


def test_citrineos_stream_monitor_hook_sends_the_documented_request(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "set_variable_monitoring_stream", CIT_21_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == f"{CIT_21_URL}monitoring/setVariableMonitoring?identifier=CP1&tenantId=1"
    monitor = {
        "value": 60,
        "type": "Periodic",
        "severity": 8,
        "periodicEventStream": {"interval": 60},
    }
    power = {"component": {"name": "ChargingStation"}, "variable": {"name": "Power"}}
    assert _body(args) == {"setMonitoringData": [{**monitor, **power}]}


def test_citrineos_display_message_in_two_languages(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "set_display_message_languages", CIT_21_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == f"{CIT_21_URL}configuration/setDisplayMessage?identifier=CP1&tenantId=1"
    message = _body(args)["message"]
    assert message["priority"] == "NormalCycle"
    assert not {"state", "transactionId"} & set(message)
    assert message["message"]["language"] == "en-US" and message["message"]["content"]
    (other,) = message["messageExtra"]
    assert other["format"] == "UTF8" and other["content"] and other["language"] != "en-US"


def test_citrineos_default_tariff_hook_sends_a_new_energy_tariff_each_time(fake_curl):
    ids = []
    for _ in range(2):
        done, args = fake_curl(CSMS["citrineos"][1], "set_default_tariff", CIT_21_ENV)
        assert done.returncode == 0, done.stderr
        assert _url(args) == f"{CIT_21_URL}transactions/setDefaultTariff?identifier=CP1&tenantId=1"
        body = _body(args)
        ids.append(body["tariff"].pop("tariffId"))
        energy = {"prices": [{"priceKwh": 0.25}]}
        assert body == {"evseId": 2, "tariff": {"currency": "EUR", "energy": energy}}
    assert all(i.startswith("OTS-") for i in ids) and ids[0] != ids[1], ids


def _token(value: str) -> dict:
    return {"idToken": value, "type": "ISO14443"}


GROUP_TOKEN = {"idToken": "C0DE0001", "type": "Central"}
LIST_ENTRY = {"idToken": _token("A1B2C3D4"), "idTokenInfo": {"status": "Accepted"}}
RESERVATION = {"id": 77, "idToken": _token("A1B2C3D4")}


@pytest.mark.parametrize(
    ("hook", "path", "expected"),
    [
        ("get_local_list_version", "getLocalListVersion", {}),
        (
            "send_local_list_full",
            "sendLocalList",
            {"updateType": "Full", "localAuthorizationList": [LIST_ENTRY]},
        ),
        (
            "send_local_list_differential",
            "sendLocalList",
            {"updateType": "Differential", "localAuthorizationList": [LIST_ENTRY]},
        ),
        (
            "send_local_list_remove",
            "sendLocalList",
            {
                "updateType": "Differential",
                "localAuthorizationList": [{"idToken": _token("A1B2C3D4")}],
            },
        ),
        ("send_local_list_empty", "sendLocalList", {"updateType": "Full"}),
        (
            "send_local_list_group",
            "sendLocalList",
            {
                "updateType": "Full",
                "localAuthorizationList": [
                    {
                        "idToken": _token(token),
                        "idTokenInfo": {"status": "Accepted", "groupIdToken": GROUP_TOKEN},
                    }
                    for token in ("A1B2C3D4", "A1B2C3D5")
                ],
            },
        ),
        (
            "send_local_list_blocked",
            "sendLocalList",
            {
                "updateType": "Full",
                "localAuthorizationList": [
                    {"idToken": _token("B10CBEEF"), "idTokenInfo": {"status": "Blocked"}}
                ],
            },
        ),
        ("reserve_now", "reserveNow", {**RESERVATION, "evseId": 2}),
        ("reserve_now_short", "reserveNow", {**RESERVATION, "evseId": 2}),
        ("reserve_now_station", "reserveNow", RESERVATION),
        ("reserve_now_connector_type", "reserveNow", {**RESERVATION, "connectorType": "cType2"}),
        (
            "reserve_now_parent",
            "reserveNow",
            {**RESERVATION, "evseId": 2, "groupIdToken": GROUP_TOKEN},
        ),
        ("cancel_reservation", "cancelReservation", {"reservationId": 77}),
    ],
)
def test_citrineos_list_and_reservation_hooks_send_the_documented_request(
    fake_curl, hook, path, expected
):
    env = {**CIT_ENV, "OCPP_RESERVATION_ID": "77"}
    done, args = fake_curl(CSMS["citrineos"][1], hook, env)
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        f"http://127.0.0.1:18080/ocpp/2.0.1/evdriver/{path}?identifier=CP1&tenantId=1"
    )
    body = _body(args)
    # The two values that come from the clock: present and of the right form.
    if path == "sendLocalList":
        version = body.pop("versionNumber")
        assert type(version) is int and version > 0
    if path == "reserveNow":
        expiry = body.pop("expiryDateTime")
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.000Z", expiry), expiry
        assert _seconds_ahead(expiry) > 0
    assert body == expected


def _profile(purpose, kind, limit, **members):
    """The charging profile a hook sends, without its ids."""
    return {
        "stackLevel": 0,
        "chargingProfilePurpose": purpose,
        "chargingProfileKind": kind,
        **members,
        "chargingSchedule": [
            {
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [{"startPeriod": 0, "limit": limit}],
            }
        ],
    }


@pytest.mark.parametrize(
    ("hook", "evse", "expected"),
    [
        ("set_default_profile", 2, _profile("TxDefaultProfile", "Relative", 16)),
        ("set_default_profile_all", 0, _profile("TxDefaultProfile", "Relative", 16, stackLevel=1)),
        ("set_station_max_profile", 0, _profile("ChargingStationMaxProfile", "Absolute", 32)),
        (
            "set_recurring_profile",
            2,
            _profile("TxDefaultProfile", "Recurring", 10, recurrencyKind="Daily"),
        ),
        ("set_transaction_profile", 2, _profile("TxProfile", "Relative", 12, transactionId="tx-1")),
    ],
)
def test_citrineos_charging_profile_hooks_send_the_documented_request(
    fake_curl, hook, evse, expected
):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        "http://127.0.0.1:18080/ocpp/2.0.1/smartcharging/setChargingProfile"
        "?identifier=CP1&tenantId=1"
    )
    body = _body(args)
    profile = body["chargingProfile"]
    (schedule,) = profile["chargingSchedule"]
    for number in (profile.pop("id"), schedule.pop("id")):
        assert type(number) is int and 0 < number < 2**31
    if expected["chargingProfileKind"] == "Relative":
        assert "startSchedule" not in schedule
    else:
        assert abs(_seconds_ahead(schedule.pop("startSchedule"))) < 60
    assert body == {"evseId": evse, "chargingProfile": expected}


def test_citrineos_charging_profile_hooks_keep_one_id_for_each_evse_and_purpose(fake_curl):
    def ids(hook, env=CIT_ENV):
        done, args = fake_curl(CSMS["citrineos"][1], hook, env)
        assert done.returncode == 0, done.stderr
        profile = _body(args)["chargingProfile"]
        return profile["id"], profile["chargingSchedule"][0]["id"]

    default, again = ids("set_default_profile"), ids("set_default_profile")
    # A second send takes the place of the first; its schedule is new.
    assert default[0] == again[0] and default[1] != again[1]
    assert ids("set_recurring_profile")[0] == default[0]
    others = [
        ids("set_default_profile_all")[0],
        ids("set_station_max_profile")[0],
        ids("set_transaction_profile")[0],
        ids("set_default_profile", {**CIT_ENV, "OCPP_EVSE_ID": "1"})[0],
    ]
    assert len({default[0], *others}) == 5
    assert all(0 < number < 2**31 for number in (default[0], *others))
    given = {**CIT_ENV, "OCPP_CHARGING_PROFILE_ID": "55"}
    for hook in ("set_default_profile", "replace_default_profile"):
        assert ids(hook, given)[0] == 55


def test_citrineos_replace_hook_sends_the_default_profile_under_the_given_id(fake_curl):
    env = {**CIT_ENV, "OCPP_CHARGING_PROFILE_ID": "55"}
    done, args = fake_curl(CSMS["citrineos"][1], "replace_default_profile", env)
    assert done.returncode == 0, done.stderr
    assert _url(args).split("?")[0].endswith("/smartcharging/setChargingProfile")
    body = _body(args)
    profile = body["chargingProfile"]
    (schedule,) = profile["chargingSchedule"]
    assert profile.pop("id") == 55 and 0 < schedule.pop("id") < 2**31
    assert body == {"evseId": 2, "chargingProfile": _profile("TxDefaultProfile", "Relative", 16)}


def test_citrineos_replace_hook_sends_nothing_without_an_id(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "replace_default_profile", CIT_ENV)
    assert done.returncode != 0 and args is None


@pytest.mark.parametrize(
    ("hook", "expected"),
    [
        (
            "get_charging_profiles_station",
            {
                "evseId": 0,
                "chargingProfile": {"chargingProfilePurpose": "ChargingStationMaxProfile"},
            },
        ),
        (
            "get_charging_profiles_evse",
            {"evseId": 2, "chargingProfile": {"chargingProfilePurpose": "TxDefaultProfile"}},
        ),
        (
            "get_charging_profiles_evse_level",
            {
                "evseId": 2,
                "chargingProfile": {"chargingProfilePurpose": "TxDefaultProfile", "stackLevel": 0},
            },
        ),
        ("get_charging_profiles_by_id", {"chargingProfile": {"chargingProfileId": [1002]}}),
        ("get_charging_profiles_by_source", {"chargingProfile": {"chargingLimitSource": ["EMS"]}}),
    ],
)
def test_citrineos_get_charging_profiles_hooks_send_the_documented_request(
    fake_curl, hook, expected
):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        "http://127.0.0.1:18080/ocpp/2.0.1/smartcharging/getChargingProfiles"
        "?identifier=CP1&tenantId=1"
    )
    body = _body(args)
    assert type(body["requestId"]) is int and 0 < body.pop("requestId") < 2**31
    assert body == expected


_CS_POWER = {"component": {"name": "ChargingStation"}, "variable": {"name": "Power"}}
_EVSE_2 = {"name": "EVSE", "evse": {"id": 2}}
_EVERY_CRITERION = ["ThresholdMonitoring", "DeltaMonitoring", "PeriodicMonitoring"]


@pytest.mark.parametrize(
    ("hook", "path", "expected"),
    [
        ("get_monitoring_report_all", "getMonitoringReport", {}),
        (
            "get_monitoring_report_criteria",
            "getMonitoringReport",
            {"monitoringCriteria": _EVERY_CRITERION},
        ),
        (
            "get_monitoring_report_variable",
            "getMonitoringReport",
            {"componentVariable": [_CS_POWER]},
        ),
        (
            "get_monitoring_report_both",
            "getMonitoringReport",
            {
                "monitoringCriteria": _EVERY_CRITERION,
                "componentVariable": [_CS_POWER, {**_CS_POWER, "component": _EVSE_2}],
            },
        ),
        (
            "get_report_custom",
            "getReport",
            {
                "componentCriteria": ["Active", "Available", "Enabled", "Problem"],
                "componentVariable": [
                    {
                        "component": {"name": "ChargingStation"},
                        "variable": {"name": "AvailabilityState"},
                    },
                    {"component": _EVSE_2, "variable": {"name": "AvailabilityState"}},
                ],
            },
        ),
    ],
)
def test_citrineos_monitoring_report_hooks_send_the_documented_request(
    fake_curl, hook, path, expected
):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        f"http://127.0.0.1:18080/ocpp/2.0.1/reporting/{path}?identifier=CP1&tenantId=1"
    )
    body = _body(args)
    assert type(body["requestId"]) is int and 0 < body.pop("requestId") < 2**31
    assert body == expected


def _upper_threshold(component):
    return {
        "value": 11000,
        "type": "UpperThreshold",
        "severity": 4,
        "component": component,
        "variable": {"name": "Power"},
    }


@pytest.mark.parametrize(
    ("hook", "path", "expected"),
    [
        ("set_monitoring_base", "setMonitoringBase", {"monitoringBase": "All"}),
        (
            "set_variable_monitoring",
            "setVariableMonitoring",
            {"setMonitoringData": [_upper_threshold({"name": "ChargingStation"})]},
        ),
        (
            "set_variable_monitoring_many",
            "setVariableMonitoring",
            {
                "setMonitoringData": [
                    _upper_threshold({"name": "ChargingStation"}),
                    _upper_threshold(_EVSE_2),
                ]
            },
        ),
        ("set_monitoring_level", "setMonitoringLevel", {"severity": 4}),
        (
            "set_variable_monitoring_periodic",
            "setVariableMonitoring",
            {
                "setMonitoringData": [
                    {
                        "value": 900,
                        "type": "Periodic",
                        "severity": 8,
                        "component": {"name": "ChargingStation"},
                        "variable": {"name": "Power"},
                    }
                ]
            },
        ),
        ("clear_variable_monitoring", "clearVariableMonitoring", {"id": [7]}),
    ],
)
def test_citrineos_monitoring_hooks_send_the_documented_request(fake_curl, hook, path, expected):
    done, args = fake_curl(CSMS["citrineos"][1], hook, {**CIT_ENV, "OCPP_MONITOR_ID": "7"})
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        f"http://127.0.0.1:18080/ocpp/2.0.1/monitoring/{path}?identifier=CP1&tenantId=1"
    )
    assert _body(args) == expected


_TEST_MESSAGE = {"format": "UTF8", "language": "en-US"}


@pytest.mark.parametrize(
    ("hook", "extra", "times"),
    [
        ("set_display_message", {}, ()),
        ("set_display_message_state", {"state": "Idle"}, ()),
        ("set_display_message_transaction", {"transactionId": "tx-1"}, ()),
        ("set_display_message_scheduled", {}, ("startDateTime", "endDateTime")),
        (
            "set_display_message_scheduled_transaction",
            {"transactionId": "tx-1"},
            ("startDateTime", "endDateTime"),
        ),
    ],
)
def test_citrineos_display_message_hooks_send_the_documented_request(
    fake_curl, hook, extra, times
):
    def sent(env):
        done, args = fake_curl(CSMS["citrineos"][1], hook, env)
        assert done.returncode == 0, done.stderr
        assert _url(args) == (
            "http://127.0.0.1:18080/ocpp/2.0.1/configuration/setDisplayMessage"
            "?identifier=CP1&tenantId=1"
        )
        return _body(args)

    body = sent(CIT_ENV)
    message = body.pop("message")
    assert body == {}
    number = message.pop("id")
    assert type(number) is int and 0 < number < 2**31
    text = message.pop("message")
    assert text.pop("content")
    assert text == _TEST_MESSAGE
    stamps = [datetime.fromisoformat(message.pop(name).replace("Z", "+00:00")) for name in times]
    assert all(stamp > datetime.now(timezone.utc) for stamp in stamps)
    assert stamps == sorted(stamps)
    assert message == {"priority": "NormalCycle", **extra}
    # A given id is kept, so a second run replaces the message.
    given = sent({**CIT_ENV, "OCPP_DISPLAY_MESSAGE_ID": "55"})
    assert given["message"]["id"] == 55


@pytest.mark.parametrize(
    "hook", ["set_display_message_transaction", "set_display_message_scheduled_transaction"]
)
def test_citrineos_transaction_message_hooks_need_a_transaction(fake_curl, hook):
    done, args = fake_curl(CSMS["citrineos"][1], hook, {**CIT_ENV, "OCPP_TRANSACTION_ID": ""})
    assert done.returncode != 0 and args is None


@pytest.mark.parametrize(
    ("hook", "expected"),
    [
        ("get_display_messages_all", {}),
        ("get_display_messages_by_id", {"id": [55]}),
        ("get_display_messages_by_priority", {"priority": "NormalCycle"}),
        ("get_display_messages_by_state", {"state": "Idle"}),
    ],
)
def test_citrineos_get_display_messages_hooks_send_the_documented_request(
    fake_curl, hook, expected
):
    env = {**CIT_ENV, "OCPP_DISPLAY_MESSAGE_ID": "55"}
    done, args = fake_curl(CSMS["citrineos"][1], hook, env)
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        "http://127.0.0.1:18080/ocpp/2.0.1/configuration/getDisplayMessages"
        "?identifier=CP1&tenantId=1"
    )
    body = _body(args)
    assert type(body["requestId"]) is int and 0 < body.pop("requestId") < 2**31
    assert body == expected


def test_citrineos_clear_display_message_hook_sends_the_documented_request(fake_curl):
    env = {**CIT_ENV, "OCPP_DISPLAY_MESSAGE_ID": "55"}
    done, args = fake_curl(CSMS["citrineos"][1], "clear_display_message", env)
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        "http://127.0.0.1:18080/ocpp/2.0.1/configuration/clearDisplayMessage"
        "?identifier=CP1&tenantId=1"
    )
    assert _body(args) == {"id": 55}


@pytest.mark.parametrize("hook", ["get_display_messages_by_id", "clear_display_message"])
def test_citrineos_display_message_hooks_send_nothing_without_an_id(fake_curl, hook):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode != 0 and args is None


def test_citrineos_cost_updated_hook_sends_the_documented_request(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "cost_updated", CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        "http://127.0.0.1:18080/ocpp/2.0.1/transactions/costUpdated?identifier=CP1&tenantId=1"
    )
    body = _body(args)
    assert type(body["totalCost"]) is float and body.pop("totalCost") > 0
    assert body == {"transactionId": "tx-1"}


def test_citrineos_cost_updated_hook_needs_a_transaction(fake_curl):
    env = {**CIT_ENV, "OCPP_TRANSACTION_ID": ""}
    done, args = fake_curl(CSMS["citrineos"][1], "cost_updated", env)
    assert done.returncode != 0 and args is None


@pytest.mark.parametrize(
    ("hook", "path"),
    [("publish_firmware", "publishFirmware"), ("unpublish_firmware", "unpublishFirmware")],
)
def test_citrineos_publishing_hooks_send_the_documented_request(fake_curl, hook, path):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        f"http://127.0.0.1:18080/ocpp/2.0.1/configuration/{path}?identifier=CP1&tenantId=1"
    )
    body = _body(args)
    # The MD5 of the stand-in image, the same in both hooks.
    assert body.pop("checksum") == hashlib.md5(b"stand-in firmware image\n").hexdigest()
    if hook == "publish_firmware":
        assert type(body["requestId"]) is int and 0 < body.pop("requestId") < 2**31
        assert body.pop("location").startswith("https://download.example.invalid/")
    assert body == {}


def test_citrineos_publish_hook_sends_nothing_without_a_request_id(fake_curl, tmp_path):
    broken_bin = tmp_path / "no-date"
    broken_bin.mkdir()
    (broken_bin / "date").write_text("#!/bin/sh\nexit 1\n")
    (broken_bin / "date").chmod(0o755)
    path = f"{broken_bin}:{tmp_path / 'bin'}:{os.environ['PATH']}"
    done, args = fake_curl(CSMS["citrineos"][1], "publish_firmware", {**CIT_ENV, "PATH": path})
    assert done.returncode != 0 and args is None


def test_citrineos_clear_monitor_hook_sends_nothing_without_an_id(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "clear_variable_monitoring", CIT_ENV)
    assert done.returncode != 0 and args is None


@pytest.mark.parametrize(
    "hook",
    [
        "get_monitoring_report_all",
        "get_monitoring_report_criteria",
        "get_monitoring_report_variable",
        "get_monitoring_report_both",
        "get_report_custom",
    ],
)
def test_citrineos_report_hooks_send_nothing_without_a_request_id(fake_curl, tmp_path, hook):
    broken_bin = tmp_path / "no-date"
    broken_bin.mkdir()
    (broken_bin / "date").write_text("#!/bin/sh\nexit 1\n")
    (broken_bin / "date").chmod(0o755)
    path = f"{broken_bin}:{tmp_path / 'bin'}:{os.environ['PATH']}"
    done, args = fake_curl(CSMS["citrineos"][1], hook, {**CIT_ENV, "PATH": path})
    assert done.returncode != 0 and args is None


def test_citrineos_composite_schedule_hook_for_the_station_names_evse_0(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "get_composite_schedule_station", CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args).split("?")[0].endswith("/smartcharging/getCompositeSchedule")
    assert _body(args) == {"duration": 3600, "evseId": 0}


def test_citrineos_start_with_profile_hook_sends_the_documented_request(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "request_start_with_profile", CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args).split("?")[0].endswith("/evdriver/requestStartTransaction")
    body = _body(args)
    assert type(body.pop("remoteStartId")) is int
    profile = body["chargingProfile"]
    (schedule,) = profile["chargingSchedule"]
    for number in (profile.pop("id"), schedule.pop("id")):
        assert type(number) is int and 0 < number < 2**31
    assert body == {
        "evseId": 2,
        "idToken": {"idToken": CIT_ENV["OCPP_ID_TOKEN"], "type": "ISO14443"},
        "chargingProfile": _profile("TxProfile", "Relative", 12),
    }


@pytest.mark.parametrize(
    ("hook", "expected"),
    [
        ("clear_charging_profile", {"chargingProfileId": 55}),
        (
            "clear_charging_profile_criteria",
            {
                "chargingProfileCriteria": {
                    "chargingProfilePurpose": "TxDefaultProfile",
                    "stackLevel": 0,
                }
            },
        ),
    ],
)
def test_citrineos_clear_profile_hooks_send_the_documented_request(fake_curl, hook, expected):
    env = {**CIT_ENV, "OCPP_CHARGING_PROFILE_ID": "55"}
    done, args = fake_curl(CSMS["citrineos"][1], hook, env)
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        "http://127.0.0.1:18080/ocpp/2.0.1/smartcharging/clearChargingProfile"
        "?identifier=CP1&tenantId=1"
    )
    assert _body(args) == expected


def test_citrineos_clear_profile_hook_sends_nothing_without_an_id(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "clear_charging_profile", CIT_ENV)
    assert done.returncode != 0 and args is None


def test_citrineos_transaction_profile_hook_sends_nothing_without_a_transaction(fake_curl):
    env = {**CIT_ENV, "OCPP_TRANSACTION_ID": ""}
    done, args = fake_curl(CSMS["citrineos"][1], "set_transaction_profile", env)
    assert done.returncode != 0 and args is None


@pytest.mark.parametrize(
    ("hook", "path", "key", "value"),
    [
        ("get_report_configuration", "getBaseReport", "reportBase", "ConfigurationInventory"),
        ("get_report_full", "getBaseReport", "reportBase", "FullInventory"),
        ("get_security_log", "getLog", "logType", "SecurityLog"),
    ],
)
def test_citrineos_report_and_log_hooks_ask_for_the_documented_kind(
    fake_curl, hook, path, key, value
):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _url(args).startswith(f"http://127.0.0.1:18080/ocpp/2.0.1/reporting/{path}?")
    assert _body(args)[key] == value and _body(args)["requestId"] > 0


@pytest.mark.parametrize(
    ("hook", "status"),
    [
        ("change_availability_inoperative", "Inoperative"),
        ("change_availability_operative", "Operative"),
    ],
)
def test_citrineos_availability_hooks_name_the_evse_and_no_connector(fake_curl, hook, status):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert _body(args) == {"operationalStatus": status, "evse": {"id": 2}}


def test_citrineos_hooks_use_the_rest_path_of_the_ocpp_version_in_CITRINEOS_OCPP(fake_curl):
    done, args = fake_curl(
        CSMS["citrineos"][1], "reset_on_idle", {**CIT_ENV, "CITRINEOS_OCPP": "2.1"}
    )
    assert done.returncode == 0, done.stderr
    assert _url(args) == (
        "http://127.0.0.1:18080/ocpp/2.1/configuration/reset?identifier=CP1&tenantId=1"
    )
    done, args = fake_curl(CSMS["citrineos"][1], "reset_on_idle", {**CIT_ENV, "CITRINEOS_OCPP": ""})
    assert "/ocpp/2.0.1/" in _url(args), "an empty value means the default"


def test_citrineos_hooks_refuse_a_version_the_rest_api_does_not_serve(fake_curl):
    done, args = fake_curl(
        CSMS["citrineos"][1], "reset_on_idle", {**CIT_ENV, "CITRINEOS_OCPP": "1.6"}
    )
    assert done.returncode == 2 and args is None
    assert "CITRINEOS_OCPP" in done.stderr


def test_citrineos_request_start_carries_the_token_and_the_evse(fake_curl):
    done, args = fake_curl(CSMS["citrineos"][1], "request_start", CIT_ENV)
    assert done.returncode == 0, done.stderr
    body = _body(args)
    assert body["idToken"] == {"idToken": "A1B2C3D4", "type": "ISO14443"}
    assert body["evseId"] == 2
    assert isinstance(body["remoteStartId"], int)


@pytest.mark.parametrize(
    ("hook", "key"),
    [("get_variables", "getVariableData"), ("set_variables", "setVariableData")],
)
def test_citrineos_variable_hooks_name_a_component_and_a_variable(fake_curl, hook, key):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    (item,) = _body(args)[key]
    assert item["component"]["name"] and item["variable"]["name"]


def test_citrineos_hook_fails_when_the_call_was_not_sent(fake_curl):
    body = '[{"success":false,"payload":"No connection found"}]'
    done, _ = fake_curl(CSMS["citrineos"][1], "reset_on_idle", CIT_ENV, body=body)
    assert done.returncode == 1
    assert "No connection found" in done.stderr


def test_citrineos_hook_fails_on_an_http_error_and_on_an_empty_answer(fake_curl):
    done, _ = fake_curl(CSMS["citrineos"][1], "reset_on_idle", CIT_ENV, body="{}", status="500")
    assert done.returncode == 1
    done, _ = fake_curl(CSMS["citrineos"][1], "reset_on_idle", CIT_ENV, body="[]")
    assert done.returncode == 1


@pytest.mark.parametrize(
    "hook",
    [
        "send_local_list_full", "send_local_list_differential", "send_local_list_remove",
        "send_local_list_group", "reserve_now", "reserve_now_short", "reserve_now_station",
        "reserve_now_connector_type", "reserve_now_parent",
    ],
)  # fmt: skip
def test_citrineos_list_and_reservation_hooks_send_nothing_without_a_token(fake_curl, hook):
    done, args = fake_curl(CSMS["citrineos"][1], hook, {**CIT_ENV, "OCPP_ID_TOKEN": ""})
    assert done.returncode != 0 and args is None, args
    assert "no id token" in done.stderr


@pytest.mark.parametrize("hook", ["reserve_now", "reserve_now_short", "reserve_now_parent"])
def test_citrineos_reservation_hooks_send_nothing_without_an_expiry_date(fake_curl, tmp_path, hook):
    bin_dir = tmp_path / "no-clock"
    bin_dir.mkdir()
    # Fails for the date only: the recorder that stands in for curl uses python3 too.
    python = bin_dir / "python3"
    python.write_text(
        '#!/bin/sh\ncase "$*" in *timedelta*) exit 1 ;; esac\n'
        f'exec {shlex.quote(sys.executable)} "$@"\n'
    )
    python.chmod(0o755)
    path = f"{bin_dir}:{tmp_path / 'bin'}:{os.environ['PATH']}"
    done, args = fake_curl(CSMS["citrineos"][1], hook, {**CIT_ENV, "PATH": path})
    assert done.returncode != 0 and args is None, args


@pytest.mark.parametrize("broken", ["timedelta", "secrets"])
@pytest.mark.parametrize(
    "hook",
    [
        "set_station_max_profile", "set_default_profile", "replace_default_profile",
        "set_default_profile_all", "set_recurring_profile", "set_transaction_profile",
        "request_start_with_profile",
    ],
)  # fmt: skip
def test_citrineos_profile_hooks_send_nothing_without_a_start_or_a_schedule_id(
    fake_curl, tmp_path, hook, broken
):
    bin_dir = tmp_path / "no-python"
    bin_dir.mkdir()
    # Fails for one computation only: the recorder that stands in for curl uses python3 too.
    python = bin_dir / "python3"
    python.write_text(
        f'#!/bin/sh\ncase "$*" in *{broken}*) exit 1 ;; esac\n'
        f'exec {shlex.quote(sys.executable)} "$@"\n'
    )
    python.chmod(0o755)
    path = f"{bin_dir}:{tmp_path / 'bin'}:{os.environ['PATH']}"
    env = {**CIT_ENV, "PATH": path, "OCPP_CHARGING_PROFILE_ID": "55"}
    done, args = fake_curl(CSMS["citrineos"][1], hook, env)
    # A Relative schedule has no start date, so only the schedule id can stop those hooks.
    relative = hook not in ("set_station_max_profile", "set_recurring_profile")
    if broken == "timedelta" and relative:
        assert done.returncode == 0 and args is not None, done.stderr
    else:
        assert done.returncode != 0 and args is None, args


#: In two pieces, so that the guard against committed certificates does not match this file.
CERTIFICATE_HEADER = "-----BEGIN " + "CERTIFICATE-----"
FIRMWARE_HOOKS = (
    "update_firmware",
    "update_firmware_install_later",
    "update_firmware_download_later",
)


def _seconds_ahead(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() - time.time()


@pytest.mark.parametrize(
    ("hook", "seconds"),
    [
        ("reserve_now", 3600),
        ("reserve_now_short", 50),
        ("reserve_now_station", 3600),
        ("reserve_now_connector_type", 3600),
        ("reserve_now_parent", 3600),
    ],
)
def test_citrineos_reservation_hooks_ask_for_the_documented_lifetime(fake_curl, hook, seconds):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    # The hook ran a moment ago, and its date has whole seconds.
    assert seconds - 20 < _seconds_ahead(_body(args)["expiryDateTime"]) <= seconds


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is not installed")
@pytest.mark.parametrize("hook", FIRMWARE_HOOKS)
def test_citrineos_firmware_hooks_send_a_signed_update(fake_curl, tmp_path, hook):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    done, args = fake_curl(CSMS["citrineos"][1], hook, {**CIT_ENV, "TMPDIR": str(scratch)})
    assert done.returncode == 0, done.stderr
    assert _url(args).startswith(
        "http://127.0.0.1:18080/ocpp/2.0.1/configuration/updateFirmware?"
    )
    body = _body(args)
    assert body["requestId"] > 0
    firmware = body["firmware"]
    assert firmware["location"].startswith("https://download.example.invalid/")
    assert firmware["signingCertificate"].startswith(CERTIFICATE_HEADER)
    assert "PRIVATE" not in json.dumps(body)
    assert 0 < len(firmware["signature"]) <= 800
    retrieve = _seconds_ahead(firmware["retrieveDateTime"])
    if hook == "update_firmware_download_later":
        assert retrieve > 60
    else:
        assert retrieve <= 3
    if hook == "update_firmware_install_later":
        assert _seconds_ahead(firmware["installDateTime"]) > 60
    else:
        assert "installDateTime" not in firmware
    assert list(scratch.iterdir()) == []


def test_citrineos_firmware_hook_says_that_openssl_is_missing(tmp_path):
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("mktemp", "rm", "date", "tail"):
        (tools / name).symlink_to(shutil.which(name))
    done = subprocess.run(
        [shutil.which("sh"), str(CSMS["citrineos"][1]), "update_firmware"],
        env={**CIT_ENV, "OCPP_CP_ID": "CP1", "PATH": str(tools)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode != 0
    assert "openssl is not installed" in done.stderr


def test_citrineos_stop_hook_needs_a_transaction_and_an_unknown_hook_is_refused(fake_curl):
    done, args = fake_curl(
        CSMS["citrineos"][1], "request_stop", {**CIT_ENV, "OCPP_TRANSACTION_ID": ""}
    )
    assert done.returncode != 0 and args is None
    done, args = fake_curl(CSMS["citrineos"][1], "no_such_hook", CIT_ENV)
    assert done.returncode == 2 and args is None


@pytest.mark.parametrize(
    ("hook", "op", "expected"),
    [
        ("remote_start", "RemoteStartTransaction",
         {"chargeBoxIdList": ["CP1"], "idTag": "A1B2C3D4", "connectorId": 3}),
        ("remote_stop", "RemoteStopTransaction", {"chargeBoxIdList": ["CP1"], "transactionId": 42}),
        ("reset_soft", "Reset", {"chargeBoxIdList": ["CP1"], "resetType": "Soft"}),
        ("reset_hard", "Reset", {"chargeBoxIdList": ["CP1"], "resetType": "Hard"}),
        ("get_configuration", "GetConfiguration", {"chargeBoxIdList": ["CP1"]}),
        ("trigger_status_notification", "TriggerMessage",
         {"chargeBoxIdList": ["CP1"], "triggerMessage": "StatusNotification", "connectorId": 3}),
        ("get_configuration_all", "GetConfiguration", {"chargeBoxIdList": ["CP1"]}),
        ("get_configuration_key", "GetConfiguration",
         {"chargeBoxIdList": ["CP1"], "confKeyList": ["HeartbeatInterval"]}),
        ("unlock_unknown_connector", "UnlockConnector",
         {"chargeBoxIdList": ["CP1"], "connectorId": 99}),
        ("send_local_list_full", "SendLocalList",
         {"chargeBoxIdList": ["CP1"], "listVersion": 1, "updateType": "Full",
          "addUpdateList": ["A1B2C3D4"]}),
        ("send_local_list_differential", "SendLocalList",
         {"chargeBoxIdList": ["CP1"], "listVersion": 2, "updateType": "Differential",
          "addUpdateList": ["A1B2C3D4"]}),
        ("trigger_meter_values", "TriggerMessage",
         {"chargeBoxIdList": ["CP1"], "triggerMessage": "MeterValues", "connectorId": 3}),
        ("trigger_diagnostics_status", "TriggerMessage",
         {"chargeBoxIdList": ["CP1"], "triggerMessage": "DiagnosticsStatusNotification"}),
        ("trigger_firmware_status", "TriggerMessage",
         {"chargeBoxIdList": ["CP1"], "triggerMessage": "FirmwareStatusNotification"}),
        ("cancel_reservation", "CancelReservation",
         {"chargeBoxIdList": ["CP1"], "reservationId": 7}),
        ("set_default_profile", "SetChargingProfile",
         {"chargeBoxIdList": ["CP1"], "chargingProfilePk": 11, "connectorId": 3}),
        ("set_transaction_profile", "SetChargingProfile",
         {"chargeBoxIdList": ["CP1"], "chargingProfilePk": 12, "connectorId": 3,
          "transactionId": 42}),
        ("remote_start_with_profile", "RemoteStartTransaction",
         {"chargeBoxIdList": ["CP1"], "idTag": "A1B2C3D4", "connectorId": 3,
          "chargingProfilePk": 12}),
        ("clear_charging_profile", "ClearChargingProfile",
         {"chargeBoxIdList": ["CP1"], "filterType": "ChargingProfileId", "chargingProfilePk": 11}),
    ],
)  # fmt: skip
def test_steve_hooks_send_the_documented_request(fake_curl, hook, op, expected):
    done, args = fake_curl(CSMS["steve"][1], hook, STEVE_ENV, body=STEVE_OK)
    assert done.returncode == 0, done.stderr
    assert _url(args) == f"http://127.0.0.1:18180/steve/api/v1/operations/{op}"
    assert _body(args) == expected
    assert args[args.index("-u") + 1] == "admin:pw"


@pytest.mark.parametrize(
    ("hook", "connector", "seconds"),
    [
        ("reserve_now", 3, 3600),
        ("reserve_now_short", 3, 50),
        ("reserve_now_station", 0, 3600),
        ("reserve_now_parent", 3, 3600),
    ],
)
def test_steve_reservation_hooks_name_a_connector_and_an_expiry(
    fake_curl, hook, connector, seconds
):
    done, args = fake_curl(CSMS["steve"][1], hook, STEVE_ENV, body=STEVE_OK)
    assert done.returncode == 0, done.stderr
    body = _body(args)
    assert body["connectorId"] == connector and body["idTag"] == "A1B2C3D4"
    expiry = datetime.fromisoformat(body["expiry"].replace(".000Z", "+00:00"))
    assert seconds - 10 < (expiry - datetime.now(timezone.utc)).total_seconds() <= seconds


def test_steve_profile_hook_says_so_when_the_profile_is_not_stored(fake_curl):
    env = {**STEVE_ENV, "STEVE_DEFAULT_PROFILE_PK": ""}
    done, _ = fake_curl(CSMS["steve"][1], "set_default_profile", env, body="<html></html>")
    assert done.returncode != 0
    assert "seed.sh" in done.stderr


def test_steve_profile_hook_sends_the_profile_it_finds_in_the_list(fake_curl):
    env = {**STEVE_ENV, "STEVE_DEFAULT_PROFILE_PK": ""}
    # One answer serves every call: the profile link, then the operation's result. The status is
    # also what -w prints as the redirect address of the sign-in, so it has to read as both.
    body = '{"successResponses":[1],"page":"/steve/manager/chargingProfiles/details/5"}'
    done, args = fake_curl(CSMS["steve"][1], "set_default_profile", env, body=body)
    assert done.returncode == 0, done.stderr
    assert _url(args) == "http://127.0.0.1:18180/steve/api/v1/operations/SetChargingProfile"
    assert _body(args) == {"chargeBoxIdList": ["CP1"], "chargingProfilePk": 5, "connectorId": 3}


def test_steve_profile_hook_says_so_when_the_sign_in_is_refused(fake_curl):
    env = {**STEVE_ENV, "STEVE_PASSWORD": "not-the-one", "STEVE_DEFAULT_PROFILE_PK": ""}
    # The fake curl prints ``status`` for -w, which for the sign-in is the redirect address.
    refused = "http://127.0.0.1:18180/steve/manager/signin?error"
    done, _ = fake_curl(CSMS["steve"][1], "set_default_profile", env, body="", status=refused)
    assert done.returncode != 0
    assert "sign-in" in done.stderr and "STEVE_PASSWORD" in done.stderr
    assert "seed.sh" not in done.stderr
    assert "not-the-one" not in done.stderr


def test_steve_change_configuration_sets_a_predefined_key(fake_curl):
    done, args = fake_curl(CSMS["steve"][1], "change_configuration", STEVE_ENV, body=STEVE_OK)
    assert done.returncode == 0, done.stderr
    body = _body(args)
    assert body["keyType"] == "PREDEFINED" and body["confKey"] and body["value"]


@pytest.mark.parametrize(
    "answer",
    [
        '{"exceptions":[{"chargeBoxId":"CP1","exceptionMessage":"timeout"}]}',
        '{"errorResponses":[{"chargeBoxId":"CP1"}],"successResponses":[]}',
        "{}",
    ],
)
def test_steve_hook_fails_when_the_station_did_not_answer_well(fake_curl, answer):
    done, _ = fake_curl(CSMS["steve"][1], "reset_soft", STEVE_ENV, body=answer)
    assert done.returncode == 1


def test_steve_hook_needs_the_password_a_transaction_and_a_known_name(fake_curl):
    done, args = fake_curl(CSMS["steve"][1], "reset_soft", {**STEVE_ENV, "STEVE_PASSWORD": ""})
    assert done.returncode != 0 and args is None
    done, args = fake_curl(
        CSMS["steve"][1], "remote_stop", {**STEVE_ENV, "OCPP_TRANSACTION_ID": ""}
    )
    assert done.returncode != 0 and args is None
    done, args = fake_curl(CSMS["steve"][1], "no_such_hook", STEVE_ENV)
    assert done.returncode == 2 and args is None
    done, _ = fake_curl(CSMS["steve"][1], "reset_soft", STEVE_ENV, body="{}", status="400")
    assert done.returncode == 1


# -- compose files, scripts and the public tree --------------------------------------------


@pytest.mark.parametrize("name", ["steve", "citrineos"])
def test_compose_images_are_pinned_by_digest_and_ports_stay_on_loopback(name):
    compose = yaml.safe_load((NIGHTLY / name / "docker-compose.yml").read_text(encoding="utf-8"))
    for service, spec in compose["services"].items():
        if "image" in spec and "build" not in spec:
            assert re.search(r"@sha256:[0-9a-f]{64}$", spec["image"]), service
        for port in spec.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), (service, port)
        assert "latest" not in spec.get("image", "")


def test_the_steve_dockerfile_pins_its_base_image_and_its_source_commit():
    text = (NIGHTLY / "steve" / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^FROM \S+@sha256:[0-9a-f]{64}$", text, re.M)
    assert re.search(r"^ADD \S+\.git#[0-9a-f]{40} ", text, re.M)


def test_the_scripts_are_executable():
    scripts = [*NIGHTLY.rglob("*.sh")]
    assert len(scripts) == 6
    for script in scripts:
        assert script.stat().st_mode & stat.S_IXUSR, script


def test_nothing_in_the_rig_sets_a_simulator_key():
    for path in [*NIGHTLY.rglob("*"), E2E]:
        if path.is_file():
            assert not re.search(
                r"SIMITNOW_API_KEY\s*=\s*[^\s.]", path.read_text(encoding="utf-8")
            ), path


def test_the_rig_documents_keep_the_endorsement_rule():
    for path in (NIGHTLY / "README.md", NIGHTLY / "known_deviations.yaml", E2E):
        assert not BANNED.search(path.read_text(encoding="utf-8")), path


def test_known_deviations_entries_have_the_documented_shape():
    entries = yaml.safe_load((NIGHTLY / "known_deviations.yaml").read_text(encoding="utf-8"))
    assert [(e["scenario"], e["csms"]) for e in entries] == [
        ("v201.rpc.malformed_frame", "CitrineOS 2.1.0"),
        ("v201.smart_charging.csms_renegotiates_needs", "CitrineOS 2.1.0"),
        ("v21.rpc.malformed_frame", "CitrineOS 2.1.0"),
        ("v21.smart_charging.csms_renegotiates_needs", "CitrineOS 2.1.0"),
        ("v21.monitoring.event_stream_opened", "CitrineOS 2.1.0"),
    ]
    known = {s.id for ocpp in ("1.6", "2.0.1", "2.1") for s in collect_scenarios(ocpp)}
    for entry in entries:
        required = {"scenario", "csms", "reason"}
        assert required <= set(entry) <= required | {"issue"}
        assert entry["scenario"] in known
        assert all(isinstance(entry[key], str) and entry[key].strip() for key in entry)
        if "issue" in entry:
            assert entry["issue"].startswith("https://")


# -- the results page ----------------------------------------------------------------------


def test_the_results_page_records_every_scenario_and_matches_the_deviations_file():
    text = E2E.read_text(encoding="utf-8")
    assert "not run" not in text
    for ocpp in ("1.6", "2.0.1", "2.1"):
        for scenario in collect_scenarios(ocpp):
            assert f"`{scenario.id}`" in text, scenario.id
    results = [ln for ln in text.splitlines() if ln.startswith("| `v")]
    assert len(results) == 571
    outcomes = {}
    for line in results:
        cells = [c.strip() for c in line.strip("|").split("|")]
        outcomes[cells[0].strip("`")] = cells[2]
    assert set(outcomes) == {
        s.id for ocpp in ("1.6", "2.0.1", "2.1") for s in collect_scenarios(ocpp)
    }
    assert set(outcomes.values()) <= {"pass", "deviation", "not drivable"}
    entries = yaml.safe_load((NIGHTLY / "known_deviations.yaml").read_text(encoding="utf-8"))
    deviations = {e["scenario"] for e in entries}
    assert {sid for sid, result in outcomes.items() if result == "deviation"} == deviations


ROOT_HOOKS = ("install_central_root", "signed_update_firmware")


def _steve_with_only(tmp_path, hook: str, openssl: str | None):
    """Run a SteVe hook with a PATH that holds the few tools it needs and this ``openssl``."""
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("mktemp", "rm", "date", "tail"):
        (tools / name).symlink_to(shutil.which(name))
    if openssl is not None:
        fake = tools / "openssl"
        fake.write_text(f"#!/bin/sh\n{openssl}\n")
        fake.chmod(0o755)
    return subprocess.run(
        [shutil.which("sh"), str(CSMS["steve"][1]), hook],
        env={**STEVE_ENV, "PATH": str(tools)},
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize("hook", ROOT_HOOKS)
def test_steve_certificate_hook_says_that_openssl_is_missing(tmp_path, hook):
    done = _steve_with_only(tmp_path, hook, None)
    assert done.returncode != 0
    assert "openssl is not installed" in done.stderr


@pytest.mark.parametrize("hook", ROOT_HOOKS)
def test_steve_certificate_hook_shows_why_openssl_failed(tmp_path, hook):
    done = _steve_with_only(tmp_path, hook, "echo 'no usable random source' >&2; exit 1")
    assert done.returncode != 0
    assert "openssl could not" in done.stderr
    assert "no usable random source" in done.stderr


#: A hook run for each temporary folder or file the script makes, with the tool that sends the
#: signal while it exists.
TEMPORARY_FILE_HOOKS = [
    ("install_central_root", "openssl", {}),
    ("set_default_profile", "curl", {"STEVE_DEFAULT_PROFILE_PK": ""}),
    ("delete_certificate", "curl", {}),
    ("reset_soft", "curl", {}),
]


@pytest.mark.parametrize("name", ["HUP", "INT", "TERM"])
@pytest.mark.parametrize(("hook", "tool", "env"), TEMPORARY_FILE_HOOKS)
def test_steve_hook_removes_its_temporary_files_on_a_signal(tmp_path, hook, tool, env, name):
    tools, scratch = tmp_path / "bin", tmp_path / "scratch"
    tools.mkdir()
    scratch.mkdir()
    for needed in ("mktemp", "rm", "date", "tail", "sed", "head"):
        (tools / needed).symlink_to(shutil.which(needed))
    fake = tools / tool
    # The tool's parent is the shell that holds the temporary files.
    fake.write_text(f"#!/bin/sh\nkill -{name} $PPID\n")
    fake.chmod(0o755)
    signum = getattr(signal, f"SIG{name}")
    done = subprocess.run(
        [shutil.which("sh"), str(CSMS["steve"][1]), hook],
        env={**STEVE_ENV, **env, "PATH": str(tools), "TMPDIR": str(scratch)},
        capture_output=True,
        text=True,
        timeout=30,
        # A test run started in the background may ignore the signal, which no shell can undo.
        preexec_fn=lambda: signal.signal(signum, signal.SIG_DFL),
    )
    assert done.returncode != 0
    assert list(scratch.iterdir()) == []


def test_steve_delete_hook_sends_the_charge_point_id_url_encoded(tmp_path):
    tools = tmp_path / "bin"
    tools.mkdir()
    log = tmp_path / "curl.log"
    fake = tools / "curl"
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >>"{log}"\nprintf 200\n')
    fake.chmod(0o755)
    subprocess.run(
        ["sh", str(CSMS["steve"][1]), "delete_certificate"],
        env={
            **os.environ,
            **STEVE_ENV,
            "OCPP_CP_ID": "A&b",
            "PATH": f"{tools}:{os.environ['PATH']}",
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    (listing,) = [c for c in log.read_text().splitlines() if "certificates/installed" in c]
    assert " -G " in listing and "--data-urlencode chargeBoxId=A&b " in listing
    assert "?chargeBoxId" not in listing


# -- certificates and customer data --------------------------------------------------------

CSMS_ROOT_TYPE = "CSMSRootCertificate"
MANUFACTURER_ROOT_TYPE = "ManufacturerRootCertificate"


@pytest.mark.parametrize(
    ("hook", "path", "expected"),
    [
        (
            "list_csms_root",
            "certificates/getInstalledCertificateIds",
            {"certificateType": [CSMS_ROOT_TYPE]},
        ),
        (
            "list_manufacturer_root",
            "certificates/getInstalledCertificateIds",
            {"certificateType": [MANUFACTURER_ROOT_TYPE]},
        ),
        (
            "list_two_certificate_types",
            "certificates/getInstalledCertificateIds",
            {"certificateType": [CSMS_ROOT_TYPE, MANUFACTURER_ROOT_TYPE]},
        ),
        ("list_all_certificates", "certificates/getInstalledCertificateIds", {}),
        (
            "list_v2g_root",
            "certificates/getInstalledCertificateIds",
            {"certificateType": ["V2GRootCertificate"]},
        ),
        (
            "list_v2g_chain",
            "certificates/getInstalledCertificateIds",
            {"certificateType": ["V2GCertificateChain"]},
        ),
        (
            "list_mo_root",
            "certificates/getInstalledCertificateIds",
            {"certificateType": ["MORootCertificate"]},
        ),
        (
            "delete_certificate",
            "certificates/deleteCertificate",
            {
                "certificateHashData": {
                    "hashAlgorithm": "SHA384",
                    "issuerNameHash": "12345678" * 12,
                    "issuerKeyHash": "98765432" * 12,
                    "serialNumber": "1001",
                }
            },
        ),
    ],
)
def test_citrineos_certificate_hooks_send_the_documented_request(fake_curl, hook, path, expected):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert f"/ocpp/2.0.1/{path}?" in _url(args)
    assert _body(args) == expected


@pytest.mark.parametrize(
    ("hook", "report", "clear", "reference"),
    [
        ("report_customer", True, False, "token"),
        ("clear_customer", False, True, "token"),
        ("clear_and_report_customer", True, True, "token"),
        ("clear_and_report_customer_id", True, True, "identifier"),
        ("clear_and_report_customer_certificate", True, True, "certificate"),
    ],
)
def test_citrineos_customer_hooks_name_one_customer(fake_curl, hook, report, clear, reference):
    done, args = fake_curl(CSMS["citrineos"][1], hook, CIT_ENV)
    assert done.returncode == 0, done.stderr
    assert "/ocpp/2.0.1/reporting/customerInformation?" in _url(args)
    body = _body(args)
    assert isinstance(body.pop("requestId"), int)
    named = {
        "token": {"idToken": {"idToken": "A1B2C3D4", "type": "ISO14443"}},
        "identifier": {"customerIdentifier": "OTS-CUSTOMER-0001"},
        "certificate": {
            "customerCertificate": {
                "hashAlgorithm": "SHA256",
                "issuerNameHash": "24683579" * 8,
                "issuerKeyHash": "97531864" * 8,
                "serialNumber": "7001",
            }
        },
    }[reference]
    assert body == {"report": report, "clear": clear, **named}


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is not installed")
@pytest.mark.parametrize(
    ("hook", "kind"),
    [
        ("install_csms_root", CSMS_ROOT_TYPE),
        ("install_manufacturer_root", MANUFACTURER_ROOT_TYPE),
        ("install_v2g_root", "V2GRootCertificate"),
        ("install_mo_root", "MORootCertificate"),
    ],
)
def test_citrineos_install_hooks_send_a_throwaway_root(fake_curl, tmp_path, hook, kind):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    env = {**CIT_ENV, "TMPDIR": str(scratch)}
    done, args = fake_curl(CSMS["citrineos"][1], hook, env)
    assert done.returncode == 0, done.stderr
    assert "/ocpp/2.0.1/certificates/installCertificate?" in _url(args)
    body = _body(args)
    assert set(body) == {"certificateType", "certificate"}
    assert body["certificateType"] == kind
    assert body["certificate"].startswith(CERTIFICATE_HEADER)
    assert "PRIVATE" not in json.dumps(body)
    assert len(body["certificate"]) <= 5500
    assert list(scratch.iterdir()) == []


def test_citrineos_install_hook_says_that_openssl_is_missing(tmp_path):
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("mktemp", "rm", "date", "tail"):
        (tools / name).symlink_to(shutil.which(name))
    done = subprocess.run(
        [shutil.which("sh"), str(CSMS["citrineos"][1]), "install_csms_root"],
        env={**CIT_ENV, "PATH": str(tools)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode != 0
    assert "openssl is not installed" in done.stderr


def test_the_seed_adds_the_prepaid_token_without_credit_of_the_2_1_profile(tmp_path):
    token = load_profile(NIGHTLY / "profiles" / "citrineos-21.yaml").id_tokens["no_credit"]
    done, sql = run_seed(tmp_path)
    assert done.returncode == 0, done.stderr
    assert f"('{token}', 'ISO14443', 'Accepted', 1, true, 0, now(), now())" in sql
