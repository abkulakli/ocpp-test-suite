"""In-repo fake adapter: a test double that replays the frame log a real simulator records.

This is test code and is never shipped. It opens no connection of any kind. For every
station it keeps an in-memory frame log in the format a real simulator would produce:
OCPP-J text frames, sequential ``seq``, timestamps, and ``connected``/``closed`` events.

Two layers decide what the log contains:

* ``CsmsBehavior`` switches mirror what a central system does: boot status, how it answers
  an unknown action or a malformed frame, an unsolicited call mid-scenario, an invalid
  Heartbeat payload, log lag, quota exhaustion, reachability.
* A ``script`` callable may be given instead for one-off cases. It is awaited with the
  ``FakeStation`` right after the station connects and may replace
  ``station.behavior``, set ``station.reply_for`` (a function ``(action, payload) -> dict | None``
  that decides the CSMS reply; ``None`` means "unknown action") or emit extra frames.

CSMS-initiated calls (RemoteStart/Stop, Reset, configuration, variables, TriggerMessage) are
started by the trigger-hook scripts in ``tests/acceptance/hooks``: a hook appends one JSON
line to ``<queue_dir>/<cp_id>.jsonl`` and the fake picks it up the next time the log is
read. It is a plain file queue, not an OCPP connection.
"""

from __future__ import annotations

import itertools
import json
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ocpp_test_suite.adapters import (
    ALL_CAPABILITIES,
    AdapterSetupError,
    CapabilityMissing,
    Frame,
    QuotaExceeded,
    StationSpec,
)

PLANS_URL = "https://plans.example.test/pricing"
DEFAULT_VALID_TOKENS = ("VALID-TOKEN-1", "SIBLING-TOKEN-1", "MASTER-TOKEN-1")
#: Tokens that share a parent id: the second one is the group mate of the first.
DEFAULT_PARENTS = {
    "VALID-TOKEN-1": "PARENT-1",
    "SIBLING-TOKEN-1": "PARENT-1",
    "MASTER-TOKEN-1": "MASTER-GROUP",
}
#: The token of a prepaid account with nothing left on it.
NO_CREDIT_TOKEN = "NOCREDIT-TOKEN-1"
#: Tokens the CSMS knows and refuses with a status of their own.
DEFAULT_REFUSED_TOKENS = {"EXPIRED-TOKEN-1": "Expired", "BLOCKED-TOKEN-1": "Blocked"}


@dataclass
class CsmsBehavior:
    """Switches that make the fake CSMS correct (defaults) or deliberately broken."""

    boot_status: str = "Accepted"
    #: The first N BootNotification calls answer Pending, later ones use ``boot_status``.
    boot_pending_times: int = 0
    #: The ``interval`` of a Pending BootNotification answer.
    boot_pending_interval: Any = 1
    #: "NotImplemented" (correct), "close" (CSMS closes the socket), "wrong_code",
    #: "empty_description" (the correct code with an empty description).
    unknown_action_reply: str = "NotImplemented"
    #: "FormatViolation" (the version's correct code), "MessageTypeNotSupported" (the 2.x code
    #: for an unknown message type), "wrong_code" (InternalError), "close", "none" (silence).
    malformed_reply: str = "FormatViolation"
    #: After BootNotification the CSMS calls GetConfiguration (1.6) or GetBaseReport (2.0.1)
    #: before it answers the boot call, so matching must go by message id.
    send_unsolicited_get_configuration: bool = False
    #: Heartbeat answers carry a payload that breaks the schema.
    invalid_heartbeat_payload: bool = False
    #: Frames become visible in ``frames()`` this long after they happened.
    log_lag_s: float = 0.0
    #: CSMS answers happen this long after the call (the frame's own timestamp is late too).
    reply_delay_s: float = 0.0
    #: CSMS answers are visible at once but stamped this much later (a simulator clock that
    #: runs ahead): the frame is "late by" more than the step timeout without being missing.
    reply_stamp_late_s: float = 0.0
    #: Limit ``reply_stamp_late_s`` to answers of this action (None: every answer).
    late_reply_to: str | None = None
    #: The CSMS never answers calls of this action (silence).
    no_reply_to: str | None = None
    #: Raise QuotaExceeded once this many frames were recorded by the adapter.
    quota_after_frames: int | None = None
    #: Raise QuotaExceeded when a station is opened after this many were opened before
    #: (the quota runs out between scenarios; scenarios open one station each).
    quota_after_stations: int | None = None
    #: False: open_station fails as if the simulator could not reach the CSMS.
    reachable: bool = True
    #: Tokens the CSMS accepts; every other token is answered Invalid, or with its own status
    #: when ``refused_tokens`` names it.
    valid_tokens: tuple[str, ...] = DEFAULT_VALID_TOKENS
    refused_tokens: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_REFUSED_TOKENS))
    #: The parent id (1.6) or group id (2.0.1) the CSMS reports for a token it accepts.
    parents: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_PARENTS))
    #: What the CSMS does with a CallResult for a call it never made: "ignore" (correct) or
    #: "close" (it drops the connection).
    unsolicited_result_reply: str = "ignore"
    #: What the CSMS does with a SEND frame: "none" (correct), "error" or "close".
    send_answer: str = "none"
    #: Echo credentials into the frame log the way a careless simulator might (password in
    #: the connection URL and in CallError descriptions, API key in an authorization detail
    #: and in CallError descriptions).
    leak_secrets: bool = False


# --- OCPP-J encoding -----------------------------------------------------------------


def _dump(obj: list) -> str:
    return json.dumps(obj, separators=(",", ":"))


def encode_call(uid: str, action: str, payload: dict) -> str:
    return _dump([2, uid, action, payload])


def encode_result(uid: str, payload: dict) -> str:
    return _dump([3, uid, payload])


def encode_error(uid: str, code: str, description: str = "", details: dict | None = None) -> str:
    return _dump([4, uid, code, description, details or {}])


# --- payload tables ------------------------------------------------------------------

_COMPONENT = {"name": "OCPPCommCtrlr"}
_DATA_TRANSFER_CALL = {"vendorId": "org.example.ocpp-test-suite", "messageId": "Ping", "data": "x"}
_VARIABLE = {"name": "HeartbeatInterval"}
_FIRMWARE_MD5 = "0123456789abcdef0123456789abcdef"
_SECOND_GET = {"component": {"name": "AuthCtrlr"}, "variable": {"name": "Enabled"}}
_SECOND_SET = {"component": {"name": "SampledDataCtrlr"}, "variable": {"name": "TxUpdatedInterval"}}

