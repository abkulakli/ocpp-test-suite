import subprocess
import sys

import pytest

from ocpp_test_suite.schemas import known_actions, validate

BOOT16 = {"chargePointVendor": "V", "chargePointModel": "M"}
BOOT201 = {
    "reason": "PowerUp",
    "chargingStation": {"model": "M", "vendorName": "V"},
}


@pytest.mark.parametrize(
    ("version", "good", "bad"),
    [
        ("1.6", BOOT16, {"chargePointVendor": "V"}),
        ("2.0.1", BOOT201, {"reason": "PowerUp"}),
        ("2.1", BOOT201, {"reason": "PowerUp"}),
    ],
)
def test_validate_bootnotification(version, good, bad):
    assert validate(version, "BootNotification", "request", good) == []
    errors = validate(version, "BootNotification", "request", bad)
    assert errors and all(": " in e for e in errors)


def test_validate_response_and_dir_names():
    resp = {"currentTime": "2025-01-01T00:00:00Z", "interval": 300, "status": "Accepted"}
    assert validate("1.6", "BootNotification", "response", resp) == []
    assert validate("v16", "BootNotification", "response", resp) == []
    assert validate("2.0.1", "BootNotification", "response", resp) == []
    assert validate("v201", "BootNotification", "response", resp) == []
    assert validate("2.1", "BootNotification", "response", resp) == []
    assert validate("v21", "BootNotification", "response", resp) == []
    bad = {**resp, "status": "Nope"}
    assert validate("1.6", "BootNotification", "response", bad)


def test_validate_additional_property_v201():
    errors = validate("2.0.1", "BootNotification", "request", {**BOOT201, "extra": 1})
    assert errors
    assert any("extra" in e for e in errors)


def test_integer_accepts_300_0():
    for version in ("1.6", "2.0.1", "2.1"):
        resp = {"currentTime": "2025-01-01T00:00:00Z", "interval": 300.0, "status": "Accepted"}
        assert validate(version, "BootNotification", "response", resp) == []
    assert validate(
        "1.6",
        "BootNotification",
        "response",
        {"currentTime": "2025-01-01T00:00:00Z", "interval": 300.5, "status": "Accepted"},
    )


def test_unknown_action_returns_error_not_exception():
    errors = validate("1.6", "NoSuchAction", "request", {})
    assert len(errors) == 1 and "NoSuchAction" in errors[0]
    assert len(validate("1.6", "../Heartbeat", "request", {})) == 1
    with pytest.raises(ValueError):
        validate("9.9", "Heartbeat", "request", {})


def test_known_actions():
    v16, v201 = known_actions("1.6"), known_actions("2.0.1")
    assert "BootNotification" in v16 and "BootNotification" in v201
    assert "Heartbeat" in v16 and "TransactionEvent" in v201
    assert "TransactionEvent" not in v16
    assert not any(a.endswith(("Request", "Response")) for a in v201)
    assert known_actions("v16") == v16


def test_known_actions_for_2_1_include_the_2_0_1_ones_and_the_2_1_additions():
    v201, v21 = known_actions("2.0.1"), known_actions("2.1")
    assert v201 <= v21
    assert {"AFRRSignal", "AdjustPeriodicEventStream"} <= v21
    assert not any(a.endswith(("Request", "Response")) for a in v21)
    assert known_actions("v21") == v21


def test_2_1_has_its_own_schema_for_the_token_type():
    # In 2.1 the token type is a free string, not the 2.0.1 enumeration.
    token = {"idToken": "A1", "type": "SomethingNew"}
    assert validate("2.1", "Authorize", "request", {"idToken": token}) == []
    assert validate("2.0.1", "Authorize", "request", {"idToken": token})


def test_validate_does_not_need_ocpp_package():
    code = (
        "import sys\n"
        "sys.modules['ocpp'] = None\n"
        "from ocpp_test_suite.schemas import validate\n"
        "assert validate('1.6', 'Heartbeat', 'request', {}) == []\n"
        "assert validate('2.0.1', 'Heartbeat', 'request', {}) == []\n"
        "assert validate('2.1', 'Heartbeat', 'request', {}) == []\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_error_paths_write_list_indexes_in_brackets_and_keys_with_dots():
    payload = {
        "connectorId": 1,
        "meterValue": [
            {"timestamp": "2026-01-01T00:00:00Z", "sampledValue": [{"value": "1", "format": "x"}]}
        ],
    }
    errors = validate("1.6", "MeterValues", "request", payload)
    assert errors == [
        "$.meterValue[0].sampledValue[0].format: 'x' is not one of ['Raw', 'SignedData']"
    ]
