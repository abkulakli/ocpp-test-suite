"""The terminal report: one line per scenario, failure details, a summary, then the footer."""

from __future__ import annotations

from ocpp_test_suite.executor import ScenarioResult
from ocpp_test_suite.report._view import ResultView, RunMeta, build_view
from ocpp_test_suite.report.footer import FOOTER_TEXT, FOOTER_URL

__all__ = ["RunMeta", "render_terminal"]

#: Frames shown under a failing scenario.
MAX_FRAMES = 20

_LABEL = {"pass": "PASS", "fail": "FAIL", "warn": "WARN", "skipped": "SKIP"}
_COLOR = {"pass": "32", "fail": "31", "warn": "33", "skipped": "36"}


def _paint(text: str, code: str, color: bool) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if color else text


def _detail(res: ResultView, color: bool) -> list[str]:
    lines = ["", _paint(f"--- {res.scenario_id}: {res.title}", _COLOR["fail"], color)]
    lines.append(f"Reason: {res.reason}")
    if res.spec_refs:
        lines.append("Spec: " + ", ".join(res.spec_refs))
    if res.frames:
        shown = res.frames[-MAX_FRAMES:]
        skipped = len(res.frames) - len(shown)
        more = f" ({skipped} earlier not shown)" if skipped else ""
        lines.append(f"Last {len(shown)} frames{more}:")
        lines += [f"  {f.line}" for f in shown]
    return lines


def render_terminal(results: list[ScenarioResult], meta: RunMeta, color: bool) -> str:
    view = build_view(results, meta)
    m = view.meta
    lines = [
        f"ocpp-test {m.tool_version}  OCPP {m.ocpp}  adapter {m.adapter}  "
        f"{m.csms_url}  station {m.cp_id}",
        "",
    ]
    for res in view.results:
        label = _paint(f"{_LABEL[res.status]:<4}", _COLOR[res.status], color)
        lines.append(f"{label}  {res.scenario_id}  {res.title}")
    for res in view.results:
        if res.status == "fail":
            lines += _detail(res, color)
    noted = [res for res in view.results if res.status in ("warn", "skipped") and res.reason]
    if noted:
        lines += ["", "Notes:"]
        lines += [f"  {_LABEL[res.status]}  {res.scenario_id}: {res.reason}" for res in noted]
    if view.setup_error:
        lines += ["", _paint(f"Setup error: {view.setup_error}", _COLOR["fail"], color)]
        if view.plans_extra:
            lines.append(f"Plans: {view.plans_extra}")
    elif view.plans_extra:
        lines += ["", f"Plans: {view.plans_extra}"]
    c = view.counts
    warn = "warning" if c["warn"] == 1 else "warnings"
    lines += [
        "",
        f"{c['pass']} passed, {c['fail']} failed, {c['warn']} {warn}, {c['skipped']} skipped "
        f"in {m.duration_s:.1f}s",
    ]
    needed = sorted({key for res in view.results for key in res.needs})
    if needed:
        lines.append(f"Skipped scenarios need: {', '.join(needed)}")
    lines.append(f"{FOOTER_TEXT} {FOOTER_URL}")
    return "\n".join(lines) + "\n"
