"""The redacted, display-ready form of a run that all three writers render.

Every string is redacted here, before any escaping, so a secret can never reach an output
through a writer that forgot to call :func:`redact`.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from ocpp_test_suite.adapters import Frame
from ocpp_test_suite.executor import ScenarioResult
from ocpp_test_suite.report.redact import redact

#: Environment variables whose name ends like this hold credentials (an adapter API key, the
#: Basic auth password). Their values are redacted even when the caller forgot to list them.
SECRET_ENV_SUFFIXES = ("_API_KEY", "_PASSWORD", "_TOKEN", "_SECRET")


@dataclass(frozen=True)
class RunMeta:
    """Facts about one run. ``started_at`` is an ISO 8601 UTC string.

    ``secrets`` lists values that must never appear in a report (the Basic auth password).
    Credentials inside ``csms_url`` and the values of credential-like environment variables
    (``*_API_KEY``, ``*_PASSWORD``, ``*_TOKEN``, ``*_SECRET``) are always added by the writers.
    """

    tool_version: str
    ocpp: str
    adapter: str
    csms_url: str
    cp_id: str
    started_at: str
    duration_s: float
    setup_error: str | None = None
    plans_url: str | None = None
    secrets: tuple[str, ...] = ()


def collect_secrets(meta: RunMeta) -> tuple[str, ...]:
    found = list(meta.secrets)
    found += [v for k, v in os.environ.items() if k.upper().endswith(SECRET_ENV_SUFFIXES)]
    try:
        parts = urlsplit(meta.csms_url)
        found += [unquote(parts.password or ""), parts.password or ""]
    except ValueError:
        pass
    return tuple(s for s in found if s)


@dataclass(frozen=True)
class FrameView:
    seq: int
    at: float
    direction: str
    text: str

    @property
    def line(self) -> str:
        arrow = {"to_csms": "->", "from_csms": "<-"}.get(self.direction, "**")
        return f"{self.seq:>3} {arrow} {self.text}"


@dataclass(frozen=True)
class ResultView:
    scenario_id: str
    title: str
    status: str
    reason: str
    spec_refs: tuple[str, ...]
    frames: tuple[FrameView, ...]
    duration_s: float

    @property
    def classname(self) -> str:
        head, _, _ = self.scenario_id.rpartition(".")
        return head or self.scenario_id


@dataclass(frozen=True)
class RunView:
    meta: RunMeta  # csms_url and the free-text fields are already redacted
    results: tuple[ResultView, ...]
    setup_error: str | None
    plans_url: str | None
    counts: dict[str, int]

    @property
    def plans_extra(self) -> str | None:
        """The plans link, unless the setup error already carries it."""
        if self.plans_url and self.plans_url not in (self.setup_error or ""):
            return self.plans_url
        return None


def _frame_text(frame: Frame, secrets: tuple[str, ...]) -> str:
    if frame.direction == "event":
        detail = json.dumps(frame.detail, sort_keys=True) if frame.detail else ""
        text = f"{frame.event or 'event'} {detail}".strip()
    else:
        text = frame.text
    return redact(text, secrets)


def build_view(results: list[ScenarioResult], meta: RunMeta) -> RunView:
    secrets = collect_secrets(meta)

    def r(text: str | None) -> str:
        return redact(text or "", secrets)

    views = tuple(
        ResultView(
            scenario_id=res.scenario_id,
            title=r(res.title),
            status=res.status,
            reason=r(res.reason),
            spec_refs=tuple(r(ref) for ref in res.spec_refs),
            frames=tuple(
                FrameView(f.seq, f.at, f.direction, _frame_text(f, secrets)) for f in res.frames
            ),
            duration_s=res.duration_s,
        )
        for res in results
    )
    counts = {s: sum(v.status == s for v in views) for s in ("pass", "fail", "warn", "skipped")}
    safe_meta = RunMeta(
        tool_version=meta.tool_version,
        ocpp=meta.ocpp,
        adapter=r(meta.adapter),
        csms_url=r(meta.csms_url),
        cp_id=r(meta.cp_id),
        started_at=meta.started_at,
        duration_s=meta.duration_s,
    )
    return RunView(
        meta=safe_meta,
        results=views,
        setup_error=r(meta.setup_error) if meta.setup_error else None,
        plans_url=r(meta.plans_url) if meta.plans_url else None,
        counts=counts,
    )