#: Station-initiated actions the fake CSMS knows, per OCPP version key.
_KNOWN_STATION_ACTIONS = {
    "v16": {
        "BootNotification", "Heartbeat", "StatusNotification", "Authorize", "StartTransaction",
        "StopTransaction", "MeterValues", "DataTransfer", "FirmwareStatusNotification",
        "DiagnosticsStatusNotification", "LogStatusNotification", "SecurityEventNotification",
        "SignedFirmwareStatusNotification",
    },
    "v201": {
        "BootNotification", "Heartbeat", "StatusNotification", "Authorize", "TransactionEvent",
        "MeterValues", "DataTransfer", "NotifyReport", "FirmwareStatusNotification",
        "NotifyCustomerInformation", "ReservationStatusUpdate", "NotifyMonitoringReport",
        "LogStatusNotification", "SecurityEventNotification", "NotifyEvent",
        "ReportChargingProfiles", "NotifyChargingLimit", "ClearedChargingLimit",
        "NotifyEVChargingNeeds", "NotifyEVChargingSchedule",
        "PublishFirmwareStatusNotification", "NotifyDisplayMessages", "NotifySettlement",
        "VatNumberValidation", "NotifyPriorityCharging",
        "NotifyDERStartStop", "NotifyDERAlarm", "ReportDERControl", "BatterySwap",
        "OpenPeriodicEventStream", "ClosePeriodicEventStream",
    },
}  # fmt: skip


def _station_default_reply(version: str, action: str, payload: dict) -> dict | None:
    """What a simulator answers by default when the CSMS calls it."""
    if version == "v16":
        table = {
            "RemoteStartTransaction": {"status": "Accepted"},
            "RemoteStopTransaction": {"status": "Accepted"},
            "Reset": {"status": "Accepted"},
            "GetConfiguration": {
                "configurationKey": [{"key": "HeartbeatInterval", "readonly": False, "value": "10"}]
            },
            "ChangeConfiguration": {"status": "Accepted"},
            "TriggerMessage": {"status": "Accepted"},
            "SendLocalList": {"status": "Accepted"},
            "UpdateFirmware": {},
            "CancelReservation": {"status": "Accepted"},
            "SetChargingProfile": {"status": "Accepted"},
            "ClearChargingProfile": {"status": "Accepted"},
            "InstallCertificate": {"status": "Accepted"},
            "GetInstalledCertificateIds": {"status": "NotFound"},
            "DeleteCertificate": {"status": "Accepted"},
            "GetLog": {"status": "Accepted"},
            "SignedUpdateFirmware": {"status": "Accepted"},
        }
    else:
        table = {
            "RequestStartTransaction": {"status": "Accepted"},
            "RequestStopTransaction": {"status": "Accepted"},
            "Reset": {"status": "Accepted"},
            "GetBaseReport": {"status": "Accepted"},
            "TriggerMessage": {"status": "Accepted"},
            "UpdateFirmware": {"status": "Accepted"},
            "UsePriorityCharging": {"status": "Accepted"},
            "GetPeriodicEventStream": {},
            "GetVariables": {
                "getVariableResult": [
                    {
                        "attributeStatus": "Accepted",
                        "attributeValue": "10",
                        "component": _COMPONENT,
                        "variable": _VARIABLE,
                    }
                ]
            },
            "SetVariables": {
                "setVariableResult": [
                    {
                        "attributeStatus": "Accepted",
                        "component": _COMPONENT,
                        "variable": _VARIABLE,
                    }
                ]
            },
        }
    return table.get(action)


def _charging_profile(purpose: str) -> dict:
    return {
        "chargingProfileId": 7,
        "stackLevel": 2,
        "chargingProfilePurpose": purpose,
        "chargingProfileKind": "Relative",
        "chargingSchedule": {
            "chargingRateUnit": "A",
            "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16}],
        },
    }


#: The first certificate the security scenarios have the station report.
_CERTIFICATE_HASH = {
    "hashAlgorithm": "SHA256",
    "issuerNameHash": "1234567890" * 6 + "1234",
    "issuerKeyHash": "9876543210" * 6 + "9876",
}


_V201_ROOTS = {
    "csms-root": "CSMSRootCertificate",
    "manufacturer-root": "ManufacturerRootCertificate",
    "v2g-root": "V2GRootCertificate",
    "mo-root": "MORootCertificate",
    "v2g-chain": "V2GCertificateChain",
}
_V201_ALL_TYPES = (
    "V2GRootCertificate",
    "MORootCertificate",
    "CSMSRootCertificate",
    "V2GCertificateChain",
    "ManufacturerRootCertificate",
)


def _v201_listed(param: str, token: str) -> dict:
    if param == "every-type":
        return {}
    if param == "two-types":
        return {"certificateType": [_V201_ROOTS["csms-root"], _V201_ROOTS["manufacturer-root"]]}
    return {"certificateType": [_V201_ROOTS[param]]}


def _v201_delete(serial: str, token: str) -> dict:
    """The hash data of the reported certificate with serial number 1001."""
    return {
        "certificateHashData": {
            "hashAlgorithm": "SHA384",
            "issuerNameHash": "12345678" * 12,
            "issuerKeyHash": "98765432" * 12,
            "serialNumber": serial,
        }
    }


#: The invented customer certificate of the hook clear_and_report_customer_certificate.
_V201_CUSTOMER_CERTIFICATE = {
    "hashAlgorithm": "SHA256",
    "issuerNameHash": "24683579" * 8,
    "issuerKeyHash": "97531864" * 8,
    "serialNumber": "7001",
}


def _v201_customer(param: str, token: str) -> dict:
    payload = {"requestId": 44, "report": "report" in param, "clear": "clear" in param}
    if param.endswith("-id"):
        return {**payload, "customerIdentifier": "OTS-CUSTOMER-0001"}
    if param.endswith("-certificate"):
        return {**payload, "customerCertificate": dict(_V201_CUSTOMER_CERTIFICATE)}
    return {**payload, "idToken": {"idToken": token, "type": "ISO14443"}}


_V201_CUSTOMER_CALLS = {
    "InstallCertificate": lambda param, token: {
        "certificateType": _V201_ROOTS[param],
        "certificate": "stand-in certificate",
    },
    "GetInstalledCertificateIds": _v201_listed,
    "DeleteCertificate": _v201_delete,
    "CustomerInformation": _v201_customer,
}


def _v201_local_list(param: str, token: str) -> dict:
    """SendLocalList as the OCPP 2.0.1 hooks ask for it; the parameter names the hook."""

    def entry(name: str, **info) -> dict:
        out = {"idToken": {"idToken": name, "type": "ISO14443"}}
        return {**out, "idTokenInfo": info} if info else out

    known = entry(token, status="Accepted")
    group = {"idToken": DEFAULT_PARENTS.get(token, "PARENT-1"), "type": "Central"}
    lists = {
        "Full": [known],
        "Differential": [known],
        "remove": [entry(token)],
        "empty": [],
        "group": [
            entry(token, status="Accepted", groupIdToken=group),
            entry(DEFAULT_VALID_TOKENS[1], status="Accepted", groupIdToken=group),
        ],
        "blocked": [known, entry("BLOCKED-TOKEN-1", status="Blocked")],
    }
    differential = param in ("Differential", "remove")
    out = {"versionNumber": 2, "updateType": "Differential" if differential else "Full"}
    if lists[param]:
        out["localAuthorizationList"] = lists[param]
    return out


