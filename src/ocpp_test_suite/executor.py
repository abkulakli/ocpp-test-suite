"""Run one scenario over an adapter and judge it from the adapter's frame log.

The executor never opens an OCPP connection. It tells the adapter what to do (send, set a
reply, disconnect) and then reads the frame log: every check, schema validation included,
runs on that log, so the verdict is the same for every simulator.

Timing rules:

* A reply is matched to its request by message id. Frames in between (calls the CSMS makes
  on its own) are checked against the schemas but never confuse the matching.
* "Late" is decided from the reply's own timestamp against the step's deadline (the request's
  timestamp plus the time limit), not from when a poll noticed the frame. The log may trail
  the traffic, so polling continues for ``Timing.grace`` seconds past the deadline.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from ocpp_test_suite._framelog import FrameLog, close_text
from ocpp_test_suite._hooks import HookOutcome, run_hook
from ocpp_test_suite._matching import mismatch
from ocpp_test_suite.adapters import (
    Adapter,
    CapabilityMissing,
    Frame,
    SetupError,
    StationSpec,
)
from ocpp_test_suite.frames import CallError
from ocpp_test_suite.model import (
    Await,
    Capture,
    Disconnect,
    Reconnect,
    Scenario,
    Send,
    SendRaw,
    SetReply,
    Sleep,
    Trigger,
)
from ocpp_test_suite.profile import Profile
from ocpp_test_suite.templating import UnresolvedTemplate, jsonpath_get, render

Status = Literal["pass", "fail", "warn", "skipped"]

BOOT_MAX_RESENDS = 3


@dataclass(frozen=True)
class Timing:
    """Knobs that make the executor fast in tests; the defaults are the production values."""

    poll_interval: float = 0.2
    #: How long past a deadline the log is still polled, to tolerate a lagging frame log.
    grace: float = 2.0
    #: Bounds for the wait between a Pending BootNotification answer and the resend.
    boot_interval_bounds: tuple[float, float] = (1.0, 30.0)


class BootNotAccepted(SetupError):
    """The CSMS did not accept the station; nothing else can run, so the whole run stops."""


@dataclass(frozen=True)
class ScenarioResult:
    scenario_id: str
    title: str
    status: Status
    reason: str
    spec_refs: tuple[str, ...]
    frames: list[Frame]
    duration_s: float
    #: The profile keys that were missing, when that is why the scenario was skipped.
    needs: tuple[str, ...] = ()


class _StepFailed(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class _ConnectionEnded(Exception):
    """The CSMS closed the connection and the scenario accepts that as a warning.

    The remaining steps cannot run on a closed connection, so the scenario stops here with
    the warning that was already recorded.
    """


def _seconds(value: float) -> str:
    return f"{value:g}s"


def _clamp(value: float, bounds: tuple[float, float]) -> float:
    return max(bounds[0], min(bounds[1], value))


@dataclass
class _Run:
    """The state of one scenario run on one station."""

    adapter: Adapter
    handle: str
    spec: StationSpec
    profile: Profile
    log: FrameLog
    timing: Timing
    ctx: dict[str, Any] = field(default_factory=dict)
    #: The payload of the last reply (or awaited call), which ``capture`` reads.
    last: dict | None = None
    hooks: list[asyncio.Task[HookOutcome]] = field(default_factory=list)
    #: Frame-log position when the latest trigger step started. An ``await`` after a trigger
    #: only takes CSMS calls that arrived later, so the CSMS's own earlier calls (after boot,
    #: say) cannot stand in for the one the hook is meant to cause.
    trigger_mark: int | None = None
    #: Frame-log position when the latest ``send`` or ``send_raw`` began, for ``after_send``. A
    #: boot that is sent again keeps the position of its first attempt.
    send_mark: int | None = None
    #: Message id of that first attempt. The station's own frame in the log is a better position
    #: than ``send_mark``: a lagging log can show an earlier call of the CSMS only after the
    #: send has begun. ``None`` after a ``send_raw``.
    send_uid: str | None = None

    def render(self, value: Any) -> Any:
        try:
            names = {
                **self.profile.context(),
                "cp_id": self.spec.cp_id,
                "cp": {"id": self.spec.cp_id},
                **self.ctx,
            }
            return render(value, names)
        except UnresolvedTemplate as exc:
            raise _StepFailed(f"unresolved placeholder '{exc.name}' in the scenario") from None

    @staticmethod
    def _hook_problem(task: asyncio.Task[HookOutcome]) -> str | None:
        """Why a finished hook task counts as a failure, or ``None`` when it succeeded."""
        if task.cancelled():
            return None
        error = task.exception()
        if error is not None:
            name = task.get_name()
            return f'trigger hook "{name}" failed unexpectedly: {type(error).__name__}: {error}'
        outcome = task.result()
        return outcome.message if outcome.failed else None

    def check_hooks(self) -> None:
        for task in self.hooks:
            problem = self._hook_problem(task) if task.done() else None
            if problem:
                raise _StepFailed(problem)

    async def finish_hooks(self) -> None:
        if self.hooks:
            await asyncio.wait(self.hooks)
        self.check_hooks()

    async def cancel_hooks(self) -> None:
        for task in self.hooks:
            task.cancel()
        await asyncio.gather(*self.hooks, return_exceptions=True)

    async def wait_for(self, found, seconds: float):
        """Poll the log until ``found()`` returns something truthy or ``seconds`` pass."""
        end = time.monotonic() + seconds
        while True:
            await self.log.pull()
            self.check_hooks()
            hit = found()
            if hit:
                return hit
            if time.monotonic() >= end:
                return None
            await asyncio.sleep(self.timing.poll_interval)

    # -- steps ------------------------------------------------------------------------

    async def step(self, step) -> None:
        if isinstance(step, Send):
            try:
                await self.send(step)
            except _StepFailed as exc:
                if not step.setup:
                    raise
                raise SetupError(
                    f"Setup step {step.action} failed for station {self.spec.cp_id}: {exc.message}"
                ) from None
        elif isinstance(step, SendRaw):
            await self.send_raw(step)
        elif isinstance(step, SetReply):
            reply = self.render(step.reply) if step.reply is not None else None
            await self.adapter.set_reply(self.handle, step.action, reply, step.call_error)
        elif isinstance(step, Await):
            await self.await_call(step)
        elif isinstance(step, Capture):
            self.capture(step)
        elif isinstance(step, Sleep):
            await asyncio.sleep(step.seconds)
        elif isinstance(step, Disconnect):
            await self.adapter.disconnect(self.handle)
            self.log.close_credit += 1
        elif isinstance(step, Reconnect):
            await self.adapter.reconnect(self.handle)
        elif isinstance(step, Trigger):
            self.trigger(step)
        await self.log.pull()

    def trigger(self, step: Trigger) -> None:
        self.trigger_mark = self.log.cursor
        env = {
            "OCPP_CP_ID": self.spec.cp_id,
            "OCPP_EVSE_ID": str(self.profile.evse_id),
            "OCPP_CONNECTOR_ID": str(self.profile.connector_id),
            "OCPP_ID_TOKEN": self.profile.id_tokens.get("valid", ""),
            "OCPP_TRANSACTION_ID": str(self.ctx.get("transaction_id", "")),
            "OCPP_RESERVATION_ID": str(self.ctx.get("reservation_id", "")),
            "OCPP_CHARGING_PROFILE_ID": str(self.ctx.get("charging_profile_id", "")),
            "OCPP_DISPLAY_MESSAGE_ID": str(self.ctx.get("display_message_id", "")),
            "OCPP_MONITOR_ID": str(self.ctx.get("monitor_id", "")),
            "OCPP_TARIFF_ID": str(self.ctx.get("tariff_id", "")),
        }
        coroutine = run_hook(
            step.hook, self.profile.hooks[step.hook], env, self.profile.hooks_timeout
        )
        self.hooks.append(asyncio.ensure_future(coroutine))
        self.hooks[-1].set_name(step.hook)

    def capture(self, step: Capture) -> None:
        for name, path in step.values.items():
            if path.lstrip().startswith("{{"):
                # A placeholder is rendered once and kept, so a value that is fresh on every
                # use (``{{uuid}}``) stays the same in every later step.
                self.ctx[name] = self.render(path)
                continue
            if self.last is None:
                raise _StepFailed("capture has nothing to read: no reply or call came before it")
            try:
                self.ctx[name] = jsonpath_get(self.last, path)
            except ValueError as exc:
                raise _StepFailed(f"capture '{name}': invalid JSONPath: {exc}") from None
            except KeyError as exc:
                raise _StepFailed(f"capture '{name}': {exc.args[0]}") from None

    async def await_call(self, step: Await) -> None:
        match = self.render(step.match) if step.match is not None else None

        def candidates():
            # Read on every poll: the station's own frame may only now be in the log.
            sent = self.log.sent_seq.get(self.send_uid, self.send_mark)
            marks = [self.trigger_mark, sent if step.after_send else None]
            mark = max((m for m in marks if m is not None), default=None)
            return [
                (index, call)
                for index, (frame, call) in enumerate(self.log.inbound)
                if call.action == step.action and (mark is None or frame.seq > mark)
            ]

        def found():
            # The first call of this action that fits; other calls stay for later steps.
            for index, call in candidates():
                if match is None or mismatch(match, call.payload) is None:
                    return index + 1  # truthy even for index 0

        taken = await self.wait_for(found, step.within + self.timing.grace)
        if taken is None:
            calls = [call for _, call in candidates()]
            if not calls:
                since = " after the last send or trigger" if step.after_send else ""
                raise _StepFailed(
                    f"the CSMS did not call {step.action}{since} within {_seconds(step.within)}"
                )
            raise _StepFailed(
                f"{len(calls)} call(s) of {step.action} arrived, none matched: "
                f"{mismatch(match, calls[0].payload)}"
            )
        self.last = self.log.inbound.pop(taken - 1)[1].payload

    async def send(self, step: Send) -> None:
        """Send; a boot that is answered Pending is sent again when the step asks for it.

        A setup boot does so by itself and ends the run when the station is not accepted. A
        later boot with ``resend_while_pending`` does the same and only fails its scenario.
        """
        setup_boot = step.setup and step.action == "BootNotification"
        later_boot = step.resend_while_pending and not setup_boot
        expected = self.profile.expected_boot_status
        resends = 0
        self.send_mark = None  # set by the first attempt, kept by the resends
        while True:
            # A Pending that will be followed by a resend is not the answer to judge yet.
            hold = later_boot and expected != "Pending" and resends < BOOT_MAX_RESENDS
            try:
                reply = await self.send_once(step, hold_pending=hold)
            except _StepFailed as exc:
                if not resends:
                    raise
                raise _StepFailed(f"{exc.message} (after {resends} resend(s))") from None
            if not (setup_boot or later_boot):
                return
            if later_boot and reply is None:
                return  # already judged: an expected CallError, or a tolerated close
            status = reply.get("status") if reply is not None else None
            if status == expected:
                return
            if reply is None or status != "Pending" or resends >= BOOT_MAX_RESENDS:
                message = self._boot_message(status, resends)
                if setup_boot:
                    raise BootNotAccepted(message)
                raise _StepFailed(message)
            interval = reply.get("interval")
            wait = interval if isinstance(interval, int | float) else 0
            await asyncio.sleep(_clamp(wait, self.timing.boot_interval_bounds))
            resends += 1

    def _boot_message(self, status: Any, resends: int) -> str:
        again = f" after {resends} resend(s)" if resends else ""
        got = (
            f"its BootNotification status is {status}{again}"
            if status is not None
            else "it sent no BootNotificationResponse (a CallError, or the connection closed)"
        )
        return (
            f"The CSMS did not accept station {self.spec.cp_id}: {got}, "
            f"expected_boot_status is {self.profile.expected_boot_status}. "
            "Check that the station id exists in your CSMS and that the credentials and "
            "security profile match, or set expected_boot_status in ocpp-test.yaml."
        )

    async def send_once(self, step: Send, *, hold_pending: bool = False) -> dict | None:
        """Send once and judge the answer. Returns the reply payload, or ``None`` when the
        answer was not a CallResult (an expected CallError, or a tolerated close). With
        ``hold_pending`` a Pending status is returned without being matched."""
        payload = self.render(step.payload)
        match = step.expect.match
        expect = replace(step.expect, match=self.render(match) if match is not None else None)
        self.last = None  # a later capture must not read an older reply
        limit = expect.within if expect.within is not None else self.profile.default_timeout
        await self.log.pull()
        mark = self.log.cursor
        first_attempt = self.send_mark is None
        if first_attempt:
            self.send_mark = mark
        started = time.time()
        uid = await self.adapter.send(self.handle, step.action, payload)
        if first_attempt:
            self.send_uid = uid

        def answered():
            return self.log.replies.get(uid) or next(
                (("closed", f) for f in self.log.stray_closes if f.seq > mark), None
            )

        hit = await self.wait_for(answered, limit + self.timing.grace)
        if hit is None:
            raise _StepFailed(f"no response to {step.action} within {_seconds(limit)}")
        if hit[0] == "closed":
            self.log.stray_closes.remove(hit[1])
            text = f"the CSMS closed the connection ({close_text(hit[1])}) instead of "
            text += f"answering {step.action}"
            if expect.close_is_warn:
                self.log.problem("warn", text)
                return None
            raise _StepFailed(text)
        frame, message = hit
        deadline = self.log.sent.get(uid, (step.action, started))[1] + limit
        if frame.at > deadline:
            late_ms = round((frame.at - deadline) * 1000)
            raise _StepFailed(
                f"{step.action} was answered late by {late_ms} ms (limit {_seconds(limit)})"
            )
        if isinstance(message, CallError):
            if expect.call_error is None:
                raise _StepFailed(
                    f"{step.action} was answered with CallError {message.code}"
                    + (f": {message.description}" if message.description else "")
                )
            if message.code not in expect.call_error:
                raise _StepFailed(
                    f"{step.action} was answered with CallError {message.code}, "
                    f"expected one of {', '.join(expect.call_error)}"
                )
            return None
        if expect.call_error is not None:
            raise _StepFailed(
                f"{step.action} was answered with a CallResult, "
                f"expected a CallError ({', '.join(expect.call_error)})"
            )
        self.last = message.payload
        if hold_pending and message.payload.get("status") == "Pending":
            return message.payload
        problem = mismatch(expect.match, message.payload) if expect.match is not None else None
        if problem:
            raise _StepFailed(f"{step.action} response did not match: {problem}")
        return message.payload

    async def send_raw(self, step: SendRaw) -> None:
        text = self.render(step.text)
        expect = step.expect
        limit = expect.within if expect.within is not None else self.profile.default_timeout
        await self.log.pull()
        mark = self.send_mark = self.log.cursor
        self.send_uid = None
        await self.adapter.send_raw(self.handle, text)

        def answered():
            for frame, error in self.log.errors:
                if frame.seq > mark:
                    return frame, error
            return next((("closed", f) for f in self.log.stray_closes if f.seq > mark), None)

        hit = await self.wait_for(answered, limit + self.timing.grace)
        if hit is None:
            if expect.no_answer_is_ok:
                return
            text = f"the CSMS did not answer the raw frame within {_seconds(limit)}"
            if not expect.no_answer_is_warn:
                raise _StepFailed(text)
            self.log.problem("warn", text)
            return
        if hit[0] == "closed":
            self.log.stray_closes.remove(hit[1])
            text = f"the CSMS closed the connection ({close_text(hit[1])}) on the raw frame"
            if expect.close_is_warn:
                self.log.problem("warn", text)
                raise _ConnectionEnded  # nothing more can be sent on a closed connection
            raise _StepFailed(text)
        error = hit[1]
        if expect.call_error is not None and error.code not in expect.call_error:
            raise _StepFailed(
                f"the raw frame was answered with CallError {error.code}, "
                f"expected one of {', '.join(expect.call_error)}"
            )


def _unmet_requirements(s: Scenario, profile: Profile) -> list[str]:
    implied = [f"hooks.{st.hook}" for st in s.steps if isinstance(st, Trigger)]
    wanted = list(dict.fromkeys([*s.requires, *implied]))
    return [key for key in wanted if not profile.has(key)]


def _skipped(
    s: Scenario, reason: str, started: float, needs: tuple[str, ...] = ()
) -> ScenarioResult:
    return ScenarioResult(
        s.id, s.title, "skipped", reason, s.spec_refs, [], time.monotonic() - started, needs
    )


def _verdict(problems: list[tuple[str, str]]) -> tuple[Status, str]:
    failures = [m for level, m in problems if level == "fail"]
    if failures:
        return "fail", "; ".join(failures)
    warnings = [m for level, m in problems if level == "warn"]
    if warnings:
        return "warn", "; ".join(warnings)
    return "pass", ""


async def run_scenario(
    s: Scenario,
    adapter: Adapter,
    spec: StationSpec,
    profile: Profile,
    lenient: bool = False,
    *,
    timing: Timing = Timing(),  # noqa: B008 - frozen dataclass
) -> ScenarioResult:
    """Run ``s`` on a fresh station and return its verdict.

    ``SetupError`` subclasses (a failed setup step, :class:`BootNotAccepted`, and whatever the
    adapter raises, quota included) propagate: the caller decides what an aborted run means.
    The station is always closed again.
    """
    started = time.monotonic()
    unmet = _unmet_requirements(s, profile)
    if unmet:
        reason = f"needs {', '.join(unmet)} in ocpp-test.yaml"
        return _skipped(s, reason, started, tuple(unmet))
    missing = sorted(s.needs - adapter.capabilities())
    if missing:
        return _skipped(s, f"not supported by {adapter.name}: {', '.join(missing)}", started)

    handle = await adapter.open_station(spec)
    log = FrameLog(adapter, handle, spec.ocpp, lenient)
    run = _Run(adapter, handle, spec, profile, log, timing)
    try:
        try:
            for step in s.steps:
                await run.step(step)
                log.flag_stray_closes()
                if log.has_failure():
                    break
            else:
                await run.finish_hooks()
                await log.pull()
                log.flag_stray_closes()
        except _ConnectionEnded:
            await log.pull()  # the warning is already recorded; the rest cannot run
        except _StepFailed as exc:
            log.problem("fail", exc.message)
            await log.pull()  # keep the frames that arrived since, as evidence
        except CapabilityMissing as exc:
            return _skipped(s, f"not supported by {adapter.name}: {exc.capability}", started)
        status, reason = _verdict(log.problems)
        return ScenarioResult(
            s.id, s.title, status, reason, s.spec_refs, log.frames, time.monotonic() - started
        )
    finally:
        await run.cancel_hooks()
        with contextlib.suppress(Exception):  # cleanup must not mask the verdict
            await adapter.close_station(handle)
