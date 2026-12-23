"""The redacted, display-ready form of a run that all three writers render.

Every string is redacted here, before any escaping, so a secret can never reach an output
through a writer that forgot to call :func:`redact`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from ocpp_test_suite.adapters import Frame
from ocpp_test_suite.executor import ScenarioResult
from ocpp_test_suite.report.redact import redact


@dataclass(frozen=True)
class RunMeta:
    """Facts about one run. ``started_at`` is an ISO 8601 UTC string.

    ``secrets`` lists values that must never appear in a report (the Basic auth password).
    The caller lists the Basic auth password and the adapter's API key; credentials inside
    ``csms_url`` are always added by the writers. Nothing is read from the environment.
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
    needs: tuple[str, ...] = ()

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
            scenario_id=r(res.scenario_id),
            title=r(res.title),
            status=res.status,
            reason=r(res.reason),
            spec_refs=tuple(r(ref) for ref in res.spec_refs),
            frames=tuple(
                FrameView(f.seq, f.at, f.direction, _frame_text(f, secrets)) for f in res.frames
            ),
            duration_s=res.duration_s,
            needs=tuple(r(key) for key in res.needs),
        )
        for res in results
    )
    counts = {s: sum(v.status == s for v in views) for s in ("pass", "fail", "warn", "skipped")}
    safe_meta = RunMeta(
        tool_version=r(meta.tool_version),
        ocpp=r(meta.ocpp),
        adapter=r(meta.adapter),
        csms_url=r(meta.csms_url),
        cp_id=r(meta.cp_id),
        started_at=r(meta.started_at),
        duration_s=meta.duration_s,
    )
    return RunView(
        meta=safe_meta,
        results=views,
        setup_error=r(meta.setup_error) if meta.setup_error else None,
        plans_url=r(meta.plans_url) if meta.plans_url else None,
        counts=counts,
    )