def _v201_reservation(param: str, token: str, cmd: dict) -> dict:
    """ReserveNow as the OCPP 2.0.1 hooks ask for it; the parameter names the hook."""
    lifetime = timedelta(seconds=50) if param == "short" else timedelta(hours=1)
    expiry = datetime.now(timezone.utc) + lifetime
    out = {
        "id": int(cmd.get("reservation_id") or 1),
        "expiryDateTime": expiry.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "idToken": {"idToken": token, "type": "ISO14443"},
    }
    if param not in ("station", "connector_type"):
        out["evseId"] = int(cmd.get("evse_id") or 1)
    if param == "connector_type":
        out["connectorType"] = "cType2"
    if param == "parent":
        group = DEFAULT_PARENTS.get(token, "PARENT-1")
        out["groupIdToken"] = {"idToken": group, "type": "Central"}
    return out


_V201_PROFILE_IDS = itertools.count(100)


def _v201_set_profile(param: str, cmd: dict, tx) -> dict:
    """SetChargingProfile as the OCPP 2.0.1 hooks ask for it; the parameter names the hook."""
    given = cmd.get("charging_profile_id")
    purpose = param.removeprefix("all-")
    kinds = {"ChargingStationMaxProfile": "Absolute", "recurring": "Recurring"}
    kind = kinds.get(param, "Relative")
    if param == "recurring":
        purpose = "TxDefaultProfile"
    schedule: dict = {
        "id": next(_V201_PROFILE_IDS),
        "chargingRateUnit": "A",
        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16}],
    }
    profile: dict = {
        "id": int(given) if given else next(_V201_PROFILE_IDS),
        "stackLevel": 0,
        "chargingProfilePurpose": purpose,
        "chargingProfileKind": kind,
        "chargingSchedule": [schedule],
    }
    if kind != "Relative":
        schedule["startSchedule"] = "2020-01-01T00:00:00.000Z"
    if kind == "Recurring":
        profile["recurrencyKind"] = "Daily"
    if purpose == "TxProfile":
        profile["transactionId"] = str(tx or "tx-unknown")
    whole = param.startswith("all-") or purpose == "ChargingStationMaxProfile"
    return {"evseId": 0 if whole else int(cmd.get("evse_id") or 1), "chargingProfile": profile}


def _v201_get_profiles(param: str, cmd: dict) -> dict:
    """GetChargingProfiles as the OCPP 2.0.1 hooks ask for it; the parameter names the hook."""
    evse = int(cmd.get("evse_id") or 1)
    default = {"chargingProfilePurpose": "TxDefaultProfile"}
    station = {"chargingProfilePurpose": "ChargingStationMaxProfile"}
    number = int(cmd.get("charging_profile_id") or 1001)
    requests = {
        "station": {"evseId": 0, "chargingProfile": station},
        "level": {"evseId": evse, "chargingProfile": {**default, "stackLevel": 0}},
        "ids": {"chargingProfile": {"chargingProfileId": [number]}},
        "source": {"chargingProfile": {"chargingLimitSource": ["EMS"]}},
    }
    return {"requestId": 45, **requests.get(param, {"evseId": evse, "chargingProfile": default})}


_CRITERIA = ["ThresholdMonitoring", "DeltaMonitoring", "PeriodicMonitoring"]


def _v201_monitoring(action: str, param: str, cmd: dict) -> dict:
    """The monitoring and custom report requests; the parameter names the hook or its variant."""
    evse = int(cmd.get("evse_id") or 1)
    if action == "SetMonitoringBase":
        return {"monitoringBase": param or "All"}
    if action == "SetMonitoringLevel":
        return {"severity": int(param or 4)}
    if action == "ClearVariableMonitoring":
        number = int(cmd.get("monitor_id") or 1)
        return {"id": [number + 1000 if param == "other-id" else number]}
    if action == "SetVariableMonitoring":
        first = {
            "component": {"name": "ChargingStation"},
            "variable": {"name": "Power"},
            "type": "Periodic" if param == "periodic" else "UpperThreshold",
            "severity": 8 if param == "periodic" else 4,
            "value": 900 if param == "periodic" else 11000,
        }
        entries = [first]
        if param == "many":
            entries.append({**first, "component": {"name": "EVSE", "evse": {"id": evse}}})
        return {"setMonitoringData": entries}
    station = {"name": "ChargingStation"}
    one_evse = {"name": "EVSE", "evse": {"id": evse}}
    if action == "GetReport":
        state = {"name": "AvailabilityState"}
        return {
            "requestId": 52,
            "componentCriteria": ["Active", "Available", "Enabled", "Problem"],
            "componentVariable": [
                {"component": station, "variable": state},
                {"component": one_evse, "variable": state},
            ],
        }
    power = {"component": station, "variable": {"name": "Power"}}
    request: dict = {"requestId": 51}
    if param in ("criteria", "both"):
        request["monitoringCriteria"] = list(_CRITERIA)
    if param == "variable":
        request["componentVariable"] = [power]
    if param == "both":
        request["componentVariable"] = [power, {**power, "component": one_evse}]
    return request


def _v201_display(action: str, param: str, cmd: dict, tx) -> dict:
    """The display message and cost requests; the parameter names the hook or its variant."""
    number = int(cmd.get("display_message_id") or 4711)
    if action == "ClearDisplayMessage":
        return {"id": number + 1000 if param == "other-message-id" else number}
    if action == "CostUpdated":
        running = "other" if param == "other-transaction" else str(tx or "unknown")
        return {"totalCost": 4.5, "transactionId": running}
    if action == "GetDisplayMessages":
        request: dict = {"requestId": 61}
        if param == "messages-id":
            request["id"] = [number]
        if param == "messages-priority":
            request["priority"] = "NormalCycle"
        if param == "messages-state":
            request["state"] = "Idle"
        return request
    message = {
        "id": number,
        "priority": "NormalCycle",
        "message": {"format": "UTF8", "language": "en-US", "content": "Test message"},
    }
    if param == "shown-idle":
        message["state"] = "Idle"
    if param in ("in-transaction", "scheduled-in-transaction"):
        message["transactionId"] = str(tx)
    if param.startswith("scheduled"):
        for name, hours in (("startDateTime", 1), ("endDateTime", 2)):
            when = datetime.now(timezone.utc) + timedelta(hours=hours)
            message[name] = when.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"message": message}


_NETWORK_VARIABLES = {
    "OcppCsmsUrl": "wss://csms.example.invalid/ocpp",
    "OcppTransport": "JSON",
    "SecurityProfile": "2",
    "MessageTimeout": "30",
    "OcppInterface": "Wired0",
    "ApnEnabled": "false",
    "VpnEnabled": "false",
}


def _v21_tariff(tariff_id: str) -> dict:
    return {
        "tariffId": tariff_id,
        "currency": "EUR",
        "energy": {"prices": [{"priceKwh": 0.25}]},
    }


