"""OCPP-J frame parsing.

The suite never opens an OCPP connection. It only parses the frames a simulator reports and
builds the text of frames that scenarios inject. Message type ids 2 (CALL), 3 (CALLRESULT) and
4 (CALLERROR) are handled; anything else is rejected.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


class FrameError(Exception):
    """The text is not a well-formed OCPP-J frame."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Call:
    uid: str
    action: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class CallResult:
    uid: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class CallError:
    uid: str
    code: str
    description: str
    details: dict[str, Any]


def _is_type_id(value: Any, expected: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value == expected


def parse_frame(text: str) -> Call | CallResult | CallError:
    """Parse one OCPP-J frame, raising :class:`FrameError` when it is malformed."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError) as exc:
        raise FrameError(f"frame is not valid JSON: {exc}") from None
    if not isinstance(data, list) or not data:
        raise FrameError("frame must be a non-empty JSON array")
    type_id = data[0]
    if isinstance(type_id, bool) or not isinstance(type_id, int):
        raise FrameError("message type id must be an integer")
    if type_id not in (2, 3, 4):
        raise FrameError(f"unsupported message type id {type_id}")
    expected_len = {2: 4, 3: 3, 4: 5}[type_id]
    if len(data) != expected_len:
        raise FrameError(f"message type {type_id} needs {expected_len} elements, got {len(data)}")
    uid = data[1]
    if not isinstance(uid, str):
        raise FrameError("message id must be a string")
    if type_id == 2:
        action, payload = data[2], data[3]
        if not isinstance(action, str):
            raise FrameError("CALL action must be a string")
        if not isinstance(payload, dict):
            raise FrameError("CALL payload must be an object")
        return Call(uid, action, payload)
    if type_id == 3:
        if not isinstance(data[2], dict):
            raise FrameError("CALLRESULT payload must be an object")
        return CallResult(uid, data[2])
    code, description, details = data[2], data[3], data[4]
    if not isinstance(code, str):
        raise FrameError("CALLERROR error code must be a string")
    if not isinstance(description, str):
        raise FrameError("CALLERROR error description must be a string")
    if not isinstance(details, dict):
        raise FrameError("CALLERROR error details must be an object")
    return CallError(uid, code, description, details)


def encode_call(uid: str, action: str, payload: dict[str, Any]) -> str:
    """Build the text of a CALL frame."""
    return json.dumps([2, uid, action, payload], separators=(",", ":"))
