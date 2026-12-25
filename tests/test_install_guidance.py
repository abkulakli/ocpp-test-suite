"""The install guidance works on a machine that is not the maintainer's.

A user who follows the README must not meet an install error that the README never mentioned:
an older system Python, or a distribution that refuses a plain ``pip install`` into its own
Python. These specs pin the Python floor, the isolated install routes and the CI matrix to
each other, so a README that promises a version is a version CI actually runs.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import yaml

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

REPO = Path(__file__).resolve().parents[1]
README = (REPO / "README.md").read_text(encoding="utf-8")
PYPROJECT = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
CI = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))


def _floor() -> str:
    """The lowest Python version, as ``3.10``, that ``requires-python`` allows."""
    match = re.fullmatch(r">=\s*(\d+\.\d+)", PYPROJECT["project"]["requires-python"].strip())
    assert match, "requires-python is a plain '>=X.Y' floor"
    return match.group(1)


def _pip_section() -> str:
    quickstart = README.split("## Quickstart")[1].split("\n## ")[0]
    return quickstart.split("### pip")[1].split("\n### ")[0]


def _classifier_versions() -> list[str]:
    prefix = "Programming Language :: Python :: "
    found = [c.removeprefix(prefix) for c in PYPROJECT["project"]["classifiers"]]
    return [v for v in found if re.fullmatch(r"\d+\.\d+", v)]


def _minor(version: str) -> int:
    return int(version.split(".")[1])


def test_given_the_readme_when_a_user_installs_with_pip_then_the_python_floor_is_stated():
    assert f"Python {_floor()} or newer" in _pip_section()


def test_given_a_distribution_that_blocks_pip_when_reading_the_readme_then_isolated_routes_exist():
    section = _pip_section()
    assert "pipx install ocpp-test-suite" in section
    assert "uv tool install ocpp-test-suite" in section
    assert "externally-managed-environment" in section


def test_given_an_older_system_python_when_reading_the_readme_then_uv_can_fetch_one():
    assert "uv tool install --python" in _pip_section()


def test_given_a_long_term_support_system_python_when_installing_then_the_floor_admits_it():
    """Ubuntu 22.04 ships Python 3.10; a floor above it turns the README command into an error."""
    assert _floor() == "3.10"


def test_given_the_classifiers_when_read_then_they_start_at_the_floor_and_have_no_gap():
    versions = sorted(_classifier_versions(), key=_minor)
    assert versions[0] == _floor()
    minors = [_minor(v) for v in versions]
    assert minors == list(range(minors[0], minors[-1] + 1))


def test_given_the_classifiers_when_read_then_ci_runs_every_listed_python():
    tested = {str(v) for v in CI["jobs"]["test"]["strategy"]["matrix"]["python-version"]}
    assert set(_classifier_versions()) == tested


def test_given_the_source_when_scanned_then_it_imports_nothing_newer_than_the_floor():
    """``datetime.UTC`` arrived in Python 3.11; ``timezone.utc`` works on the floor."""
    offenders = []
    for path in sorted(p for d in ("src", "tests", "tools") for p in (REPO / d).rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "datetime":
                if any(alias.name == "UTC" for alias in node.names):
                    offenders.append(f"{path.relative_to(REPO)}:{node.lineno}")
            if isinstance(node, ast.Attribute) and node.attr == "UTC":
                offenders.append(f"{path.relative_to(REPO)}:{node.lineno}")
    assert offenders == []


def test_given_the_uv_example_when_read_then_it_names_a_python_the_ci_matrix_runs():
    match = re.search(r"uv tool install --python (\d+\.\d+) ocpp-test-suite", _pip_section())
    assert match, "the README shows the full uv command with a version"
    tested = {str(v) for v in CI["jobs"]["test"]["strategy"]["matrix"]["python-version"]}
    assert match.group(1) in tested


def test_given_a_machine_without_pipx_or_uv_when_reading_the_readme_then_it_says_how_to_get_them():
    section = _pip_section()
    assert "sudo apt install pipx" in section
    assert "https://docs.astral.sh/uv/" in section


def test_given_the_source_when_scanned_then_it_uses_no_standard_library_newer_than_the_floor():
    """Names added after Python 3.10, seen in src/ and tools/; CI on 3.10 is the real guard."""
    newer_modules = {"tomllib"}
    newer_names = {"StrEnum", "Self", "ExceptionGroup", "BaseExceptionGroup", "TaskGroup"}
    newer_asyncio = {"timeout", "TaskGroup", "Runner"}
    offenders = []
    for path in sorted(p for d in ("src", "tools") for p in (REPO / d).rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            where = f"{path.relative_to(REPO)}:{getattr(node, 'lineno', 0)}"
            if isinstance(node, ast.Import) and any(a.name in newer_modules for a in node.names):
                offenders.append(where)
            if isinstance(node, ast.ImportFrom):
                if node.module in newer_modules or any(a.name in newer_names for a in node.names):
                    offenders.append(where)
            if isinstance(node, ast.Name) and node.id in newer_names:
                offenders.append(where)
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "asyncio"
                and node.attr in newer_asyncio
            ):
                offenders.append(where)
    assert offenders == []


def test_given_a_tool_install_when_the_command_is_not_found_then_the_readme_fixes_the_path():
    """pipx and uv put ``ocpp-test`` in a directory that a fresh shell may not search yet."""
    section = _pip_section()
    assert "pipx ensurepath" in section
    assert "uv tool update-shell" in section
    assert section.index("ensurepath") < section.index("ocpp-test run")


def test_given_ci_and_release_when_they_run_the_tests_then_16_workers_keep_the_gate():
    command = (
        "pytest -n 16 --dist worksteal --cov=ocpp_test_suite --cov-branch --cov-fail-under=80\n"
    )
    for name in ("ci.yml", "release.yml"):
        workflow = (REPO / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert f"run: {command}" in workflow, name
    assert '"pytest-xdist",' in (REPO / "pyproject.toml").read_text(encoding="utf-8")
