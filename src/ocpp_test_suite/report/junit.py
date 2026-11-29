"""JUnit XML report.

JUnit output carries no footer and never names the simulator behind the adapter: any
occurrence of the adapter's name in a string (an error message that quotes it, say) is
replaced before writing.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ocpp_test_suite.executor import ScenarioResult
from ocpp_test_suite.report._view import ResultView, RunMeta, build_view

# Characters XML 1.0 cannot carry, even escaped, plus lone surrogates.
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")


def _cleaner(adapter: str):
    brand = re.compile(re.escape(adapter), re.IGNORECASE) if adapter else None

    def clean(text: str) -> str:
        text = _ILLEGAL.sub("", text)
        return brand.sub("the simulator", text) if brand else text

    return clean


def _body(res: ResultView) -> str:
    parts = [res.reason]
    if res.spec_refs:
        parts.append("Spec: " + ", ".join(res.spec_refs))
    if res.frames:
        parts.append("Frames:\n" + "\n".join(f.line for f in res.frames))
    return "\n".join(parts)


def _suite(results: list[ScenarioResult], meta: RunMeta) -> ET.Element:
    view = build_view(results, meta)
    _clean = _cleaner(meta.adapter)
    c = view.counts
    suite = ET.Element(
        "testsuite",
        {
            "name": f"ocpp-test-suite {view.meta.ocpp}",
            "tests": str(len(view.results)),
            "failures": str(c["fail"]),
            "errors": "0",
            "skipped": str(c["skipped"]),
            "time": f"{view.meta.duration_s:.3f}",
            "timestamp": view.meta.started_at,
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
            failure = ET.SubElement(case, "failure", {"message": _clean(res.reason)})
            failure.text = _clean(_body(res))
        elif res.status == "skipped":
            ET.SubElement(case, "skipped", {"message": _clean(res.reason)})
        elif res.status == "warn":
            ET.SubElement(case, "system-out").text = _clean(f"WARN: {res.reason}")
    if view.setup_error:
        text = f"Setup error: {view.setup_error}"
        if view.plans_extra:
            text += f"\nPlans: {view.plans_extra}"
        ET.SubElement(suite, "system-out").text = _clean(text)
    return suite


def render_junit(results: list[ScenarioResult], meta: RunMeta) -> str:
    suite = _suite(results, meta)
    ET.indent(suite)
    return ET.tostring(suite, encoding="unicode", xml_declaration=False)


def write_junit(results: list[ScenarioResult], meta: RunMeta, path: str | Path) -> None:
    xml = '<?xml version="1.0" encoding="utf-8"?>\n' + render_junit(results, meta) + "\n"
    Path(path).write_text(xml, encoding="utf-8")
