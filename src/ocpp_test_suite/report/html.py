"""Self-contained HTML report: inline CSS, no scripts, no external assets.

Filtering by status works with radio buttons and CSS only. The page has no links.
"""

from __future__ import annotations

from functools import cache
from importlib import resources
from pathlib import Path

from jinja2 import Environment, Template

from ocpp_test_suite.executor import ScenarioResult
from ocpp_test_suite.report._view import RunMeta, build_view


@cache
def _template() -> Template:
    source = (
        resources.files("ocpp_test_suite.report")
        .joinpath("templates/report.html.j2")
        .read_text(encoding="utf-8")
    )
    return Environment(autoescape=True, trim_blocks=True, lstrip_blocks=True).from_string(source)


def render_html(results: list[ScenarioResult], meta: RunMeta) -> str:
    return _template().render(view=build_view(results, meta))


def write_html(results: list[ScenarioResult], meta: RunMeta, path: str | Path) -> None:
    Path(path).write_text(render_html(results, meta), encoding="utf-8")
