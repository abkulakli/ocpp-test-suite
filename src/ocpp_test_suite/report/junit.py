"""JUnit XML report.

JUnit output carries no footer and never names the default adapter's simulator. In the free
text of reasons and of the setup error (never in ids or class names) a link to that
simulator's domain is removed and its name is replaced before writing.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ocpp_test_suite.executor import ScenarioResult
from ocpp_test_suite.report._view import ResultView, RunMeta, build_view

# Characters XML 1.0 cannot carry, even escaped, plus lone surrogates.
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")
_BRAND = re.compile("simitnow", re.IGNORECASE)
# A URL whose host is (a subdomain of) the default simulator's domain.
_BRAND_URL = re.compile(r"https?://(?:[^/\s?#@]*@)?[^/\s?#]*simitnow\.com\S*", re.IGNORECASE)


def _clean(text: str) -> str:
    return _ILLEGAL.sub("", text)


def _scrub(text: str) -> str:
    """Free text for JUnit: drop the simulator's links and replace its name.

    Illegal characters go first, so a name split by one (``simit`` NUL ``now``) is whole again
    before it is looked for.
    """
    return _BRAND.sub("the simulator", _BRAND_URL.sub("", _clean(text)))


def _body(res: ResultView) -> str:
    parts = [_scrub(res.reason)]
    if res.spec_refs:
        parts.append("Spec: " + _clean(", ".join(res.spec_refs)))
    if res.frames:
        parts.append("Frames:\n" + _scrub("\n".join(f.line for f in res.frames)))
    return "\n".join(parts)


def _suite(results: list[ScenarioResult], meta: RunMeta) -> ET.Element:
    view = build_view(results, meta)
    c = view.counts
    suite = ET.Element(
        "testsuite",
        {
            "name": f"ocpp-test-suite {_clean(view.meta.ocpp)}",
            "tests": str(len(view.results)),
            "failures": str(c["fail"]),
            "errors": "0",
            "skipped": str(c["skipped"]),
            "time": f"{view.meta.duration_s:.3f}",
            "timestamp": _clean(view.meta.started_at),
        },
    )
    for res in view.results:
        case = ET.SubElement(
            suite,
            "testcase",
            {
                "name": _clean(res.scenario_id),
                "classname": _clean(res.classname),
                "time": f"{res.duration_s:.3f}",
            },
        )
        if res.status == "fail":
            failure = ET.SubElement(case, "failure", {"message": _scrub(res.reason)})
            failure.text = _body(res)
        elif res.status == "skipped":
            ET.SubElement(case, "skipped", {"message": _scrub(res.reason)})
        elif res.status == "warn":
            ET.SubElement(case, "system-out").text = _scrub(f"WARN: {res.reason}")
    if view.setup_error:
        text = f"Setup error: {view.setup_error}"
        if view.plans_extra:
            text += f"\nPlans: {view.plans_extra}"
        ET.SubElement(suite, "system-out").text = _scrub(text)
    elif view.plans_extra:
        ET.SubElement(suite, "system-out").text = _scrub(f"Plans: {view.plans_extra}")
    return suite


def render_junit(results: list[ScenarioResult], meta: RunMeta) -> str:
    suite = _suite(results, meta)
    ET.indent(suite)
    return ET.tostring(suite, encoding="unicode", xml_declaration=False)


def write_junit(results: list[ScenarioResult], meta: RunMeta, path: str | Path) -> None:
    xml = '<?xml version="1.0" encoding="utf-8"?>\n' + render_junit(results, meta) + "\n"
    Path(path).write_text(xml, encoding="utf-8")
