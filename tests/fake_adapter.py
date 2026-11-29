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

import json
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ocpp_test_suite.adapters import (
    ALL_CAPABILITIES,
    AdapterSetupError,
    CapabilityMissing,
    Frame,
    QuotaExceeded,
    StationSpec,
)

PLANS_URL = "https://plans.example.test/pricing"
DEFAULT_VALID_TOKENS = ("VALID-TOKEN-1",)


@dataclass
class CsmsBehavior:
    """Switches that make the fake CSMS correct (defaults) or deliberately broken."""

    boot_status: str = "Accepted"
    #: The first N BootNotification calls answer Pending, later ones use ``boot_status``.
    boot_pending_times: int = 0
    #: "NotImplemented" (correct), "close" (CSMS closes the socket), "wrong_code".
    unknown_action_reply: str = "NotImplemented"
    #: "FormatViolation" (the version's correct code), "close", "none" (silence).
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
    #: Raise QuotaExceeded once this many frames were recorded by the adapter.
    quota_after_frames: int | None = None
    #: False: open_station fails as if the simulator could not reach the CSMS.
    reachable: bool = True
    #: Tokens the CSMS accepts; every other token is answered Invalid.
    valid_tokens: tuple[str, ...] = DEFAULT_VALID_TOKENS
    #: Echo credentials into the frame log the way a careless simulator might
    #: (password in the connection URL, API key in an authorization detail).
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
_VARIABLE = {"name": "HeartbeatInterval"}

