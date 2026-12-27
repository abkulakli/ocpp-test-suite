"""The executor's view of a station's frame log.

``FrameLog`` pulls new frames from the adapter, parses every frame once, checks it against the
message schemas and keeps the bookkeeping the step logic needs: which request a reply answers
(by message id), the calls the CSMS made, and connection closes nobody asked for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ocpp_test_suite.adapters import Adapter, Frame
from ocpp_test_suite.frames import Call, CallError, CallResult, FrameError, Send, parse_frame
from ocpp_test_suite.schemas import known_actions, validate


def close_text(frame: Frame) -> str:
    detail = frame.detail or {}
    reason = f": {detail['reason']}" if detail.get("reason") else ""
    return f"code {detail.get('code', '?')}{reason}"


@dataclass
class FrameLog:
    adapter: Adapter
    handle: str
    ocpp: str
    lenient: bool
    frames: list[Frame] = field(default_factory=list)
    #: ``(level, message)`` with level ``fail`` or ``warn``, in the order they were found.
    problems: list[tuple[str, str]] = field(default_factory=list)
    cursor: int = 0
    #: uid -> (action, timestamp) of the station's own calls.
    sent: dict[str, tuple[str, float]] = field(default_factory=dict)
    #: uid -> sequence number of the station's own call in the log.
    sent_seq: dict[str, int] = field(default_factory=dict)
    #: uid -> action of the calls the CSMS made.
    csms_calls: dict[str, str] = field(default_factory=dict)
    #: uid -> the CSMS's answer to a station call.
    replies: dict[str, tuple[Frame, CallResult | CallError]] = field(default_factory=dict)
    #: Calls the CSMS made and no ``await`` step has taken yet.
    inbound: list[tuple[Frame, Call]] = field(default_factory=list)
    #: Every CallError from the CSMS, whatever its uid.
    errors: list[tuple[Frame, CallError]] = field(default_factory=list)
    #: ``closed`` events that no step expected.
    stray_closes: list[Frame] = field(default_factory=list)
    #: Closes a ``disconnect`` step has announced and that have not shown up yet.
    close_credit: int = 0

    async def pull(self) -> None:
        for frame in await self.adapter.frames(self.handle, self.cursor):
            self.cursor = max(self.cursor, frame.seq)
            self.frames.append(frame)
            self._process(frame)

    def problem(self, level: str, message: str) -> None:
        self.problems.append((level, message))

    def flag_stray_closes(self) -> None:
        for frame in self.stray_closes:
            self.problem("fail", f"the connection closed unexpectedly ({close_text(frame)})")
        self.stray_closes.clear()

    def has_failure(self) -> bool:
        return any(level == "fail" for level, _ in self.problems)

    def _check_schema(
        self,
        action: str,
        kind: Literal["request", "response"],
        frame: Frame,
        body: dict,
        origin: str = "",
    ) -> None:
        if action not in known_actions(self.ocpp):
            return  # an extension action, or a deliberate negative test
        errors = validate(self.ocpp, action, kind, body)
        if errors:
            self.problem(
                "warn" if self.lenient else "fail",
                f"{origin}{action} {kind} (frame {frame.seq}) failed schema validation: "
                + "; ".join(errors),
            )

    def _process(self, frame: Frame) -> None:
        if frame.direction == "event":
            if frame.event == "closed":
                if self.close_credit > 0:
                    self.close_credit -= 1
                else:
                    self.stray_closes.append(frame)
            return
        try:
            message = parse_frame(frame.text, self.ocpp)
        except FrameError as exc:
            if frame.direction == "from_csms":
                self.problem("fail", f"the CSMS sent a malformed frame ({exc.reason})")
            return  # a malformed frame from the station is one the scenario injected
        from_station = frame.direction == "to_csms"
        if isinstance(message, Call):
            if from_station:
                self.sent[message.uid] = (message.action, frame.at)
                self.sent_seq[message.uid] = frame.seq
            else:
                self.csms_calls[message.uid] = message.action
                self.inbound.append((frame, message))
            self._check_schema(message.action, "request", frame, message.payload)
        elif isinstance(message, CallResult):
            origin = ""
            if from_station:
                action = self.csms_calls.get(message.uid)
                origin = "station reply (simulator): "
            else:
                action = (self.sent.get(message.uid) or (None, 0.0))[0]
                self.replies[message.uid] = (frame, message)
            if action is not None:
                self._check_schema(action, "response", frame, message.payload, origin)
        elif isinstance(message, Send):
            return  # nothing is answered, and a SEND action has no request schema of its own
        elif not from_station:
            self.replies[message.uid] = (frame, message)
            self.errors.append((frame, message))