_V2X_CURVES = {
    "v2xBaseline": 0,
    "v2xFreqWattCurve": [{"frequency": 49.8, "power": -5000}, {"frequency": 50.2, "power": 5000}],
    "v2xSignalWattCurve": [{"signal": -1, "power": -2000}, {"signal": 1, "power": 2000}],
}
#: For each V2X hook the kind of the profile and the members of its period.
_V2X_PERIODS = {
    "central-push": ("Dynamic", {"operationMode": "CentralSetpoint", "setpoint": -5000}),
    "external-setpoint": ("Relative", {"operationMode": "ExternalSetpoint"}),
    "external-limit": ("Relative", {"operationMode": "ExternalLimits"}),
    "idle": ("Relative", {"operationMode": "Idle"}),
    "load-balancing": ("Relative", {"operationMode": "LocalLoadBalancing"}),
    "central-schedule": ("Relative", {"operationMode": "CentralSetpoint", "setpoint": -5000}),
    "central-frequency": ("Dynamic", {"operationMode": "CentralFrequency", "setpoint": -3000}),
    "frequency": ("Relative", {"operationMode": "LocalFrequency", **_V2X_CURVES}),
}


def _v2x_profile(name: str, cmd: dict, tx) -> dict:
    kind, period = _V2X_PERIODS[name]
    request = _v201_set_profile("TxProfile", cmd, tx)
    profile = request["chargingProfile"]
    profile["chargingProfileKind"] = kind
    profile["chargingSchedule"][0]["chargingRateUnit"] = "W"
    profile["chargingSchedule"][0]["chargingSchedulePeriod"] = [{"startPeriod": 0, **period}]
    return request


def _v21_call(action: str, param: str, cmd: dict, tx) -> dict | None:
    """The payload of a call that only OCPP 2.1 has, or ``None``."""
    evse = int(cmd.get("evse_id") or 1)
    if action == "SetVariables" and param in ("NetworkConfiguration", "OCPPCommCtrlr"):
        component = {"name": param, "instance": "1"}
        return {
            "setVariableData": [
                {"component": component, "variable": {"name": name}, "attributeValue": value}
                for name, value in _NETWORK_VARIABLES.items()
            ]
        }
    if action == "TriggerMessage" and param.endswith("custom"):
        name = "OcppTestSuite" if param == "custom" else "SomethingElse"
        return {"requestedMessage": "CustomTrigger", "customTrigger": name}
    if action == "SetDefaultTariff":
        return {"evseId": evse, "tariff": _v21_tariff("tariff-1")}
    if action == "ClearTariffs":
        given = cmd.get("tariff_id") or "tariff-1"
        return {"tariffIds": [given if param == "of-tariff" else "another-tariff"]}
    if action == "ChangeTransactionTariff":
        of = str(tx or "tx-unknown") if param == "running" else "another-transaction"
        return {"transactionId": of, "tariff": _v21_tariff("tariff-2")}
    if action == "NotifyWebPaymentStarted":
        return {"evseId": evse, "timeout": 120}
    if action == "SetChargingProfile" and param in _V21_PROFILES:
        request = _v201_set_profile("TxDefaultProfile", cmd, tx)
        _V21_PROFILES[param](request["chargingProfile"])
        return request
    if action == "SetChargingProfile" and param.startswith("v2x-"):
        return _v2x_profile(param.removeprefix("v2x-"), cmd, tx)
    if action == "UpdateDynamicSchedule":
        given = int(cmd.get("charging_profile_id") or 1)
        return {"chargingProfileId": given, "scheduleUpdate": {"setpoint": -3000}}
    if action == "AFRRSignal":
        return {"timestamp": "2030-01-01T00:00:00.000Z", "signal": 1}
    if action == "SetDERControl":
        droop = {
            "priority": 0, "overFreq": 50.2, "underFreq": 49.8, "overDroop": 4,
            "underDroop": 4, "responseTime": 5,
        }
        return {
            "isDefault": True, "controlId": "droop-1", "controlType": param or "FreqDroop",
            "freqDroop": droop,
        }
    if action == "GetDERControl":
        return {"requestId": 51, "controlType": "FreqDroop"}
    if action == "ClearDERControl":
        return {"isDefault": True, "controlType": "FreqDroop"}
    if action == "RequestBatterySwap":
        token = cmd.get("id_token") or DEFAULT_VALID_TOKENS[0]
        if param == "another-token":
            token = "OTHER-DRIVER"
        return {"requestId": 52, "idToken": {"idToken": token, "type": "ISO14443"}}
    if action == "UsePriorityCharging":
        activate = param != "priority-off"
        return {"transactionId": str(tx or "tx-unknown"), "activate": activate}
    if action == "GetPeriodicEventStream":
        return {}
    if action == "SetVariableMonitoring" and param in ("target-delta", "stream"):
        monitor = {
            "component": {"name": "ChargingStation"},
            "variable": {"name": "Power"},
            "type": "TargetDelta",
            "severity": 4,
            "value": 500,
        }
        if param == "stream":
            monitor |= {"type": "Periodic", "severity": 8, "value": 60}
            monitor["periodicEventStream"] = {"interval": 60}
        return {"setMonitoringData": [monitor]}
    if action == "InstallCertificate" and param == "oem-root":
        return {
            "certificateType": "OEMRootCertificate",
            "certificate": "stand-in certificate",
        }
    if action == "SetDisplayMessage" and param == "languages":
        message = _v201_display(action, "shown", cmd, tx)
        other = {"format": "UTF8", "language": "tr-TR", "content": "Deneme iletisi"}
        message["message"]["messageExtra"] = [other]
        return message
    return None


def _priority_profile(profile: dict) -> None:
    profile["chargingProfilePurpose"] = "PriorityCharging"


#: What the 2.1 hooks for a profile change in a plain default profile.
_V21_PROFILES = {
    "offline-duration": lambda p: p.update(
        maxOfflineDuration=600, invalidAfterOfflineDuration=True
    ),
    "limit-at-soc": lambda p: p["chargingSchedule"][0].update(limitAtSoC={"soc": 80, "limit": 6}),
    "randomized-delay": lambda p: p["chargingSchedule"][0].update(randomizedDelay=600),
    "priority": _priority_profile,
}