#: Station-initiated actions the fake CSMS knows, per OCPP version key.
_KNOWN_STATION_ACTIONS = {
    "v16": {
        "BootNotification", "Heartbeat", "StatusNotification", "Authorize", "StartTransaction",
        "StopTransaction", "MeterValues", "DataTransfer", "FirmwareStatusNotification",
        "DiagnosticsStatusNotification",
    },
    "v201": {
        "BootNotification", "Heartbeat", "StatusNotification", "Authorize", "TransactionEvent",
        "MeterValues", "DataTransfer", "NotifyReport", "FirmwareStatusNotification",
        "LogStatusNotification", "SecurityEventNotification", "NotifyEvent",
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
        }
    else:
        table = {
            "RequestStartTransaction": {"status": "Accepted"},
            "RequestStopTransaction": {"status": "Accepted"},
            "Reset": {"status": "Accepted"},
            "GetBaseReport": {"status": "Accepted"},
            "TriggerMessage": {"status": "Accepted"},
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


def _csms_call(version: str, cmd: dict, last_tx) -> tuple[str, dict]:
    """Build the CSMS-initiated call for one hook command line."""
    action = cmd["action"]
    param = cmd.get("param") or ""
    token = cmd.get("id_token") or DEFAULT_VALID_TOKENS[0]
    connector = int(cmd.get("connector_id") or 1)
    evse = int(cmd.get("evse_id") or 1)
    tx = cmd.get("transaction_id") or last_tx
    if version == "v16":
        payloads = {
            "RemoteStartTransaction": {"idTag": token, "connectorId": connector},
            "RemoteStopTransaction": {"transactionId": int(tx or 1001)},
            "Reset": {"type": param or "Soft"},
            "GetConfiguration": {},
            "ChangeConfiguration": {"key": "HeartbeatInterval", "value": "30"},
            "TriggerMessage": {
                "requestedMessage": param or "StatusNotification",
                "connectorId": connector,
            },
        }
    else:
        payloads = {
            "RequestStartTransaction": {
                "idToken": {"idToken": token, "type": "ISO14443"},
                "remoteStartId": 1,
                "evseId": evse,
            },
            "RequestStopTransaction": {"transactionId": str(tx or "tx-unknown")},
            "Reset": {"type": param or "OnIdle"},
            "GetVariables": {"getVariableData": [{"component": _COMPONENT, "variable": _VARIABLE}]},
            "SetVariables": {
                "setVariableData": [
                    {"attributeValue": "30", "component": _COMPONENT, "variable": _VARIABLE}
                ]
            },
            "TriggerMessage": {
                "requestedMessage": param or "StatusNotification",
                "evse": {"id": evse, "connectorId": connector},
            },
        }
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


class FakeStation:
    """One simulated station: its frame log and the CSMS behind it."""

    def __init__(
        self, adapter: FakeAdapter, handle: str, spec: StationSpec, behavior: CsmsBehavior
    ):
        self.adapter = adapter
        self.handle = handle
        self.spec = spec
        self.behavior = behavior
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
        self._queue_pos = 0
        self.last_transaction_id: int | str | None = None

    # -- time and log ---------------------------------------------------------------

    def _now(self) -> float:
        return self.adapter.clock()

    def _iso(self) -> str:
        stamp = datetime.fromtimestamp(self._now(), tz=UTC)
        return stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def _push(self, direction: str, text: str, delay: float = 0.0, event=None, detail=None) -> None:
        self._order += 1
        if direction != "event":
            self.adapter.frame_count += 1
        self._pending.append(
            _Pending(self._now() + delay, self._order, direction, text, event, detail)
        )

    def emit(self, direction: str, text: str, delay: float = 0.0) -> None:
        self._push(direction, text, delay)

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
                Frame(len(self._frames) + 1, p.due, p.direction, p.text, p.event, p.detail)
            )
        return [f for f in self._frames if f.seq > after_seq]

    # -- connection -----------------------------------------------------------------

    def _connected_detail(self) -> dict:
        url = self.spec.csms_url.rstrip("/") + "/" + self.spec.cp_id
        sub = "ocpp1.6" if self.version == "v16" else "ocpp2.0.1"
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
            interval = 10 if status == "Accepted" else 1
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
            status = "Accepted" if token in b.valid_tokens else "Invalid"
            return {"idTagInfo" if v == "v16" else "idTokenInfo": {"status": status}}
        if action == "StartTransaction":
            self.adapter.next_transaction_id += 1
            self.last_transaction_id = self.adapter.next_transaction_id
            status = "Accepted" if payload.get("idTag") in b.valid_tokens else "Invalid"
            return {"transactionId": self.last_transaction_id, "idTagInfo": {"status": status}}
        if action == "StopTransaction":
            return {"idTagInfo": {"status": "Accepted"}}
        if action == "TransactionEvent":
            info = payload.get("transactionInfo") or {}
            if info.get("transactionId"):
                self.last_transaction_id = info["transactionId"]
            token = (payload.get("idToken") or {}).get("idToken")
            if token is not None:
                status = "Accepted" if token in b.valid_tokens else "Invalid"
                return {"idTokenInfo": {"status": status}}
            return {}
        if action == "DataTransfer":
            return {"status": "UnknownVendorId"}
        return {}

    def _unknown_action(self, uid: str) -> None:
        mode = self.behavior.unknown_action_reply
        if mode == "close":
            self.close(1002, "unknown action")
        else:
            code = "NotImplemented" if mode == "NotImplemented" else "InternalError"
            self.emit("from_csms", encode_error(uid, code, "Action is not known"))

    def _malformed(self) -> None:
        mode = self.behavior.malformed_reply
        if mode == "close":
            self.close(1002, "malformed frame")
        elif mode == "none":
            return
        else:
            code = "FormationViolation" if self.version == "v16" else "FormatViolation"
            self.emit("from_csms", encode_error("-1", code, "Message is not a valid OCPP-J frame"))

    def next_uid(self) -> str:
        self._uid += 1
        return f"fake-{self._uid:04d}"

    def station_call(self, uid: str, action: str, payload: dict, text: str | None = None) -> None:
        """The station sends a CALL; the CSMS answers according to its behaviour."""
        self.emit("to_csms", text or encode_call(uid, action, payload))
        reply = self.reply_for(action, payload)
        if reply is None:
            self._unknown_action(uid)
            return
        if action == "BootNotification" and self.behavior.send_unsolicited_get_configuration:
            self._csms_calls("GetConfiguration" if self.version == "v16" else "GetBaseReport",
                             {} if self.version == "v16" else
                             {"requestId": 1, "reportBase": "FullInventory"})  # fmt: skip
        self.emit("from_csms", encode_result(uid, reply), self.behavior.reply_delay_s)
        if action == "StopTransaction":
            self.last_transaction_id = None

    def raw(self, text: str) -> None:
        """The station sends arbitrary text."""
        try:
            msg = json.loads(text)
        except ValueError:
            msg = None
        if isinstance(msg, list) and msg and msg[0] in (3, 4):
            self.emit("to_csms", text)  # the station answering a CSMS call: no CSMS reply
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

    def poll_commands(self) -> None:
        """Pick up CSMS-initiated calls that trigger hooks queued for this station."""
        queue = self.adapter.queue_dir
        if queue is None:
            return
        path = Path(queue) / f"{self.spec.cp_id}.jsonl"
        if not path.exists():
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
        self.opened: list[str] = []  # cp_ids, in order
        self.closed: list[str] = []  # handles, in order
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

    def _connected(self, handle: str) -> FakeStation:
        station = self._station(handle)
        if not station.connected:
            raise AdapterSetupError(f"Station {station.spec.cp_id} is not connected.")
        return station

    async def open_station(self, spec: StationSpec) -> str:
        if not self.behavior.reachable:
            raise AdapterSetupError(
                f"The simulator could not reach the CSMS at {spec.csms_url}. "
                "Check that the URL is reachable from the internet."
            )
        self._quota()
        handle = f"fake-station-{len(self.opened) + 1}"
        station = FakeStation(self, handle, spec, self.behavior)
        self.stations[handle] = station
        self.opened.append(spec.cp_id)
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
        self.closed.append(handle)

    async def frames(self, handle: str, after_seq: int) -> list[Frame]:
        self._need("frames")
        return self._station(handle).visible(after_seq)
