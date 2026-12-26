"""The commands and defaults the README, the docs and the CI files state are the real ones.

Each test reads a file a user or a maintainer follows and holds it against the code, so a typo
in a flag, a default or a threshold fails here and not in someone's terminal.
"""

from __future__ import annotations

import importlib
import re
import shlex
from dataclasses import fields
from pathlib import Path

import click
import yaml

from ocpp_test_suite import adapters
from ocpp_test_suite.adapters.simitnow import PLANS_URL
from ocpp_test_suite.cli import main
from ocpp_test_suite.profile import Profile

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

REPO = Path(__file__).resolve().parents[1]
README = (REPO / "README.md").read_text(encoding="utf-8")
PROJECT = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
ACTION = yaml.safe_load((REPO / "action.yml").read_text(encoding="utf-8"))


def _bash_commands(text: str) -> list[list[str]]:
    """Every command in the ```bash blocks, backslash continuations joined, as shell words."""
    commands = []
    for block in re.findall(r"```bash\n(.*?)```", text, flags=re.S):
        joined = re.sub(r"\\\n\s*", " ", block)
        commands += [shlex.split(line) for line in joined.splitlines() if line.strip()]
    return commands


def _accepts(args: list[str]) -> None:
    """Parse ``args`` with the real ``ocpp-test`` command; unknown or missing options raise."""
    command = main.commands[args[0]]
    command.make_context(args[0], args[1:])


# -- README commands ------------------------------------------------------------------------------


def test_every_ocpp_test_command_in_the_readme_parses():
    commands = [c for c in _bash_commands(README) if c[0] == "ocpp-test"]
    assert len(commands) >= 1
    for command in commands:
        _accepts(command[1:])


TUNNEL_GUIDE = (REPO / "docs" / "tunnel.md").read_text(encoding="utf-8")


def test_the_tunnel_guide_leads_with_the_flag():
    assert "ocpp-test run --tunnel" in TUNNEL_GUIDE
    assert TUNNEL_GUIDE.index("ocpp-test run --tunnel") < TUNNEL_GUIDE.index(
        "Using a tunnel by hand"
    )
    text = " ".join(TUNNEL_GUIDE.split())
    assert "The Docker image and the GitHub Action do not have the flag" in text


def test_every_ocpp_test_command_in_the_tunnel_guide_parses():
    commands = [c for c in _bash_commands(TUNNEL_GUIDE) if c[0] == "ocpp-test"]
    assert len(commands) >= 2  # the flag example and the by-hand example
    for command in commands:
        _accepts(command[1:])


def test_the_readme_points_to_the_tunnel_flag():
    section = README.split("## Reaching your CSMS")[1].split("## Results")[0]
    assert "--tunnel" in section


def test_the_pip_quickstart_names_the_real_flags_and_a_known_version():
    pip_block = README.split("### pip")[1].split("### Docker")[0]
    runs = [c for c in _bash_commands(pip_block) if c[:2] == ["ocpp-test", "run"]]
    assert len(runs) == 2, "one per simulator"
    for run in runs:
        flags = {a for a in run if a.startswith("--")}
        assert flags == {"--simulator", "--csms-url", "--cp-id", "--ocpp"}
        assert run[run.index("--ocpp") + 1] in ("1.6", "2.0.1", "2.1")


def test_the_docker_quickstart_mounts_the_images_working_directory():
    docker_block = README.split("### Docker")[1].split("### GitHub Action")[0]
    image = "ghcr.io/abkulakli/ocpp-test-suite:"
    commands = [c for c in _bash_commands(docker_block) if any(a.startswith(image) for a in c)]
    needs = {"ocpp-cp-simulator": "OCPP_CP_SIMULATOR_URL", "simitnow": "SIMITNOW_API_KEY"}
    assert len(commands) == len(needs)
    dockerfile = (REPO / "Dockerfile").read_text(encoding="utf-8")
    final_stage = dockerfile.split("FROM base AS cli")[1]
    workdir = re.search(r"^WORKDIR (\S+)", final_stage, flags=re.M).group(1)
    for command, (simulator, variable) in zip(commands, needs.items(), strict=True):
        image_index = next(i for i, a in enumerate(command) if a.startswith(image))
        assert command[command.index("-v") + 1] == f"$PWD:{workdir}"
        assert command[command.index("-e") + 1].split("=")[0] == variable
        args = command[image_index + 1 :]
        assert args[args.index("--simulator") + 1] == simulator
        _accepts(args)  # what follows the image is an ocpp-test command line