def _csms_call(version: str, cmd: dict, last_tx) -> tuple[str, dict]:
    """Build the CSMS-initiated call for one hook command line."""
    action = cmd["action"]
    param = cmd.get("param") or ""
    token = cmd.get("id_token") or DEFAULT_VALID_TOKENS[0]
    connector = int(cmd.get("connector_id") or 1)
    evse = int(cmd.get("evse_id") or 1)
    tx = cmd.get("transaction_id") or last_tx
    if version == "v201" and (new := _v21_call(action, param, cmd, tx)) is not None:
        return action, new
    if version == "v16":
        profile = _charging_profile(
            "TxProfile" if action == "RemoteStartTransaction" else param or "TxDefaultProfile"
        )
        remote_start = {"idTag": token, "connectorId": connector}
        if param == "profile":
            remote_start["chargingProfile"] = profile
        set_profile = {"connectorId": connector, "csChargingProfiles": profile}
        if param == "TxProfile":
            profile["transactionId"] = int(tx or 1001)
        lifetime = timedelta(seconds=50) if param == "short" else timedelta(hours=1)
        expiry = (datetime.now(timezone.utc) + lifetime).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        reserve = {
            "connectorId": 0 if param == "station" else connector,
            "expiryDate": expiry,
            "idTag": token,
            "reservationId": 1,
        }
        if param == "parent":
            reserve["parentIdTag"] = DEFAULT_PARENTS.get(token, "PARENT-1")
        payloads = {
            "RemoteStartTransaction": remote_start,
            "SetChargingProfile": set_profile,
            "ClearChargingProfile": {"id": profile["chargingProfileId"]},
            "CancelReservation": {"reservationId": int(cmd.get("reservation_id") or 1)},
            "RemoteStopTransaction": {"transactionId": int(tx or 1001)},
            "Reset": {"type": param or "Soft"},
            # No parameter or "all": no key is named. Any other parameter is the key.
            "GetConfiguration": {} if param in ("", "all") else {"key": [param]},
            "ChangeConfiguration": {"key": "HeartbeatInterval", "value": "30"},
            "TriggerMessage": {
                "requestedMessage": param or "StatusNotification",
                "connectorId": connector,
            },
            "ChangeAvailability": {"connectorId": connector, "type": param or "Operative"},
            "ClearCache": {},
            # A parameter is a connector number of its own, not the one from the profile.
            "UnlockConnector": {"connectorId": int(param) if param.isdigit() else connector},
            "SendLocalList": {
                "listVersion": 2,
                "updateType": param or "Full",
                "localAuthorizationList": [{"idTag": token, "idTagInfo": {"status": "Accepted"}}],
            },
            "UpdateFirmware": {
                "location": "ftp://download.example.invalid/firmware.bin",
                "retrieveDate": "2020-01-01T00:00:00.000Z",
            },
            "DataTransfer": _DATA_TRANSFER_CALL,
            "GetLocalListVersion": {},
            "ReserveNow": reserve,
            "GetCompositeSchedule": {"connectorId": connector, "duration": 3600},
            "GetDiagnostics": {"location": "ftp://upload.example.invalid/diagnostics"},
            # Stand-in texts: the repository holds no certificate, key or signature.
            "InstallCertificate": {
                "certificateType": param or "ManufacturerRootCertificate",
                "certificate": "stand-in root certificate",
            },
            "GetInstalledCertificateIds": {
                "certificateType": param or "ManufacturerRootCertificate"
            },
            "DeleteCertificate": {
                "certificateHashData": {**_CERTIFICATE_HASH, "serialNumber": param or "1001"}
            },
            "GetLog": {
                "logType": param or "SecurityLog",
                "requestId": 41,
                "log": {"remoteLocation": "ftp://upload.example.invalid/logs"},
            },
            "SignedUpdateFirmware": {
                "requestId": 42,
                "firmware": {
                    "location": "https://download.example.invalid/firmware.bin",
                    "retrieveDateTime": "2020-01-01T00:00:00.000Z",
                    "signingCertificate": "stand-in signing certificate",
                    "signature": "stand-in signature",
                },
            },
        }
    else:
        # "many" asks for two variables; "evse-<type>" resets one EVSE.
        variables = [{"component": _COMPONENT, "variable": _VARIABLE}]
        settings = [{"attributeValue": "30", **variables[0]}]
        if param == "many" and action == "GetVariables":
            variables = [*variables, _SECOND_GET]
        if param == "many" and action == "SetVariables":
            settings = [*settings, {"attributeValue": "60", **_SECOND_SET}]
        reset = {"type": param.removeprefix("evse-") or "OnIdle"}
        if param.startswith("evse-"):
            reset["evseId"] = evse
        # "all-<message>" triggers without an EVSE; "station-<status>" changes the whole station.
        where = {"id": evse, "connectorId": connector}
        trigger = {"requestedMessage": param or "StatusNotification", "evse": where}
        if param.startswith("all-"):
            trigger = {"requestedMessage": param.removeprefix("all-")}
        availability = {"operationalStatus": param or "Operative", "evse": where}
        if param.startswith("station-"):
            availability = {"operationalStatus": param.removeprefix("station-")}
        status_of = {} if param == "no-transaction" else {"transactionId": str(tx or "tx-unknown")}
        # "download-later" and "install-later" put one of the two dates of an update ahead.
        later = (datetime.now(timezone.utc) + timedelta(minutes=10)).strftime(
            "%Y-%m-%dT%H:%M:%S.000Z"
        )
        firmware = {
            "location": "https://download.example.invalid/firmware.bin",
            "retrieveDateTime": "2020-01-01T00:00:00.000Z",
            "signingCertificate": "stand-in signing certificate",
            "signature": "stand-in signature",
        }
        if param == "download-later":
            firmware["retrieveDateTime"] = later
        if param == "install-later":
            firmware["installDateTime"] = later
        payloads = {
            "UpdateFirmware": {"requestId": 43, "firmware": firmware},
            "PublishFirmware": {
                "requestId": 44,
                "location": "https://download.example.invalid/firmware.bin",
                "checksum": _FIRMWARE_MD5,
            },
            "UnpublishFirmware": {"checksum": _FIRMWARE_MD5},
            "GetTransactionStatus": status_of,
            "RequestStartTransaction": {
                "idToken": {"idToken": token, "type": "ISO14443"},
                "remoteStartId": 1,
                "evseId": evse,
            },
            "RequestStopTransaction": {"transactionId": str(tx or "tx-unknown")},
            "Reset": reset,
            "GetVariables": {"getVariableData": variables},
            "SetVariables": {"setVariableData": settings},
            "SetNetworkProfile": {
                "configurationSlot": 1,
                "connectionData": {
                    "ocppVersion": "OCPP20",
                    "ocppTransport": param or "JSON",
                    "ocppCsmsUrl": "wss://csms.example.invalid/ocpp",
                    "messageTimeout": 30,
                    "securityProfile": 2,
                    "ocppInterface": "Wired0",
                },
            },
            "TriggerMessage": trigger,
            "ChangeAvailability": availability,
            "ClearCache": {},
            "UnlockConnector": {"evseId": evse, "connectorId": connector},
            "DataTransfer": _DATA_TRANSFER_CALL,
            "GetLocalListVersion": {},
            "GetBaseReport": {"requestId": 1, "reportBase": param or "SummaryInventory"},
            "GetCompositeSchedule": {"duration": 3600, "evseId": evse},
            "GetLog": {
                "logType": param or "DiagnosticsLog",
                "requestId": 1,
                "log": {"remoteLocation": "ftp://upload.example.invalid/logs"},
            },
        }
    if version == "v201" and action in _V201_CUSTOMER_CALLS:
        payloads[action] = _V201_CUSTOMER_CALLS[action](param, token)
    if version == "v201" and action in (
        "GetMonitoringReport",
        "GetReport",
        "SetMonitoringBase",
        "SetMonitoringLevel",
        "SetVariableMonitoring",
        "ClearVariableMonitoring",
    ):
        payloads[action] = _v201_monitoring(action, param, cmd)
    if version == "v201" and action in (
        "SetDisplayMessage",
        "GetDisplayMessages",
        "ClearDisplayMessage",
        "CostUpdated",
    ):
        payloads[action] = _v201_display(action, param, cmd, tx)
    if version == "v201" and action == "SendLocalList":
        payloads[action] = _v201_local_list(param, token)
    if version == "v201" and action == "ReserveNow":
        payloads[action] = _v201_reservation(param, token, cmd)
    if version == "v201" and action == "SetChargingProfile":
        payloads[action] = _v201_set_profile(param, cmd, tx)
    if version == "v201" and action == "GetChargingProfiles":
        payloads[action] = _v201_get_profiles(param, cmd)
    if version == "v201" and action == "RequestStartTransaction" and param == "profile":
        profile = _v201_set_profile("TxProfile", cmd, None)["chargingProfile"]
        del profile["transactionId"]
        payloads[action] = {**payloads[action], "chargingProfile": profile}
    if version == "v201" and action == "GetCompositeSchedule" and param == "station":
        payloads[action] = {"duration": 3600, "evseId": 0}
    if version == "v201" and action == "ClearChargingProfile":
        payloads[action] = (
            {"chargingProfileId": int(cmd.get("charging_profile_id") or 1)}
            if param == "by-id"
            else {
                "chargingProfileCriteria": {
                    "chargingProfilePurpose": "TxDefaultProfile",
                    "stackLevel": 0,
                }
            }
        )
    if version == "v201" and action == "CancelReservation":
        payloads[action] = {"reservationId": int(cmd.get("reservation_id") or 1)}
    if action not in payloads:
        raise ValueError(f"fake CSMS cannot build a {action} call for {version}")
    return action, payloads[action]


