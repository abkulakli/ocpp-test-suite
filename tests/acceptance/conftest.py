"""Fixtures for the acceptance specs: run the packaged scenarios through the CLI.

Every spec runs ``ocpp-test run`` in-process (click's ``CliRunner``) against the fake
adapter. ``--simulator fake`` works because the ``run`` fixture replaces
``ocpp_test_suite.adapters.load_adapter``; the CLI must therefore look the function up on
the module at call time (``adapters.load_adapter(name)``), not import it by name.

Contracts these specs pin for the code that comes later:

* Scenario ids look like ``<v16|v201|v21>.<group>.<name>``; JUnit ``<testcase name=...>`` is the
  scenario id, a failure is a ``<failure>`` child, a skip a ``<skipped message=...>`` child,
  a warning a pass whose ``<system-out>`` starts with ``WARN``.
* Setup errors print ``Setup error: <message>`` and exit 2, with no usage text.
* Hook names in the full profile (``hooks:`` keys) are listed in ``HOOKS`` below; trigger
  scripts reach the fake CSMS through a file queue (see ``fake_adapter.py``).
"""

from __future__ import annotations

import asyncio

import pytest
from click.testing import CliRunner
from common import CP_ID, CSMS_URL, OCPP, RunResult, write_profile
from fake_adapter import CsmsBehavior, FakeAdapter

from ocpp_test_suite import adapters
from ocpp_test_suite.cli import main


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Invoke ``ocpp-test run`` in-process and return a ``RunResult``."""
    monkeypatch.chdir(tmp_path)  # so "no profile" really means no ocpp-test.yaml in the cwd
    queue_dir = tmp_path / "csms-queue"
    queue_dir.mkdir()
    # reservation_expired waits 60 s for a reservation to run out; the fake CSMS needs no wait.
    real_sleep = asyncio.sleep

    async def capped_sleep(delay, *args, **kwargs):
        return await real_sleep(0.05 if delay == 60 else delay, *args, **kwargs)

    monkeypatch.setattr(asyncio, "sleep", capped_sleep)
    original = adapters.load_adapter

    def invoke(
        version: str,
        behavior: CsmsBehavior | None = None,
        *,
        profile: str = "full",  # "full" | "none" (no profile at all) | "missing" (bad path)
        profile_overrides: dict | None = None,
        hooks: dict | None = None,
        select: tuple[str, ...] = (),
        extra: tuple[str, ...] = (),
        capabilities: frozenset[str] | None = None,
        simulator: str | None = "fake",  # None: omit --simulator (the default adapter)
        csms_url: str = CSMS_URL,
        junit: bool = True,
        html: bool = False,
    ) -> RunResult:
        kwargs = {"queue_dir": queue_dir}
        if capabilities is not None:
            kwargs["capabilities"] = capabilities
        adapter = FakeAdapter(behavior or CsmsBehavior(), **kwargs)

        def fake_load(name: str):
            return adapter if name == "fake" else original(name)

        monkeypatch.setattr(adapters, "load_adapter", fake_load)
        args = [
            "run", "--csms-url", csms_url, "--cp-id", CP_ID, "--ocpp", OCPP[version],
            "--no-color",
        ]  # fmt: skip
        if simulator is not None:
            args += ["--simulator", simulator]
        if profile == "full":
            path = write_profile(
                tmp_path / "ocpp-test.yaml", version, queue_dir, hooks, profile_overrides
            )
            args += ["--profile", str(path)]
        elif profile == "missing":
            args += ["--profile", str(tmp_path / "nope.yaml")]
        junit_path = tmp_path / "junit.xml" if junit else None
        html_path = tmp_path / "report.html" if html else None
        for stale in (junit_path, html_path):  # a spec may invoke the CLI twice
            if stale is not None and stale.exists():
                stale.unlink()
        if junit_path:
            args += ["--junit", str(junit_path)]
        if html_path:
            args += ["--html", str(html_path)]
        for item in select:
            args += ["--select", item]
        args += list(extra)
        result = CliRunner().invoke(main, args)
        return RunResult(
            exit_code=result.exit_code,
            output=result.output,
            adapter=adapter,
            junit_path=junit_path,
            html_path=html_path,
            exception=result.exception if not isinstance(result.exception, SystemExit) else None,
        )

    return invoke
