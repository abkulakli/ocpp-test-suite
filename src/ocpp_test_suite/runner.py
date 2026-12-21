"""Run a list of scenarios in order and collect the scenario roots they come from.

Each scenario gets its own fresh station, one at a time. A :class:`SetupError` ends the run:
the results gathered so far are kept and the scenarios that never ran are not reported at all
(a broken setup says nothing about them). A :class:`QuotaExceeded` is the one setup error that
reports the rest: the scenario in progress and every later one are ``skipped`` with the reason,
so the report still lists the whole plan.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from ocpp_test_suite.adapters import Adapter, QuotaExceeded, SetupError, StationSpec
from ocpp_test_suite.executor import ScenarioResult, Timing, run_scenario
from ocpp_test_suite.loader import VERSION_DIRS, ScenarioFileError, load_scenarios
from ocpp_test_suite.model import Scenario
from ocpp_test_suite.profile import Profile

#: Production timing; tests replace it to run fast.
TIMING = Timing()


@dataclass(frozen=True)
class RunOutcome:
    results: list[ScenarioResult]
    setup_error: str | None = None
    plans_url: str | None = None


def packaged_root() -> Path:
    """The scenario root shipped inside the package (it holds ``v16/``, ``v201/`` and ``v21/``)."""
    return Path(str(resources.files("ocpp_test_suite").joinpath("scenarios")))


def _checked_dir(root: Path) -> Path:
    """A ``--scenarios-dir`` that exists and holds a version folder, or a SetupError."""
    if not root.is_dir():
        raise SetupError(f"Scenarios directory not found: {root}")
    if not any((root / vdir).is_dir() for vdir in VERSION_DIRS):
        raise SetupError(f"Scenarios directory {root} has no v16/, v201/ or v21/ subdirectory")
    return root


def collect_scenarios(
    version: str,
    select: Iterable[str] = (),
    tags: Iterable[str] = (),
    scenarios_dir: Path | str | None = None,
) -> list[Scenario]:
    """Scenarios of ``version`` from the packaged root plus ``scenarios_dir``, sorted by id.

    Both roots are read and checked completely before ``select`` and ``tags`` apply, so an id
    defined in both is always an error, whatever the filters.
    """
    roots = [packaged_root()]
    if scenarios_dir is not None:
        roots.append(_checked_dir(Path(scenarios_dir)))
    merged: dict[str, Scenario] = {}
    for root in roots:
        for scenario in load_scenarios(root, version):
            if scenario.id in merged:
                raise ScenarioFileError(
                    scenario.source,
                    f"duplicate scenario id {scenario.id!r}, also defined in "
                    f"{merged[scenario.id].source}",
                )
            merged[scenario.id] = scenario
    substrings = tuple(select)
    wanted_tags = frozenset(tags)
    return [
        s
        for _, s in sorted(merged.items())
        if (not substrings or any(sub in s.id for sub in substrings)) and wanted_tags <= set(s.tags)
    ]


def _quota_skip(s: Scenario, message: str) -> ScenarioResult:
    return ScenarioResult(
        s.id, s.title, "skipped", f"simulator quota exceeded: {message}", s.spec_refs, [], 0.0
    )


async def run_suite(
    adapter: Adapter,
    spec: StationSpec,
    profile: Profile,
    scenarios: list[Scenario],
    lenient: bool,
    *,
    timing: Timing | None = None,
) -> RunOutcome:
    results: list[ScenarioResult] = []
    for index, scenario in enumerate(scenarios):
        try:
            results.append(
                await run_scenario(
                    scenario, adapter, spec, profile, lenient, timing=timing or TIMING
                )
            )
        except QuotaExceeded as exc:
            results += [_quota_skip(s, exc.message) for s in scenarios[index:]]
            return RunOutcome(results, exc.message, exc.plans_url)
        except SetupError as exc:
            return RunOutcome(results, exc.message)
    return RunOutcome(results)