# --- the station ---------------------------------------------------------------------


@dataclass
class _Pending:
    due: float
    order: int
    direction: str
    text: str
    event: str | None
    detail: dict | None
    stamp_offset: float = 0.0


class FakeStation:
    """One simulated station: its frame log and the CSMS behind it."""

    def __init__(
        self, adapter: FakeAdapter, handle: str, spec: StationSpec, behavior: CsmsBehavior
    ):
        self.adapter = adapter
        self.handle = handle
        self.spec = spec
        self.behavior = behavior
        # OCPP 2.1 answers like 2.0.1 here; only the subprotocol differs.
        self.version = "v16" if spec.ocpp == "1.6" else "v201"
        self.connected = False
        self.reply_for: Callable[[str, dict], dict | None] = self.default_reply
        self.overrides: dict[str, tuple[dict | None, str | None]] = {}
        self._pending: list[_Pending] = []
        self._frames: list[Frame] = []
        self._order = 0
        self._uid = 0
        self._csms_uid = 0
        self._boots = 0
        # A new station starts at the end of the queue, so hook commands queued for an
        # earlier station with the same cp_id are never replayed.
        self._queue_pos = self._queue_length()
        #: Every frame ever emitted as (direction, text), whatever the log lag.
        self.emitted: list[tuple[str, str]] = []
        self.last_transaction_id: int | str | None = None
        self.vehicle_limit: float = 0

    # -- time and log ---------------------------------------------------------------

    def _now(self) -> float:
        return self.adapter.clock()

    def _iso(self) -> str:
        stamp = datetime.fromtimestamp(self._now(), tz=timezone.utc)
        return stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def _push(self, direction, text, delay=0.0, event=None, detail=None, stamp_offset=0.0) -> None:
        self._order += 1
        if direction != "event":
            self.adapter.frame_count += 1
            self.emitted.append((direction, text))
        self._pending.append(
            _Pending(self._now() + delay, self._order, direction, text, event, detail, stamp_offset)
        )

    def emit(
        self, direction: str, text: str, delay: float = 0.0, stamp_offset: float = 0.0
    ) -> None:
        self._push(direction, text, delay, stamp_offset=stamp_offset)

    def calls(self, action: str, direction: str = "to_csms") -> int:
        """How many CALLs of ``action`` were emitted in ``direction`` (log lag ignored)."""
        n = 0
        for d, text in self.emitted:
            if d != direction:
                continue
            msg = json.loads(text) if text.startswith("[") else None
            if isinstance(msg, list) and len(msg) == 4 and msg[0] == 2 and msg[2] == action:
                n += 1
        return n

    def emit_event(self, event: str, detail: dict) -> None:
        self._push("event", "", 0.0, event, detail)

    def visible(self, after_seq: int) -> list[Frame]:
        """Materialise everything whose time (plus the log lag) has come; return new frames."""
        self.poll_commands()
        now = self._now()
        lag = self.behavior.log_lag_s
        ready = sorted(
            (p for p in self._pending if p.due + lag <= now), key=lambda p: (p.due, p.order)
        )
        self._pending = [p for p in self._pending if p.due + lag > now]
        for p in ready:
            self._frames.append(
                Frame(
                    len(self._frames) + 1,
                    p.due + p.stamp_offset,
                    p.direction,
                    p.text,
                    p.event,
                    p.detail,
                )
            )
        return [f for f in self._frames if f.seq > after_seq]

    # -- connection -----------------------------------------------------------------

    def _connected_detail(self) -> dict:
        url = self.spec.csms_url.rstrip("/") + "/" + self.spec.cp_id
        sub = f"ocpp{self.spec.ocpp}"
        detail = {"url": url, "subprotocol": sub}
        if self.behavior.leak_secrets:
            if self.spec.password and "://" in url:
                scheme, rest = url.split("://", 1)
                detail["url"] = f"{scheme}://{self.spec.cp_id}:{self.spec.password}@{rest}"
            detail["authorization"] = f"Bearer {os.environ.get('SIMITNOW_API_KEY', '')}"
        return detail

    def connect(self) -> None:
        self.connected = True
        self.emit_event("connected", self._connected_detail())

    def close(self, code: int, reason: str) -> None:
        if self.connected:
            self.connected = False
            self.emit_event("closed", {"code": code, "reason": reason})

    # -- CSMS side ------------------------------------------------------------------

    def default_reply(self, action: str, payload: dict) -> dict | None:
        """The CSMS answer to a station call; ``None`` means the action is unknown."""
        b = self.behavior
        v = self.version
        if action not in _KNOWN_STATION_ACTIONS[v]:
            return None
        if action == "BootNotification":
            self._boots += 1
            status = "Pending" if self._boots <= b.boot_pending_times else b.boot_status
            interval = 10 if status == "Accepted" else b.boot_pending_interval
            return {"currentTime": self._iso(), "interval": interval, "status": status}
        if action == "Heartbeat":
            return (
                {"currentTime": 12345}
                if b.invalid_heartbeat_payload
                else {"currentTime": self._iso()}
            )
        if action == "Authorize":
            token = (
                payload.get("idTag")
                if v == "v16"
                else (payload.get("idToken") or {}).get("idToken")
            )
            if v == "v16":
                return {"idTagInfo": self._tag_info(token)}
            if token == NO_CREDIT_TOKEN:
                return {"idTokenInfo": {"status": "NoCredit", "cacheExpiryDateTime": self._iso()}}
            if (payload.get("idToken") or {}).get("type") == "DirectPayment":
                return {"idTokenInfo": {"status": "Accepted"}}
            return {"idTokenInfo": self._token_info(token)}
        if action == "StartTransaction":
            self.adapter.next_transaction_id += 1
            self.last_transaction_id = self.adapter.next_transaction_id
            info = self._tag_info(payload.get("idTag"))
            return {"transactionId": self.last_transaction_id, "idTagInfo": info}
        if action == "StopTransaction":
            return {"idTagInfo": {"status": "Accepted"}}
        if action == "TransactionEvent":
            info = payload.get("transactionInfo") or {}
            if info.get("transactionId"):
                self.last_transaction_id = info["transactionId"]
            token = (payload.get("idToken") or {}).get("idToken")
            if token is None:
                return {}
            direct = payload["idToken"].get("type") == "DirectPayment"
            answer = {"idTokenInfo": {"status": "Accepted"} if direct else self._token_info(token)}
            if payload.get("eventType") == "Ended":
                # A payment that ends before any energy costs nothing.
                answer["totalCost"] = 0 if direct and "meterValue" not in payload else 2.5
            return answer
        if action == "VatNumberValidation":
            valid = payload["vatNumber"].startswith("VAT-")
            answer = {"vatNumber": payload["vatNumber"], "status": "Rejected"}
            if "evseId" in payload:
                answer["evseId"] = payload["evseId"]
            return {**answer, "status": "Accepted"} if valid else answer
        if action == "DataTransfer":
            return {"status": "UnknownVendorId"}
        if action == "OpenPeriodicEventStream":
            return {"status": "Accepted"}
        if action in ("NotifyEVChargingNeeds", "NotifyEVChargingSchedule"):
            return {"status": "Accepted"}
        return {}

    def _token_status(self, token: str) -> str:
        if token in self.behavior.valid_tokens:
            return "Accepted"
        return self.behavior.refused_tokens.get(token, "Invalid")

    def _token_info(self, token: str) -> dict:
        """The OCPP 2.0.1 idTokenInfo for ``token``."""
        return self._with_group(token, {"status": self._token_status(token)})

    def _with_group(self, token: str, info: dict) -> dict:
        if info["status"] == "Accepted" and token in self.behavior.parents:
            info["groupIdToken"] = {"idToken": self.behavior.parents[token], "type": "Central"}
        return info

    def _tag_info(self, token: str) -> dict:
        """The OCPP 1.6 idTagInfo for ``token``."""
        info = {"status": self._token_status(token)}
        if info["status"] == "Accepted" and token in self.behavior.parents:
            info["parentIdTag"] = self.behavior.parents[token]
        return info

    def _describe(self, text: str) -> str:
        """CallError description; a leaky simulator appends the credentials it holds."""
        if not self.behavior.leak_secrets:
            return text
        secrets = [self.spec.password or "", os.environ.get("SIMITNOW_API_KEY", "")]
        return f"{text} (auth: {' '.join(x for x in secrets if x)})"

    def _unknown_action(self, uid: str) -> None:
        mode = self.behavior.unknown_action_reply
        if mode == "close":
            self.close(1002, "unknown action")
        else:
            code = "InternalError" if mode == "wrong_code" else "NotImplemented"
            text = "" if mode == "empty_description" else self._describe("Action is not known")
            self.emit("from_csms", encode_error(uid, code, text))

    def _malformed(self) -> None:
        mode = self.behavior.malformed_reply
        if mode == "close":
            self.close(1002, "malformed frame")
        elif mode == "none":
            return
        else:
            if mode == "wrong_code":
                code = "InternalError"
            elif mode == "MessageTypeNotSupported":
                code = mode
            else:
                code = "FormationViolation" if self.version == "v16" else "FormatViolation"
            text = self._describe("Message is not a valid OCPP-J frame")
            self.emit("from_csms", encode_error("-1", code, text))

    def next_uid(self) -> str:
        self._uid += 1
        return f"fake-{self._uid:04d}"

    def after_answer(self, action: str, payload: dict) -> None:
        """What the CSMS sends by itself once it has answered a station call: a profile for the
        charging needs of a vehicle, and another one when the vehicle's schedule is above it."""
        if action == "NotifyEVChargingNeeds":
            self.send_vehicle_profile(payload["evseId"])
        if action == "NotifyEVChargingSchedule":
            periods = payload["chargingSchedule"]["chargingSchedulePeriod"]
            if max(p["limit"] for p in periods) > self.vehicle_limit:
                self.send_vehicle_profile(payload["evseId"])

    def send_vehicle_profile(self, evse: int) -> None:
        request = _v201_set_profile("TxProfile", {"evse_id": evse}, self.last_transaction_id)
        periods = request["chargingProfile"]["chargingSchedule"][0]["chargingSchedulePeriod"]
        self.vehicle_limit = periods[0]["limit"]
        self._csms_calls("SetChargingProfile", request)

    def station_call(self, uid: str, action: str, payload: dict, text: str | None = None) -> None:
        """The station sends a CALL; the CSMS answers according to its behaviour."""
        self.emit("to_csms", text or encode_call(uid, action, payload))
        if action == self.behavior.no_reply_to:
            return
        reply = self.reply_for(action, payload)
        if reply is None:
            self._unknown_action(uid)
            return
        if action == "BootNotification" and self.behavior.send_unsolicited_get_configuration:
            self._csms_calls("GetConfiguration" if self.version == "v16" else "GetBaseReport",
                             {} if self.version == "v16" else
                             {"requestId": 1, "reportBase": "FullInventory"})  # fmt: skip
        self.emit(
            "from_csms",
            encode_result(uid, reply),
            self.behavior.reply_delay_s,
            self._stamp_offset(action),
        )
        self.after_answer(action, payload)
        if action == "StopTransaction":
            self.last_transaction_id = None

    def _stamp_offset(self, action: str) -> float:
        late_to = self.behavior.late_reply_to
        return self.behavior.reply_stamp_late_s if late_to in (None, action) else 0.0

    def raw(self, text: str) -> None:
        """The station sends arbitrary text."""
        try:
            msg = json.loads(text)
        except ValueError:
            msg = None
        if isinstance(msg, list) and len(msg) == 4 and msg[0] == 6:
            self.emit("to_csms", text)  # OCPP 2.1 SEND: a correct CSMS does not answer it
            if self.behavior.send_answer == "close":
                self.close(1002, "unexpected SEND")
            elif self.behavior.send_answer == "error":
                self.emit("from_csms", encode_error(msg[1], "NotImplemented", "SEND"))
            return
        if isinstance(msg, list) and msg and msg[0] in (3, 4):
            self.emit("to_csms", text)  # the station answering a CSMS call: no CSMS reply
            if self.behavior.unsolicited_result_reply == "close":
                self.close(1002, "unexpected CallResult")
            return
        is_call = (
            isinstance(msg, list)
            and len(msg) == 4
            and msg[0] == 2
            and isinstance(msg[1], str)
            and isinstance(msg[2], str)
            and isinstance(msg[3], dict)
        )
        if is_call:
            self.station_call(msg[1], msg[2], msg[3], text)
        else:
            self.emit("to_csms", text)
            self._malformed()

    def _csms_calls(self, action: str, payload: dict) -> None:
        """The CSMS calls the station; the station answers (default or ``set_reply``)."""
        self._csms_uid += 1
        uid = f"csms-{self._csms_uid:04d}"
        self.emit("from_csms", encode_call(uid, action, payload))
        reply, error = self.overrides.get(action, (None, None))
        if error is not None:
            self.emit("to_csms", encode_error(uid, error, "set by the test"))
            return
        if reply is None:
            reply = _station_default_reply(self.version, action, payload)
        if reply is None:
            self.emit("to_csms", encode_error(uid, "NotImplemented", "Action is not known"))
            return
        self.emit("to_csms", encode_result(uid, reply))
        if action == "TriggerMessage" and payload.get("requestedMessage") == "StatusNotification":
            self.station_call(self.next_uid(), "StatusNotification", self._status_payload())

    def _status_payload(self) -> dict:
        if self.version == "v16":
            return {
                "connectorId": 1,
                "errorCode": "NoError",
                "status": "Available",
                "timestamp": self._iso(),
            }
        return {
            "timestamp": self._iso(),
            "connectorStatus": "Available",
            "evseId": 1,
            "connectorId": 1,
        }

    def _queue_path(self) -> Path | None:
        if self.adapter.queue_dir is None:
            return None
        return Path(self.adapter.queue_dir) / f"{self.spec.cp_id}.jsonl"

    def _queue_length(self) -> int:
        path = self._queue_path()
        if path is None or not path.exists():
            return 0
        return len(path.read_text().split("\n")[:-1])

    def poll_commands(self) -> None:
        """Pick up CSMS-initiated calls that trigger hooks queued for this station."""
        path = self._queue_path()
        if path is None or not path.exists():
            return
        lines = path.read_text().split("\n")[:-1]  # only complete lines
        new, self._queue_pos = lines[self._queue_pos :], len(lines)
        for line in new:
            if not line.strip() or not self.connected:
                continue
            action, payload = _csms_call(self.version, json.loads(line), self.last_transaction_id)
            self._csms_calls(action, payload)