def test_the_readme_action_snippets_use_only_real_inputs():
    section = README.split("### GitHub Action")[1].split("\n## ")[0]
    jobs = [
        next(iter(yaml.safe_load(block)["jobs"].values()))
        for block in re.findall(r"```yaml\n(.*?)```", section, flags=re.S)
    ]
    required = {name for name, spec in ACTION["inputs"].items() if spec.get("required")}
    steps = {}
    for job in jobs:
        (step,) = job["steps"]
        assert step["uses"].startswith("abkulakli/ocpp-test-suite@v")
        assert required <= set(step["with"]) <= set(ACTION["inputs"])
        steps[step["with"]["simulator"]] = (job, step)
    assert set(steps) == {"ocpp-cp-simulator", "simitnow"}
    assert "SIMITNOW_API_KEY" in steps["simitnow"][1]["env"]
    job, step = steps["ocpp-cp-simulator"]
    (service,) = job["services"]
    assert step["env"]["OCPP_CP_SIMULATOR_URL"] == f"http://{service}:9700"


# -- docs/profile.md defaults ---------------------------------------------------------------------


def _profile_doc_defaults() -> dict[str, str]:
    doc = (REPO / "docs" / "profile.md").read_text(encoding="utf-8")
    table = doc.split("## Keys")[1].split("\n## ")[0]
    return {
        key: default.strip()
        for key, default in re.findall(r"^\| `(\w+)` \| ([^|]+) \|", table, flags=re.M)
    }


def test_the_documented_defaults_are_the_defaults_in_the_code():
    documented = _profile_doc_defaults()
    profile = Profile()
    assert set(documented) == {f.name for f in fields(profile)}
    for name in (
        "connector_id",
        "evse_id",
        "expected_boot_status",
        "default_timeout",
        "hooks_timeout",
        "security_profile",
        "id_token_type",
    ):
        value = getattr(profile, name)
        text = f"{value:g}" if isinstance(value, float) else str(value)
        assert documented[name] == f"`{text}`", name
    for name in ("id_tokens", "hooks"):
        assert getattr(profile, name) == {} and documented[name] == "none", name
    for key, value in profile.station.items():
        assert f"{key} `{value}`" in documented["station"]


# -- CI and release configuration -----------------------------------------------------------------


def _workflow_commands(name: str) -> list[str]:
    workflow = yaml.safe_load((REPO / ".github" / "workflows" / name).read_text())
    return [
        step["run"]
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if "run" in step
    ]


def test_ci_and_release_hold_the_branch_coverage_bar_the_repo_promises():
    claude = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
    assert "--cov-fail-under=80" in claude
    for name in ("ci.yml", "release.yml"):
        tests = [c for c in _workflow_commands(name) if c.startswith("pytest")]
        assert len(tests) == 1, name
        assert "--cov-fail-under=80" in tests[0], name
        assert "--cov-branch" in tests[0] and "--cov=ocpp_test_suite" in tests[0], name


def test_ci_and_release_run_lint_and_the_coverage_matrix_check():
    for name in ("ci.yml", "release.yml"):
        commands = _workflow_commands(name)
        assert "ruff check ." in commands, name
        assert "ocpp-test coverage --check" in commands, name


def test_ci_tests_the_oldest_and_the_newest_python_the_package_supports():
    workflow = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text())
    versions = workflow["jobs"]["test"]["strategy"]["matrix"]["python-version"]
    assert PROJECT["project"]["requires-python"] == ">=3.10"
    assert "3.10" in versions and "3.14" in versions


# -- entry points ---------------------------------------------------------------------------------


def _resolve(target: str):
    module, _, attribute = target.partition(":")
    return getattr(importlib.import_module(module), attribute)


def test_the_console_script_in_pyproject_is_the_command_group():
    target = PROJECT["project"]["scripts"]["ocpp-test"]
    assert _resolve(target) is main
    assert isinstance(main, click.Group)


def test_the_adapter_entry_points_in_pyproject_resolve_to_adapter_classes():
    declared = PROJECT["project"]["entry-points"][adapters.ENTRY_POINT_GROUP]
    assert set(declared) == {"simitnow", "ocpp-cp-simulator"}
    for name, target in declared.items():
        cls = _resolve(target)
        assert isinstance(cls(), adapters.Adapter), name
        assert cls().name == name


# -- the link the quota message gives -------------------------------------------------------------


def test_the_plans_link_is_the_pricing_anchor_on_the_simitnow_site():
    assert PLANS_URL == "https://www.simitnow.com/#pricing"
