"""The adapter contract: how the suite drives an external charge-point simulator.

The suite never opens an OCPP connection itself. Everything that touches the wire goes
through an object implementing :class:`Adapter`. Adapters are discovered through the
``ocpp_test_suite.adapters`` entry-point group, so a third party can ship one as its own
package.

Checks run on the frame log an adapter returns from :meth:`Adapter.frames`, so validation
is identical for every simulator.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib.metadata import entry_points
from typing import Literal, Protocol, runtime_checkable

ENTRY_POINT_GROUP = "ocpp_test_suite.adapters"

#: Every capability an adapter may declare. A scenario step that needs one the adapter
#: lacks is reported as ``skipped``, never as a failure.
ALL_CAPABILITIES = frozenset({"send", "send_raw", "set_reply", "disconnect", "frames"})


@dataclass(frozen=True)
class Frame:
    """One entry of a station's frame log.

    ``direction`` is ``to_csms`` for frames the station sent, ``from_csms`` for frames the
    CSMS sent, and ``event`` for connection events (``text`` is then empty). ``event`` is
    ``"connected"`` (``detail`` has ``url`` and ``subprotocol``) or ``"closed"`` (``detail``
    has ``code`` and ``reason``). ``seq`` increases by one per frame within a station;
    ``at`` is a Unix timestamp in seconds.
    """

    seq: int
    at: float
    direction: Literal["to_csms", "from_csms", "event"]
    text: str
    event: str | None = None
    detail: dict | None = None


@dataclass(frozen=True)
class StationSpec:
    """Everything an adapter needs to create and connect one station."""

    csms_url: str
    cp_id: str
    ocpp: str
    password: str | None
    security_profile: int
    station: dict


class SetupError(Exception):
    """Base of every error that aborts the run (exit code 2)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AdapterSetupError(SetupError):
    """The adapter cannot continue: bad key, simulator or CSMS unreachable, and so on."""


class QuotaExceeded(SetupError):
    """The simulator's usage quota is used up. The remaining scenarios are skipped."""

    def __init__(self, message: str, plans_url: str) -> None:
        super().__init__(message)
        self.plans_url = plans_url


class CapabilityMissing(Exception):
    """A step needs a capability the adapter lacks. The scenario is skipped, not failed."""

    def __init__(self, capability: str) -> None:
        super().__init__(f"capability not supported: {capability}")
        self.capability = capability


@runtime_checkable
class Adapter(Protocol):
    """What the executor requires from a simulator adapter."""

    name: str

    def capabilities(self) -> frozenset[str]:
        """Subset of :data:`ALL_CAPABILITIES` this adapter supports."""
        ...

    async def open_station(self, spec: StationSpec) -> str:
        """Create and connect one station; return an opaque handle."""
        ...

    async def send(self, handle: str, action: str, payload: dict) -> str:
        """Make the station send a CALL; return its message id."""
        ...

    async def send_raw(self, handle: str, text: str) -> None:
        """Make the station send arbitrary text on its open connection."""
        ...

    async def set_reply(
        self, handle: str, action: str, reply: dict | None, call_error: str | None = None
    ) -> None:
        """Set what the station answers when the CSMS calls ``action``.

        ``reply=None, call_error=None`` restores the simulator's default.
        """
        ...

    async def disconnect(self, handle: str) -> None: ...

    async def reconnect(self, handle: str) -> None: ...

    async def close_station(self, handle: str) -> None: ...

    async def frames(self, handle: str, after_seq: int) -> list[Frame]:
        """Every frame with ``seq`` greater than ``after_seq``, in order."""
        ...


def _forget_refused_attempts(frames: list[Frame], start: int, refusal: re.Pattern[str]) -> None:
    """Drop the closes that refused reconnect attempts left between ``start`` and success.

    The executor reads a close that no ``disconnect`` step announced as an unexpected one. A
    refusal is a close without a code, or one whose reason matches ``refusal``. Any other stays:
    it may be the announced close arriving late (a drop without a Close frame reads as 1006).
    """
    end = next(
        (i for i in range(start, len(frames)) if frames[i].event == "connected"), len(frames)
    )

    def refused(frame: Frame) -> bool:
        if frame.event != "closed":
            return False
        detail = frame.detail or {}
        return detail.get("code") is None or bool(refusal.search(str(detail.get("reason"))))

    frames[start:end] = [f for f in frames[start:end] if not refused(f)]


def installed_adapter_names() -> list[str]:
    """Names of the adapters registered under the entry-point group, sorted."""
    return sorted({ep.name for ep in entry_points(group=ENTRY_POINT_GROUP)})


def load_adapter(name: str) -> Adapter:
    """Instantiate the adapter registered under ``name``.

    The entry point's module is imported only for the requested name, so a missing or
    broken adapter never affects the others.
    """
    matches = [ep for ep in entry_points(group=ENTRY_POINT_GROUP) if ep.name == name]
    if not matches:
        installed = ", ".join(installed_adapter_names()) or "none"
        raise AdapterSetupError(f"Unknown simulator '{name}'. Installed adapters: {installed}.")
    try:
        return matches[0].load()()
    except SetupError:
        raise
    except Exception as exc:
        raise AdapterSetupError(
            f"Adapter '{name}' could not be loaded: {type(exc).__name__}: {exc}"
        ) from exc
