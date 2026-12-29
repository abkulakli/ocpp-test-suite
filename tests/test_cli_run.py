"""``ocpp-test run`` and ``list``: exit codes, setup errors, quota, secrets, scenario roots."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from click.testing import CliRunner
from fake_adapter import PLANS_URL, CsmsBehavior, FakeAdapter
from fake_tunnel import ADDRESS, process_alive

from ocpp_test_suite import adapters, runner
from ocpp_test_suite.adapters import AdapterSetupError, StationSpec
from ocpp_test_suite.cli import main
from ocpp_test_suite.executor import Timing
from ocpp_test_suite.loader import ScenarioFileError
from ocpp_test_suite.model import Scenario, Send
from ocpp_test_suite.profile import Profile

CSMS = "wss://csms.example.test/ocpp"


BOOT_STEP = (
    "  - send: BootNotification\n"
    "    payload: {chargePointVendor: V, chargePointModel: M}\n"
    "    setup: true"
)


def scenario_yaml(
    id_: str,
    *,
    tags: str = "",
    requires: str = "",
    ocpp: str = "1.6",
    steps: str = "  - send: Heartbeat",
) -> str:
    return (
        "\n".join(
            line
            for line in [
                f"id: {id_}",
                "title: A title",
                f'ocpp: "{ocpp}"',
                'spec_refs: ["CORE-1"]',
                "summary: One sentence.",
                tags,
                requires,
                "steps:",
                steps,
            ]
            if line
        )
        + "\n"
    )


def put(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def packaged(tmp_path, monkeypatch) -> Path:
    """An empty stand-in for the packaged scenario root."""
    root = tmp_path / "packaged"
    root.mkdir()
    monkeypatch.setattr(runner, "packaged_root", lambda: root)
    return root


@pytest.fixture
def mine(tmp_path) -> Path:
    root = tmp_path / "mine"
    for name in ("a_first", "b_second", "c_third"):
        steps = BOOT_STEP if name == "b_second" else "  - send: Heartbeat"
        put(root, f"v16/core/{name}.yaml", scenario_yaml(f"v16.core.{name}", steps=steps))
    return root


@pytest.fixture
def cli(tmp_path, monkeypatch, packaged):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OCPP_TEST_PASSWORD", raising=False)
    monkeypatch.delenv("SIMITNOW_API_KEY", raising=False)
    monkeypatch.setattr(runner, "TIMING", Timing(poll_interval=0.01, grace=0.2))

    def invoke(*args: str, behavior: CsmsBehavior | None = None, adapter_name: str = "fake"):
        adapter = FakeAdapter(behavior or CsmsBehavior())
        adapter.name = adapter_name

        def fake_load(name: str):
            if name == adapter_name:
                return adapter
            raise AdapterSetupError(f"Unknown simulator '{name}'. Installed adapters: fake.")

        monkeypatch.setattr(adapters, "load_adapter", fake_load)
        result = CliRunner().invoke(main, list(args))
        return result, adapter

    return invoke


def run_args(scen: Path, *extra: str, junit: Path | None = None) -> list[str]:
    args = [
        "run", "--csms-url", CSMS, "--cp-id", "CP1", "--ocpp", "1.6", "--simulator", "fake",
        "--scenarios-dir", str(scen), "--no-color",
    ]  # fmt: skip
    if junit is not None:
        args += ["--junit", str(junit)]
    return args + list(extra)


def junit_cases(path: Path) -> dict[str, str]:
    root = ET.fromstring(path.read_text())
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    out = {}
    for case in suite.iter("testcase"):
        if case.find("failure") is not None:
            out[case.get("name")] = "fail"
        elif case.find("skipped") is not None:
            out[case.get("name")] = "skipped"
        else:
            out[case.get("name")] = "pass"
    return out


# --- exit codes -----------------------------------------------------------------------


def test_exit_code_matrix(cli, mine, tmp_path):
    ok, _ = cli(*run_args(mine))
    assert ok.exit_code == 0, ok.output
    assert "3 passed, 0 failed" in ok.output

    failing, _ = cli(
        *run_args(mine, "--select", "a_first"),
        behavior=CsmsBehavior(invalid_heartbeat_payload=True),
    )
    assert failing.exit_code == 1, failing.output

    warned, _ = cli(
        *run_args(mine, "--select", "a_first", "--lenient"),
        behavior=CsmsBehavior(invalid_heartbeat_payload=True),
    )
    assert warned.exit_code == 0, warned.output

    setup, _ = cli(
        *run_args(mine, "--select", "b_second"), behavior=CsmsBehavior(boot_status="Rejected")
    )
    assert setup.exit_code == 2, setup.output
    assert "Setup error" in setup.output and "Traceback" not in setup.output


def test_scenarios_run_in_sorted_order_one_station_at_a_time(cli, mine, tmp_path):
    junit = tmp_path / "j.xml"
    result, adapter = cli(*run_args(mine, junit=junit))
    assert result.exit_code == 0, result.output
    assert list(junit_cases(junit)) == [f"v16.core.{n}" for n in ("a_first", "b_second", "c_third")]
    assert len(adapter.opened) == 3 and adapter.max_open == 1 and adapter.open_now == set()


def test_adapter_name_is_the_real_one(cli, mine):
    result, _ = cli(*run_args(mine, "--select", "a_first"), adapter_name="fake")
    assert "adapter fake" in result.output


# --- zero matched and bad input -------------------------------------------------------


def test_zero_matched(cli, mine):
    result, adapter = cli(*run_args(mine, "--select", "no_such_thing"))
    assert result.exit_code == 2
    assert result.output.startswith("Setup error: 0 scenarios matched")
    assert "no scenarios" in result.output.lower()
    assert "Usage:" not in result.output and adapter.open_attempts == 0


def test_zero_matched_when_no_scenarios_exist_at_all(cli):
    result, _ = cli(
        "run", "--csms-url", CSMS, "--cp-id", "CP1", "--ocpp", "2.0.1", "--simulator", "fake"
    )
    assert result.exit_code == 2
    assert "no scenarios" in result.output.lower()


def test_ocpp_must_be_a_known_version(cli, mine):
    result, _ = cli("run", "--csms-url", CSMS, "--cp-id", "C", "--ocpp", "3.0")
    assert result.exit_code == 2 and "Usage:" in result.output  # click's own usage error


def test_unknown_simulator_lists_installed_adapters(mine, packaged):
    args = ["run", "--csms-url", CSMS, "--cp-id", "C", "--ocpp", "1.6", "--simulator", "nosuch"]
    result = CliRunner().invoke(main, args + ["--scenarios-dir", str(mine)])  # real entry points
    assert result.exit_code == 2, result.output
    assert "nosuch" in result.output and "Installed adapters" in result.output
    assert "Traceback" not in result.output and "Usage:" not in result.output


def test_default_simulator_is_simitnow(tmp_path, monkeypatch, mine, packaged):
    seen = []

    def fake_load(name):
        seen.append(name)
        raise AdapterSetupError("stop here")

    monkeypatch.setattr(adapters, "load_adapter", fake_load)
    args = [
        "run",
        "--csms-url",
        CSMS,
        "--cp-id",
        "C",
        "--ocpp",
        "1.6",
        "--scenarios-dir",
        str(mine),
    ]
    result = CliRunner().invoke(main, args)
    assert seen == ["simitnow"] and result.exit_code == 2


def test_profile_problems_are_setup_errors(cli, mine, tmp_path):
    missing, _ = cli(*run_args(mine, "--profile", str(tmp_path / "nope.yaml")))
    assert missing.exit_code == 2 and "nope.yaml" in missing.output
    bad = tmp_path / "bad.yaml"
    bad.write_text("bogus_key: 1\n")
    unknown, _ = cli(*run_args(mine, "--profile", str(bad)))
    assert unknown.exit_code == 2 and "bogus_key" in unknown.output


def test_broken_scenario_file_is_a_setup_error(cli, tmp_path):
    scen = tmp_path / "broken"
    put(scen, "v16/core/broken.yaml", "id: [unclosed\n")
    result, _ = cli(*run_args(scen))
    assert result.exit_code == 2 and "broken.yaml" in result.output
    assert "Traceback" not in result.output


# --- credentials ----------------------------------------------------------------------


def specs_of(adapter: FakeAdapter) -> list[StationSpec]:
    return adapter.specs


def test_password_from_env(cli, mine, monkeypatch):
    monkeypatch.setenv("OCPP_TEST_PASSWORD", "pw-env-1")
    result, adapter = cli(*run_args(mine, "--select", "a_first"))
    assert result.exit_code == 0, result.output
    assert specs_of(adapter)[0].password == "pw-env-1"


def test_password_flag_overrides_env_and_profile_security_profile(cli, mine, tmp_path, monkeypatch):
    monkeypatch.setenv("OCPP_TEST_PASSWORD", "pw-env-1")
    profile = tmp_path / "p.yaml"
    profile.write_text("security_profile: 1\n")
    result, adapter = cli(
        *run_args(mine, "--select", "a_first", "--profile", str(profile), "--password", "pw-flag")
    )
    spec = specs_of(adapter)[0]
    assert spec.password == "pw-flag" and spec.security_profile == 1
    result, adapter = cli(
        *run_args(mine, "--select", "a_first", "--profile", str(profile), "--security-profile", "2")
    )
    assert specs_of(adapter)[0].security_profile == 2


def test_secrets_never_reach_reports(cli, mine, tmp_path, monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_KEY", "sk-key-abc-123")
    junit, html = tmp_path / "j.xml", tmp_path / "r.html"
    result, _ = cli(
        *run_args(
            mine,
            "--select",
            "a_first",
            "--password",
            "pw-Secret-9",
            "--junit",
            str(junit),
            "--html",
            str(html),
        ),
        behavior=CsmsBehavior(leak_secrets=True, invalid_heartbeat_payload=True),
    )
    assert result.exit_code == 1, result.output
    for text in (result.output, junit.read_text(), html.read_text()):
        assert "pw-Secret-9" not in text and "sk-key-abc-123" not in text


# --- an aborted run -------------------------------------------------------------------


def test_setup_error_mid_run_keeps_results_and_writes_reports(cli, mine, tmp_path):
    junit, html = tmp_path / "j.xml", tmp_path / "r.html"
    adapter_behavior = CsmsBehavior(boot_status="Rejected")  # b_second cannot boot
    result, adapter = cli(
        *run_args(mine, "--junit", str(junit), "--html", str(html)), behavior=adapter_behavior
    )
    assert result.exit_code == 2, result.output
    assert len(adapter.opened) == 2, "the run stops at the first setup error"
    assert list(junit_cases(junit).values()) == ["pass"], "only the finished scenario is reported"
    assert junit.exists() and html.exists()
    cases = junit_cases(junit)
    assert "fail" not in cases.values(), "the scenarios that never ran are not reported as failed"
    assert "Setup error" in result.output


def test_report_paths_are_checked_before_the_run(cli, mine, tmp_path):
    blocker = tmp_path / "plain-file"
    blocker.write_text("x")
    result, adapter = cli(*run_args(mine, "--junit", str(blocker / "j.xml")))
    assert result.exit_code == 2, result.output
    assert "cannot write the report" in result.output
    assert adapter.open_attempts == 0, "nothing ran before the report path was found unusable"
    assert "passed" not in result.output


def test_a_missing_report_directory_is_created_before_the_run(cli, mine, tmp_path):
    junit, html = tmp_path / "out" / "a" / "j.xml", tmp_path / "out" / "b" / "r.html"
    result, _ = cli(*run_args(mine, "--junit", str(junit), "--html", str(html)))
    assert result.exit_code == 0, result.output
    assert junit.exists() and html.exists()


# --- quota ----------------------------------------------------------------------------


def test_quota_keeps_finished_results(cli, mine, tmp_path):
    junit = tmp_path / "j.xml"
    result, adapter = cli(
        *run_args(mine, junit=junit), behavior=CsmsBehavior(quota_after_stations=1)
    )
    assert result.exit_code == 2, result.output
    assert result.output.count(PLANS_URL) == 1
    assert list(junit_cases(junit).values()) == ["pass", "skipped", "skipped"]
    assert "quota" in junit.read_text().lower()
    assert len(adapter.opened) == 1 and adapter.open_attempts == 2


def test_quota_on_the_first_station(cli, mine, tmp_path):
    junit = tmp_path / "j.xml"
    result, adapter = cli(
        *run_args(mine, junit=junit), behavior=CsmsBehavior(quota_after_stations=0)
    )
    assert result.exit_code == 2
    assert set(junit_cases(junit).values()) == {"skipped"} and adapter.opened == []


# --- scenario roots -------------------------------------------------------------------


def test_packaged_and_user_roots_are_merged_and_sorted(cli, mine, packaged, tmp_path):
    put(packaged, "v16/core/b_between.yaml", scenario_yaml("v16.core.b_between"))
    junit = tmp_path / "j.xml"
    result, _ = cli(*run_args(mine, junit=junit))
    assert result.exit_code == 0, result.output
    assert list(junit_cases(junit)) == [
        "v16.core.a_first", "v16.core.b_between", "v16.core.b_second", "v16.core.c_third",
    ]  # fmt: skip


def test_duplicate_ids_across_roots_are_a_setup_error(cli, mine, packaged):
    put(packaged, "v16/core/a_first.yaml", scenario_yaml("v16.core.a_first"))
    result, _ = cli(*run_args(mine))
    assert result.exit_code == 2 and "duplicate" in result.output.lower()


@pytest.mark.parametrize("shared_is_packaged", [True, False])
def test_a_duplicate_across_roots_says_which_file_is_shared(packaged, tmp_path, shared_is_packaged):
    other = tmp_path / "other"
    shared_root, own_root = (packaged, other) if shared_is_packaged else (other, packaged)
    text = scenario_yaml("v201.core.h", ocpp="2.0.1").replace("steps:", 'also: ["2.1"]\nsteps:')
    put(shared_root, "v201/core/h.yaml", text)
    put(own_root, "v21/core/h.yaml", scenario_yaml("v21.core.h", ocpp="2.1"))
    with pytest.raises(ScenarioFileError, match="duplicate scenario id") as info:
        runner.collect_scenarios("2.1", scenarios_dir=other)
    shared = f'{shared_root / "v201/core/h.yaml"} (through its also: ["2.1"])'
    own = str(own_root / "v21/core/h.yaml")
    # The file of the second root comes first in the message.
    first, second = (own, shared) if shared_is_packaged else (shared, own)
    assert str(info.value).startswith(f"{first}: ")
    assert str(info.value).endswith(f"also defined in {second}")


def test_select_and_tag_filters(cli, tmp_path):
    scen = tmp_path / "s"
    put(scen, "v16/core/one.yaml", scenario_yaml("v16.core.one", tags="tags: [smoke]"))
    put(scen, "v16/core/two.yaml", scenario_yaml("v16.core.two"))
    result, adapter = cli(*run_args(scen, "--tag", "smoke"))
    assert result.exit_code == 0 and len(adapter.opened) == 1
    result, adapter = cli(*run_args(scen, "--select", "one", "--select", "two"))
    assert len(adapter.opened) == 2


def test_unmet_profile_requirement_skips(cli, tmp_path):
    scen = tmp_path / "s"
    put(
        scen,
        "v16/core/needs.yaml",
        scenario_yaml("v16.core.needs", requires="requires: [id_token.valid]"),
    )
    result, adapter = cli(*run_args(scen))
    assert result.exit_code == 0 and "1 skipped" in result.output and adapter.opened == []


# --- list -----------------------------------------------------------------------------


def test_list_offline(tmp_path, monkeypatch, mine, packaged):
    def boom(name):
        raise AssertionError("list must not load an adapter")

    monkeypatch.setattr(adapters, "load_adapter", boom)
    scen = tmp_path / "s"
    put(
        scen,
        "v16/core/one.yaml",
        scenario_yaml(
            "v16.core.one", tags="tags: [smoke]", requires="requires: [hooks.remote_start]"
        ),
    )
    result = CliRunner().invoke(main, ["list", "--ocpp", "1.6", "--scenarios-dir", str(scen)])
    assert result.exit_code == 0, result.output
    out = result.output
    for needle in ("v16.core.one", "smoke", "hooks.remote_start", "send", "frames", "CORE-1"):
        assert needle in out, out
    tagged = CliRunner().invoke(
        main, ["list", "--ocpp", "1.6", "--scenarios-dir", str(scen), "--tag", "nope"]
    )
    assert tagged.exit_code == 0 and "v16.core.one" not in tagged.output
    assert "0 scenarios" in tagged.output


def test_list_reports_broken_files_as_setup_error(tmp_path, packaged):
    scen = tmp_path / "s"
    put(scen, "v16/core/broken.yaml", "id: [unclosed\n")
    result = CliRunner().invoke(main, ["list", "--ocpp", "1.6", "--scenarios-dir", str(scen)])
    assert result.exit_code == 2 and "broken.yaml" in result.output


# --- run_suite ------------------------------------------------------------------------


def make(sid: str) -> Scenario:
    return Scenario(
        sid,
        "T",
        "1.6",
        ("X",),
        "s",
        (),
        (),
        frozenset({"send", "frames"}),
        (Send("Heartbeat"),),
        Path("x.yaml"),
    )


async def test_run_suite_marks_rest_skipped_on_quota():
    adapter = FakeAdapter(CsmsBehavior(quota_after_stations=1))
    spec = StationSpec(CSMS, "CP1", "1.6", None, 0, {})
    outcome = await runner.run_suite(
        adapter, spec, Profile(), [make("v16.a"), make("v16.b"), make("v16.c")], False,
        timing=Timing(poll_interval=0.01, grace=0.2),
    )  # fmt: skip
    assert [r.status for r in outcome.results] == ["pass", "skipped", "skipped"]
    assert outcome.plans_url == PLANS_URL and "quota" in (outcome.setup_error or "").lower()
    assert all("quota" in r.reason.lower() for r in outcome.results[1:])


async def test_run_suite_stops_on_setup_error_without_reporting_the_rest():
    adapter = FakeAdapter(CsmsBehavior(reachable=False))
    spec = StationSpec(CSMS, "CP1", "1.6", None, 0, {})
    outcome = await runner.run_suite(
        adapter, spec, Profile(), [make("v16.a"), make("v16.b")], False
    )
    assert outcome.results == [] and outcome.plans_url is None and outcome.setup_error
    assert adapter.open_attempts == 1


# --- a mistyped --scenarios-dir -------------------------------------------------------


@pytest.mark.parametrize("command", ["run", "list"])
def test_missing_scenarios_dir_is_a_setup_error(cli, tmp_path, command):
    gone = tmp_path / "nonexistent"
    if command == "run":
        result, _ = cli(*run_args(gone))
    else:
        result, _ = cli("list", "--ocpp", "1.6", "--scenarios-dir", str(gone))
    assert result.exit_code == 2, result.output
    assert f"Setup error: Scenarios directory not found: {gone}" in result.output
    assert "Usage:" not in result.output


@pytest.mark.parametrize("command", ["run", "list"])
def test_scenarios_dir_without_version_subdirectory_is_a_setup_error(cli, tmp_path, command):
    wrong = tmp_path / "wrong"
    put(wrong, "core/heartbeat.yaml", scenario_yaml("v16.core.heartbeat"))  # missing v16/
    if command == "run":
        result, _ = cli(*run_args(wrong))
    else:
        result, _ = cli("list", "--ocpp", "1.6", "--scenarios-dir", str(wrong))
    assert result.exit_code == 2, result.output
    assert f"Scenarios directory {wrong} has no v16/, v201/ or v21/ subdirectory" in result.output


def test_ocpp_2_1_is_a_known_version(cli, tmp_path):
    other = tmp_path / "other"
    put(other, "v21/core/h.yaml", scenario_yaml("v21.core.h", ocpp="2.1"))
    result = CliRunner().invoke(main, ["list", "--ocpp", "2.1", "--scenarios-dir", str(other)])
    assert result.exit_code == 0, result.output
    assert "v21.core.h" in result.output and "1 scenario" in result.output


def test_a_scenarios_dir_with_only_v201_can_add_2_1_scenarios(cli, tmp_path):
    other = tmp_path / "other"
    text = scenario_yaml("v201.core.h", ocpp="2.0.1").replace("steps:", 'also: ["2.1"]\nsteps:')
    put(other, "v201/core/h.yaml", text)
    result = CliRunner().invoke(main, ["list", "--ocpp", "2.1", "--scenarios-dir", str(other)])
    assert result.exit_code == 0, result.output
    assert "v21.core.h" in result.output and "1 scenario" in result.output


def test_scenarios_dir_with_only_the_other_version_is_fine(cli, tmp_path):
    other = tmp_path / "other"
    put(other, "v201/core/h.yaml", scenario_yaml("v201.core.h", ocpp="2.0.1"))
    result = CliRunner().invoke(main, ["list", "--ocpp", "1.6", "--scenarios-dir", str(other)])
    assert result.exit_code == 0 and "0 scenarios" in result.output


# --- what the command hands to the report -----------------------------------------------


@pytest.fixture
def seen_by_report(monkeypatch):
    """Record the (secrets, color) the command passes to the terminal report."""
    from ocpp_test_suite import cli as cli_module

    seen = []
    real = cli_module.render_terminal

    def spy(results, meta, color):
        seen.append((meta.secrets, color))
        return real(results, meta, color)

    monkeypatch.setattr(cli_module, "render_terminal", spy)
    return seen


@pytest.mark.parametrize(
    ("args", "env", "expected"),
    [
        ((), None, ()),
        (("--password", "pw"), None, ("pw",)),
        (("--password", "pw"), "key", ("pw", "key")),
        ((), "key", ("key",)),
        (("--password", ""), "", ()),
    ],
)
def test_only_secrets_that_are_set_are_redacted(
    cli, mine, seen_by_report, monkeypatch, args, env, expected
):
    if env is not None:
        monkeypatch.setenv("SIMITNOW_API_KEY", env)
    result, _ = cli(*run_args(mine, "--select", "a_first", *args))
    assert result.exit_code == 0, result.output
    assert seen_by_report == [(expected, False)]


@pytest.mark.parametrize(
    ("tty", "no_color", "color"),
    [(True, False, True), (True, True, False), (False, False, False), (False, True, False)],
)
def test_color_needs_a_terminal_and_no_no_color_flag(
    cli, mine, seen_by_report, monkeypatch, tty, no_color, color
):
    from types import SimpleNamespace

    from ocpp_test_suite import cli as cli_module

    monkeypatch.setattr(
        cli_module, "sys", SimpleNamespace(stdout=SimpleNamespace(isatty=lambda: tty))
    )
    args = [a for a in run_args(mine, "--select", "a_first") if a != "--no-color"]
    result, _ = cli(*args, *(["--no-color"] if no_color else []))
    assert result.exit_code == 0, result.output
    assert [c for _, c in seen_by_report] == [color]


# --- --tunnel -------------------------------------------------------------------------------

LOCAL_CSMS = "ws://localhost:9000/ocpp"
TUNNEL_HOST = ADDRESS.removeprefix("https://")


def tunnel_args(scen: Path, *extra: str, csms: str = LOCAL_CSMS) -> list[str]:
    args = run_args(scen, "--tunnel", *extra)
    args[args.index(CSMS)] = csms
    return args


def test_tunnel_runs_against_the_public_url(cli, mine, fake_tunnel):
    fake_tunnel.install("normal")
    result, adapter = cli(*tunnel_args(mine))
    assert result.exit_code == 0, result.output
    assert {spec.csms_url for spec in adapter.specs} == {f"wss://{TUNNEL_HOST}/ocpp"}
    assert not process_alive(fake_tunnel.pid)


def test_report_shows_the_typed_url_not_the_tunnel_address(cli, mine, fake_tunnel, tmp_path):
    fake_tunnel.install("normal")
    junit = tmp_path / "tunnel.xml"
    result, _ = cli(*tunnel_args(mine, "--junit", str(junit)))
    assert result.exit_code == 0, result.output
    assert LOCAL_CSMS in result.stdout
    assert "trycloudflare" not in result.stdout
    assert "trycloudflare" not in junit.read_text()


def test_notice_goes_to_stderr_with_the_exposure_reminder(cli, mine, fake_tunnel):
    fake_tunnel.install("normal")
    result, _ = cli(*tunnel_args(mine))
    assert "reachable from the internet" in result.stderr
    assert TUNNEL_HOST in result.stderr
    assert "reachable from the internet" not in result.stdout


def test_tunnel_with_a_public_url_exits_2_without_starting_anything(cli, mine, fake_tunnel):
    fake_tunnel.install("normal")
    result, adapter = cli(*tunnel_args(mine, csms="wss://csms.example.test/ocpp"))
    assert result.exit_code == 2
    assert "no tunnel needed" in result.output
    assert not fake_tunnel.started and adapter.open_attempts == 0


def test_tunnel_with_a_tls_local_url_exits_2(cli, mine, fake_tunnel):
    fake_tunnel.install("normal")
    result, _ = cli(*tunnel_args(mine, csms="wss://localhost:9443/ocpp"))
    assert result.exit_code == 2
    assert "ws://" in result.output and not fake_tunnel.started


@pytest.mark.parametrize("problem", ["no_match", "bad_profile", "bad_report_path", "bad_simulator"])
def test_doomed_runs_do_not_start_a_tunnel(cli, mine, fake_tunnel, tmp_path, problem):
    fake_tunnel.install("normal")
    extra: list[str] = []
    if problem == "no_match":
        extra = ["--select", "no_such_thing"]
    elif problem == "bad_profile":
        extra = ["--profile", str(tmp_path / "nope.yaml")]
    elif problem == "bad_report_path":
        blocker = tmp_path / "blocker"
        blocker.write_text("a file, not a directory")
        extra = ["--junit", str(blocker / "j.xml")]
    else:
        extra = ["--simulator", "nosuch"]
    args = tunnel_args(mine, *extra)
    result, _ = cli(*args)
    assert result.exit_code == 2, result.output
    assert not fake_tunnel.started


def test_tunnel_failure_is_a_setup_error(cli, mine, fake_tunnel, monkeypatch):
    from ocpp_test_suite import tunnel as tunnel_module

    fake_tunnel.install("silent")
    monkeypatch.setattr(tunnel_module, "START_TIMEOUT", 0.3)
    result, adapter = cli(*tunnel_args(mine))
    assert result.exit_code == 2
    assert "Setup error:" in result.output and "no address within 0.3 seconds" in result.output
    assert "Traceback" not in result.output and adapter.open_attempts == 0
    assert not process_alive(fake_tunnel.pid)


def test_missing_tunnel_program_is_a_setup_error(cli, mine, monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent-dir")
    result, _ = cli(*tunnel_args(mine))
    assert result.exit_code == 2
    assert "cloudflared" in result.output and "docs/tunnel.md" in result.output


def test_warning_when_the_tunnel_program_stops_during_the_run(cli, mine, fake_tunnel, monkeypatch):
    import os
    import signal
    import time

    fake_tunnel.install("normal")
    adapter_class_open = FakeAdapter.open_station

    async def kill_tunnel_then_open(self, spec):
        os.kill(fake_tunnel.pid, signal.SIGKILL)
        time.sleep(0.3)  # let the kill land before the run ends and the CLI looks
        return await adapter_class_open(self, spec)

    monkeypatch.setattr(FakeAdapter, "open_station", kill_tunnel_then_open)
    result, _ = cli(*tunnel_args(mine, "--select", "a_first"))
    assert "tunnel program stopped during the run" in result.stderr


def test_run_without_the_flag_starts_no_program_and_keeps_the_typed_url(cli, mine, fake_tunnel):
    fake_tunnel.install("normal")
    result, adapter = cli(*run_args(mine))
    assert result.exit_code == 0, result.output
    assert {spec.csms_url for spec in adapter.specs} == {CSMS}
    assert not fake_tunnel.started


def test_setup_error_text_shows_the_typed_url_not_the_tunnel_address(
    cli, mine, fake_tunnel, tmp_path
):
    fake_tunnel.install("normal")
    junit = tmp_path / "setup-error.xml"
    html = tmp_path / "setup-error.html"
    result, _ = cli(
        *tunnel_args(mine, "--junit", str(junit), "--html", str(html)),
        behavior=CsmsBehavior(reachable=False),
    )
    assert result.exit_code == 2, result.output
    assert f"could not reach the CSMS at {LOCAL_CSMS}" in result.stdout
    for text in (result.stdout, junit.read_text(), html.read_text()):
        assert "trycloudflare" not in text


def test_adapter_readiness_is_checked_before_the_tunnel_opens(cli, mine, fake_tunnel, monkeypatch):
    fake_tunnel.install("normal")

    def not_ready(self):
        raise AdapterSetupError("SIMITNOW_API_KEY is not set.")

    monkeypatch.setattr(FakeAdapter, "check_ready", not_ready, raising=False)
    result, adapter = cli(*tunnel_args(mine))
    assert result.exit_code == 2
    assert "SIMITNOW_API_KEY is not set" in result.output
    assert not fake_tunnel.started and adapter.open_attempts == 0


def test_readiness_is_not_checked_on_a_run_without_the_flag(cli, mine, monkeypatch):
    calls = []
    monkeypatch.setattr(FakeAdapter, "check_ready", lambda self: calls.append(1), raising=False)
    result, _ = cli(*run_args(mine, "--select", "a_first"))
    assert result.exit_code == 0, result.output
    assert calls == []


def test_a_scenario_that_needs_a_feature_is_skipped_and_named(cli, tmp_path):
    scen = tmp_path / "s"
    put(
        scen,
        "v16/core/needs.yaml",
        scenario_yaml("v16.core.needs", requires="requires: [features.ev_schedules]"),
    )
    result, adapter = cli(*run_args(scen))
    assert result.exit_code == 0 and "1 skipped" in result.output and adapter.opened == []
    assert "Skipped scenarios need: features.ev_schedules\n" in result.output