# --- the adapter ---------------------------------------------------------------------


class FakeAdapter:
    """Implements the ``Adapter`` protocol over in-memory stations."""

    name = "fake"

    def __init__(
        self,
        script: Callable[[FakeStation], Awaitable[None]] | CsmsBehavior | None = None,
        *,
        capabilities: frozenset[str] | set[str] = ALL_CAPABILITIES,
        queue_dir: Path | str | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if script is None:
            script = CsmsBehavior()
        self.behavior = script if isinstance(script, CsmsBehavior) else CsmsBehavior()
        self.script = None if isinstance(script, CsmsBehavior) else script
        self._capabilities = frozenset(capabilities)
        self.queue_dir = queue_dir
        self.clock = clock
        self.stations: dict[str, FakeStation] = {}
        self.opened: list[str] = []  # cp_ids of stations opened, in order
        self.closed: list[str] = []  # handles, in order
        self.open_attempts = 0  # open_station calls, including refused ones
        self.specs: list[StationSpec] = []  # every spec open_station received
        self.open_now: set[str] = set()  # handles currently open
        self.max_open = 0  # the most stations open at the same time
        self.frame_count = 0
        self.next_transaction_id = 1000

    # -- protocol -------------------------------------------------------------------

    def capabilities(self) -> frozenset[str]:
        return self._capabilities

    def _need(self, capability: str) -> None:
        if capability not in self._capabilities:
            raise CapabilityMissing(capability)

    def _station(self, handle: str) -> FakeStation:
        return self.stations[handle]

    def _quota(self) -> None:
        limit = self.behavior.quota_after_frames
        if limit is not None and self.frame_count >= limit:
            raise QuotaExceeded("Daily message quota exceeded.", plans_url=PLANS_URL)

    def calls(self, action: str, direction: str = "to_csms") -> int:
        """CALLs of ``action`` emitted in ``direction`` across all stations."""
        return sum(st.calls(action, direction) for st in self.stations.values())

    def _connected(self, handle: str) -> FakeStation:
        station = self._station(handle)
        if not station.connected:
            raise AdapterSetupError(f"Station {station.spec.cp_id} is not connected.")
        return station

    async def open_station(self, spec: StationSpec) -> str:
        self.open_attempts += 1
        self.specs.append(spec)
        if not self.behavior.reachable:
            raise AdapterSetupError(
                f"The simulator could not reach the CSMS at {spec.csms_url}. "
                "Check that the URL is reachable from the internet."
            )
        self._quota()
        limit = self.behavior.quota_after_stations
        if limit is not None and len(self.opened) >= limit:
            raise QuotaExceeded("Daily message quota exceeded.", plans_url=PLANS_URL)
        handle = f"fake-station-{len(self.opened) + 1}"
        station = FakeStation(self, handle, spec, self.behavior)
        self.stations[handle] = station
        self.opened.append(spec.cp_id)
        self.open_now.add(handle)
        self.max_open = max(self.max_open, len(self.open_now))
        station.connect()
        if self.script is not None:
            await self.script(station)
        return handle

    async def send(self, handle: str, action: str, payload: dict) -> str:
        self._need("send")
        self._quota()
        station = self._connected(handle)
        uid = station.next_uid()
        station.station_call(uid, action, payload)
        return uid

    async def send_raw(self, handle: str, text: str) -> None:
        self._need("send_raw")
        self._quota()
        self._connected(handle).raw(text)

    async def set_reply(
        self, handle: str, action: str, reply: dict | None, call_error: str | None = None
    ) -> None:
        self._need("set_reply")
        station = self._station(handle)
        if reply is None and call_error is None:
            station.overrides.pop(action, None)
        else:
            station.overrides[action] = (reply, call_error)

    async def disconnect(self, handle: str) -> None:
        self._need("disconnect")
        self._station(handle).close(1000, "station disconnected")

    async def reconnect(self, handle: str) -> None:
        self._need("disconnect")
        station = self._station(handle)
        if not station.connected:
            station.connect()

    async def close_station(self, handle: str) -> None:
        station = self._station(handle)
        station.close(1000, "station removed")
        self.open_now.discard(handle)
        self.closed.append(handle)

    async def frames(self, handle: str, after_seq: int) -> list[Frame]:
        self._need("frames")
        return self._station(handle).visible(after_seq)
