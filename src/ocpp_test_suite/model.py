"""Scenario model: the parsed form of a scenario YAML file.

All classes are frozen dataclasses. The loader (``loader.py``) builds them and resolves
``include`` steps, so a loaded :class:`Scenario` never contains an :class:`Include`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Expect:
    """What a step expects in return.

    ``within`` is a time limit in seconds (``None`` = the profile's default timeout).
    ``match`` is a subset the reply payload must contain. ``call_error`` lists the error
    codes that count as the right answer (any of them). ``close_is_warn`` makes a CSMS that
    closes the socket instead of answering a ``warn`` rather than a ``fail``.
    ``no_answer_is_warn`` does the same for a raw frame the CSMS never answers (a ``fail``
    otherwise). ``no_answer_is_ok`` says silence is the right answer to a raw frame, as for
    a CallResult nobody asked for: the step passes without a warning.
    """

    within: float | None = None
    match: dict | None = None
    call_error: tuple[str, ...] | None = None
    close_is_warn: bool = False
    no_answer_is_warn: bool = False
    no_answer_is_ok: bool = False


@dataclass(frozen=True)
class Send:
    """Make the station send a CALL. ``setup`` steps abort the run when they fail."""

    action: str
    payload: dict = field(default_factory=dict)
    expect: Expect = field(default_factory=Expect)
    setup: bool = False
    #: A BootNotification that is answered Pending is sent again, as a setup boot is.
    resend_while_pending: bool = False


@dataclass(frozen=True)
class SendRaw:
    """Make the station send arbitrary text (negative checks)."""

    text: str
    expect: Expect = field(default_factory=Expect)


@dataclass(frozen=True)
class SetReply:
    """Set what the station answers when the CSMS calls ``action``.

    ``reply`` is a result payload, ``call_error`` an error code; neither means "the
    simulator's own default".
    """

    action: str
    reply: dict | None = None
    call_error: str | None = None


@dataclass(frozen=True)
class Await:
    """Expect the CSMS to call ``action`` within ``within`` seconds.

    With ``after_send``, only calls that arrived after the last ``send`` or ``send_raw`` began
    count. A CSMS may call before it answers, so the answer is not the starting point.
    """

    action: str
    within: float
    match: dict | None = None
    after_send: bool = False


@dataclass(frozen=True)
class Capture:
    """Store values from the last reply: ``{name: json path}``."""

    values: dict[str, str]


@dataclass(frozen=True)
class Sleep:
    seconds: float


@dataclass(frozen=True)
class Disconnect:
    """Drop the station's connection."""


@dataclass(frozen=True)
class Reconnect:
    """Open the station's connection again."""


@dataclass(frozen=True)
class Trigger:
    """Run the profile's trigger hook of this name."""

    hook: str


@dataclass(frozen=True)
class Include:
    """Inline the steps of a fragment file. Resolved by the loader, never executed."""

    path: str


Step = Send | SendRaw | SetReply | Await | Capture | Sleep | Disconnect | Reconnect | Trigger


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    ocpp: str
    spec_refs: tuple[str, ...]
    summary: str
    tags: tuple[str, ...]
    requires: tuple[str, ...]
    #: Adapter capabilities the steps need; a scenario the adapter cannot serve is skipped.
    needs: frozenset[str]
    steps: tuple[Step, ...]
    source: Path
