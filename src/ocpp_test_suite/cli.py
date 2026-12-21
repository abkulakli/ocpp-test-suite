"""The ``ocpp-test`` command line: ``run`` executes scenarios, ``list`` shows them."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import click

from ocpp_test_suite import __version__, adapters, runner
from ocpp_test_suite import coverage as coverage_matrix
from ocpp_test_suite import tunnel as tunnel_module
from ocpp_test_suite.adapters import SetupError, StationSpec
from ocpp_test_suite.profile import load_profile
from ocpp_test_suite.report import html as html_report
from ocpp_test_suite.report import junit as junit_report
from ocpp_test_suite.report._view import RunMeta
from ocpp_test_suite.report.terminal import render_terminal

OCPP_VERSIONS = click.Choice(["1.6", "2.0.1", "2.1"])
EXIT_FAIL = 1
EXIT_SETUP = 2


class _SetupErrors(click.Group):
    """Report every :class:`SetupError` as one line and exit 2, never as a traceback."""

    def invoke(self, ctx: click.Context):
        try:
            return super().invoke(ctx)
        except SetupError as exc:
            click.echo(f"Setup error: {exc.message}", err=True)
            ctx.exit(EXIT_SETUP)


@click.group(cls=_SetupErrors)
@click.version_option(__version__, prog_name="ocpp-test", message="%(prog)s %(version)s")
def main() -> None:
    """Run YAML OCPP test scenarios against a charging-station simulator."""


def _scenario_options(command):
    for option in reversed(
        [
            click.option("--ocpp", "version", type=OCPP_VERSIONS, required=True),
            click.option(
                "--select",
                multiple=True,
                help="Keep scenarios whose id contains this text (repeatable).",
            ),
            click.option(
                "--tag", "tags", multiple=True, help="Keep scenarios with this tag (repeatable)."
            ),
            click.option(
                "--scenarios-dir",
                type=click.Path(file_okay=False, path_type=Path),
                help="Extra scenarios, laid out as <dir>/v16/<group>/<file>.yaml.",
            ),
        ]
    ):
        command = option(command)
    return command


def _prepare_report_paths(*paths: Path | None) -> None:
    """Create the report directories now, so a bad path fails before the run, not after it."""
    try:
        for path in paths:
            if path is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SetupError(f"cannot write the report: {exc}") from exc


@main.command("run")
@click.option("--csms-url", required=True, help="WebSocket URL of the central system under test.")
@click.option("--cp-id", required=True, help="Charge point id the station connects as.")
@_scenario_options
@click.option("--simulator", default="simitnow", show_default=True, help="Simulator adapter.")
@click.option(
    "--profile",
    "profile_path",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Profile file (station identity, tokens, hooks).",
)
@click.option("--lenient", is_flag=True, help="Report schema violations as warnings.")
@click.option(
    "--password",
    envvar="OCPP_TEST_PASSWORD",
    help="Basic auth password (or set OCPP_TEST_PASSWORD).",
)
@click.option(
    "--security-profile",
    type=click.Choice(["0", "1", "2"]),
    help="OCPP security profile; overrides the profile file.",
)
@click.option("--junit", "junit_path", type=click.Path(dir_okay=False, path_type=Path))
@click.option("--html", "html_path", type=click.Path(dir_okay=False, path_type=Path))
@click.option("--no-color", is_flag=True, help="Plain terminal output.")
@click.option(
    "--tunnel",
    is_flag=True,
    help="Open a temporary public tunnel to a CSMS on this machine for the run.",
)
def run_command(
    csms_url: str,
    cp_id: str,
    version: str,
    select: tuple[str, ...],
    tags: tuple[str, ...],
    scenarios_dir: Path | None,
    simulator: str,
    profile_path: Path | None,
    lenient: bool,
    password: str | None,
    security_profile: str | None,
    junit_path: Path | None,
    html_path: Path | None,
    no_color: bool,
    tunnel: bool,
) -> None:
    """Run the matching scenarios against a central system."""
    profile = load_profile(profile_path)
    adapter = adapters.load_adapter(simulator)
    scenarios = runner.collect_scenarios(version, select, tags, scenarios_dir)
    if not scenarios:
        raise SetupError(
            f"0 scenarios matched: no scenarios for OCPP {version} match the given "
            "--select and --tag filters (see 'ocpp-test list')."
        )
    _prepare_report_paths(junit_path, html_path)
    if tunnel:
        tunnel_module.local_target(csms_url)  # refuse a bad target before anything is opened
        ready = getattr(adapter, "check_ready", None)  # optional: fail fast, e.g. no API key
        if callable(ready):
            ready()
    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    started = time.monotonic()
    with contextlib.ExitStack() as stack:
        run_url = csms_url
        opened = None
        if tunnel:
            opened = stack.enter_context(tunnel_module.open_tunnel(csms_url))
            run_url = opened.url
            click.echo(
                f"Tunnel open: {urlsplit(opened.url).netloc} -> "
                f"{tunnel_module.local_target(csms_url)}. Your CSMS is reachable from the "
                "internet until this command ends.",
                err=True,
            )
        spec = StationSpec(
            csms_url=run_url,
            cp_id=cp_id,
            ocpp=version,
            password=password or None,
            security_profile=profile.security_profile
            if security_profile is None
            else int(security_profile),
            station=dict(profile.station),
        )
        outcome = asyncio.run(runner.run_suite(adapter, spec, profile, scenarios, lenient))
        if run_url != csms_url and outcome.setup_error:
            # The adapter's messages name the address it was given; show the one the user typed.
            outcome = dataclasses.replace(
                outcome, setup_error=outcome.setup_error.replace(run_url, csms_url)
            )
        if opened is not None and opened.exited_early():
            click.echo(
                "Warning: the tunnel program stopped during the run; later failures may come "
                "from that.",
                err=True,
            )
    meta = RunMeta(
        tool_version=__version__,
        ocpp=version,
        adapter=adapter.name,
        csms_url=csms_url,
        cp_id=cp_id,
        started_at=started_at,
        duration_s=time.monotonic() - started,
        setup_error=outcome.setup_error,
        plans_url=outcome.plans_url,
        secrets=tuple(s for s in (password, os.environ.get("SIMITNOW_API_KEY")) if s),
    )
    color = not no_color and sys.stdout.isatty()
    click.echo(render_terminal(outcome.results, meta, color), nl=False)
    try:
        if junit_path is not None:
            junit_report.write_junit(outcome.results, meta, junit_path)
        if html_path is not None:
            html_report.write_html(outcome.results, meta, html_path)
    except OSError as exc:
        raise SetupError(f"cannot write the report: {exc}") from exc
    if outcome.setup_error:
        raise SystemExit(EXIT_SETUP)
    if any(r.status == "fail" for r in outcome.results):
        raise SystemExit(EXIT_FAIL)


@main.command("list")
@_scenario_options
def list_command(
    version: str, select: tuple[str, ...], tags: tuple[str, ...], scenarios_dir: Path | None
) -> None:
    """List the matching scenarios. Works offline; no simulator is contacted."""
    scenarios = runner.collect_scenarios(version, select, tags, scenarios_dir)
    for s in scenarios:
        click.echo(f"{s.id}  {s.title}")
        click.echo(
            f"    tags: {', '.join(s.tags) or '-'}"
            f" | requires: {', '.join(s.requires) or '-'}"
            f" | needs: {', '.join(sorted(s.needs))}"
            f" | spec: {', '.join(s.spec_refs) or '-'}"
        )
    noun = "scenario" if len(scenarios) == 1 else "scenarios"
    click.echo(f"{len(scenarios)} {noun} for OCPP {version}")


@main.command("coverage")
@click.option(
    "--check",
    is_flag=True,
    help="Fail on an unknown ref, a bad entry or a stale README block.",
)
@click.option("--markdown", is_flag=True, help="Print the coverage table (the default).")
@click.option("--write", is_flag=True, help="Rewrite the README block from the matrices.")
@click.option(
    "--coverage-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=Path("coverage"),
    show_default=True,
    help="Directory with the v16.yaml, v201.yaml and v21.yaml matrices.",
)
@click.option(
    "--readme",
    "readme_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=Path("README.md"),
    show_default=True,
    help="README with the coverage:start and coverage:end markers.",
)
def coverage_command(
    check: bool, markdown: bool, write: bool, coverage_dir: Path, readme_path: Path
) -> None:
    """Show which requirements the packaged scenarios cover, per functional block."""
    tables: dict[str, list[coverage_matrix.BlockRow]] = {}
    found: list[str] = []
    marker_problems: list[str] = []
    for version, file_name in coverage_matrix.MATRIX_FILES.items():
        try:
            matrix = coverage_matrix.load_matrix(coverage_dir / file_name)
        except coverage_matrix.MatrixError as exc:
            raise SetupError(str(exc)) from exc
        cited = coverage_matrix.cited_refs(runner.collect_scenarios(version))
        found += coverage_matrix.problems(matrix, cited, f"{coverage_dir.name}/{file_name}")
        tables[version] = coverage_matrix.summarize(version, matrix, cited)
    table = coverage_matrix.render_markdown(tables)
    if write or check:
        try:
            text = readme_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise SetupError(f"cannot read the README: {exc}") from exc
        if coverage_matrix.readme_block(text) is None:
            marker_problems.append(
                f"{readme_path}: needs the {coverage_matrix.README_START} and "
                f"{coverage_matrix.README_END} markers"
            )
            found += marker_problems
        elif write:
            readme_path.write_text(coverage_matrix.with_readme_block(text, table), encoding="utf-8")
        elif coverage_matrix.readme_block(text) != table:
            found.append(
                f"{readme_path}: the coverage block is stale, run 'ocpp-test coverage --write'"
            )
    if check or write:
        # --write refreshes the table whatever the matrices say; only a missing marker stops it.
        for line in found if check else marker_problems:
            click.echo(line, err=True)
        if found if check else marker_problems:
            raise SystemExit(EXIT_FAIL)
        if check:
            click.echo("coverage matrix ok")
        return
    click.echo(table, nl=False)
