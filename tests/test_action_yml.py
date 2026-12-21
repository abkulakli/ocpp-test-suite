"""action.yml: every input maps to a real CLI flag, and the entrypoint passes it on."""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import click
import pytest
import yaml

from ocpp_test_suite.cli import main

REPO = Path(__file__).resolve().parents[1]
ACTION = yaml.safe_load((REPO / "action.yml").read_text(encoding="utf-8"))
ENTRYPOINT = REPO / "docker" / "action-entrypoint.sh"

#: Input name -> the ``ocpp-test run`` flag it feeds.
FLAGS = {
    "csms-url": "--csms-url",
    "cp-id": "--cp-id",
    "ocpp": "--ocpp",
    "simulator": "--simulator",
    "profile": "--profile",
    "select": "--select",
    "tag": "--tag",
    "lenient": "--lenient",
    "security-profile": "--security-profile",
    "junit": "--junit",
    "html": "--html",
}
#: Secrets are never inputs: the CLI reads them from the environment.
SECRET_ENV = {"SIMITNOW_API_KEY", "OCPP_TEST_PASSWORD"}


def _run_params() -> dict[str, click.Parameter]:
    run = main.commands["run"]
    return {opt: p for p in run.params for opt in p.opts}


def test_action_declares_exactly_the_documented_inputs():
    assert set(ACTION["inputs"]) == set(FLAGS)


@pytest.mark.parametrize("name", sorted(FLAGS))
def test_input_maps_to_a_cli_flag(name):
    params = _run_params()
    assert FLAGS[name] in params, f"{name}: ocpp-test run has no {FLAGS[name]}"


@pytest.mark.parametrize("name", sorted(FLAGS))
def test_required_inputs_match_required_flags(name):
    param = _run_params()[FLAGS[name]]
    declared = bool(ACTION["inputs"][name].get("required", False))
    assert declared == bool(param.required), f"{name}: required differs from the CLI flag"


def test_every_input_has_a_description():
    for name, spec in ACTION["inputs"].items():
        assert spec.get("description"), f"{name} has no description"


def test_secrets_are_environment_variables_not_inputs():
    assert not any("key" in name or "password" in name for name in ACTION["inputs"])
    password = _run_params()["--password"]
    assert password.envvar == "OCPP_TEST_PASSWORD"
    assert SECRET_ENV == {"SIMITNOW_API_KEY", password.envvar}
    # The environment variable names are documented where the user reads about the action.
    description = ACTION["description"] + (REPO / "action.yml").read_text(encoding="utf-8")
    for var in SECRET_ENV:
        assert var in description


def test_action_runs_the_published_action_image():
    runs = ACTION["runs"]
    assert runs["using"] == "docker"
    assert runs["image"] == "docker://ghcr.io/abkulakli/ocpp-test-suite:1-action"
    release = (REPO / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "-action" in release and "target: action" in release


def test_entrypoint_script_names_every_flag():
    text = ENTRYPOINT.read_text(encoding="utf-8")
    for name, flag in FLAGS.items():
        assert flag in text, f"the entrypoint never passes {flag}"
        assert re.search(rf"(input|words) {re.escape(name.upper())}\b", text), name


# -- behaviour of the entrypoint script ---------------------------------------------------


@pytest.fixture
def invoke(tmp_path):
    """Run the entrypoint with a stand-in ``ocpp-test`` that records its arguments."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "ocpp-test"
    fake.write_text(
        "#!/bin/sh\n"
        'for a in "$@"; do printf "%s\\n" "$a"; done > "$ARGS_FILE"\n'
        'exit "${FAKE_EXIT:-0}"\n'
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    args_file = tmp_path / "args.txt"

    def go(inputs: dict[str, str], fake_exit: int = 0):
        env = {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "ARGS_FILE": str(args_file),
            "FAKE_EXIT": str(fake_exit),
            **{f"INPUT_{k.upper()}": v for k, v in inputs.items()},
        }
        proc = subprocess.run(
            ["bash", str(ENTRYPOINT)], env=env, cwd=tmp_path, capture_output=True, text=True
        )
        args = args_file.read_text().splitlines() if args_file.exists() else None
        return proc, args

    return go


REQUIRED = {"csms-url": "wss://csms.example.test/ocpp", "cp-id": "CP-1", "ocpp": "1.6"}


def test_required_inputs_only(invoke):
    proc, args = invoke(REQUIRED)
    assert proc.returncode == 0, proc.stderr
    assert args[0] == "run"
    assert args[1:] == [
        "--csms-url",
        "wss://csms.example.test/ocpp",
        "--cp-id",
        "CP-1",
        "--ocpp",
        "1.6",
    ]


def test_the_ocpp_input_passes_2_1_on_and_the_cli_accepts_it(invoke):
    proc, args = invoke({**REQUIRED, "ocpp": "2.1"})
    assert proc.returncode == 0, proc.stderr
    assert args[args.index("--ocpp") + 1] == "2.1"
    choices = _run_params()["--ocpp"].type.choices
    assert "2.1" in choices
    description = ACTION["inputs"]["ocpp"]["description"]
    assert all(version in description for version in choices)


def test_empty_optional_inputs_add_no_flags(invoke):
    inputs = {**REQUIRED, **{name: "" for name in FLAGS if name not in REQUIRED}}
    proc, args = invoke(inputs)
    assert proc.returncode == 0, proc.stderr
    assert args == ["run", "--csms-url", REQUIRED["csms-url"], "--cp-id", "CP-1", "--ocpp", "1.6"]


def test_every_optional_input_becomes_its_flag(invoke, tmp_path):
    inputs = {
        **REQUIRED,
        "simulator": "other",
        "profile": "ocpp-test.yaml",
        "select": "heartbeat, boot",
        "tag": "core\nremote",
        "lenient": "true",
        "security-profile": "1",
        "junit": "out/junit.xml",
        "html": "out/report.html",
    }
    proc, args = invoke(inputs)
    assert proc.returncode == 0, proc.stderr
    pairs = [(args[i], args[i + 1]) for i in range(1, len(args) - 1) if args[i].startswith("--")]
    for flag, value in [
        ("--simulator", "other"),
        ("--profile", "ocpp-test.yaml"),
        ("--select", "heartbeat"),
        ("--select", "boot"),
        ("--tag", "core"),
        ("--tag", "remote"),
        ("--security-profile", "1"),
        ("--junit", "out/junit.xml"),
        ("--html", "out/report.html"),
    ]:
        assert (flag, value) in pairs, f"{flag} {value} missing from {args}"
    assert "--lenient" in args
    # The report directories exist before the CLI writes into them.
    assert (tmp_path / "out").is_dir()


@pytest.mark.parametrize("value", ["false", "", "False"])
def test_lenient_false_adds_no_flag(invoke, value):
    _, args = invoke({**REQUIRED, "lenient": value})
    assert "--lenient" not in args


def test_exit_code_of_the_cli_is_the_exit_code_of_the_action(invoke):
    for code in (0, 1, 2):
        proc, _ = invoke(REQUIRED, fake_exit=code)
        assert proc.returncode == code


def test_values_are_not_glob_expanded_or_split(invoke, tmp_path):
    (tmp_path / "a.txt").write_text("")
    _, args = invoke({**REQUIRED, "profile": "my profile.yaml", "select": "*"})
    assert args[args.index("--profile") + 1] == "my profile.yaml"
    assert "a.txt" not in args
