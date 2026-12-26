"""Package metadata, the release script and the files that go public."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

REPO = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
RELEASE = yaml.safe_load((REPO / ".github" / "workflows" / "release.yml").read_text())
README = (REPO / "README.md").read_text(encoding="utf-8")
SOURCE_URL = "https://github.com/abkulakli/ocpp-test-suite"
OWNER = "Ali Burak KULAKLI"


# -- metadata the package index shows ----


def test_the_project_has_urls_keywords_and_classifiers():
    project = PROJECT["project"]
    urls = project["urls"]
    assert urls["Source"] == SOURCE_URL
    assert urls["Issues"] == f"{SOURCE_URL}/issues"
    assert urls["Documentation"].startswith(SOURCE_URL)
    assert {"ocpp", "testing"} <= set(project["keywords"])
    classifiers = set(project["classifiers"])
    assert "Operating System :: POSIX" in classifiers
    for minor in ("3.11", "3.12", "3.13"):
        assert f"Programming Language :: Python :: {minor}" in classifiers
    assert not any(c.startswith("License ::") for c in classifiers), "the licence is an SPDX field"


def test_every_file_that_names_the_owner_names_the_same_person():
    notice = (REPO / "NOTICE").read_text(encoding="utf-8").splitlines()
    action = yaml.safe_load((REPO / "action.yml").read_text(encoding="utf-8"))
    assert PROJECT["project"]["authors"] == [{"name": OWNER}]
    assert notice[1] == f"Copyright 2026 {OWNER}"
    assert action["author"] == OWNER


def test_readme_links_work_on_the_package_index_page():
    """Relative links are dead there, so the README links to the repository by full URL."""
    links = re.findall(r"\]\(([^)\s]+)\)", README)
    for link in links:
        assert link.startswith(("#", "https://")), f"relative link in the README: {link}"
    prefix = f"{SOURCE_URL}/blob/main/"
    repo_links = [link for link in links if link.startswith(prefix)]
    assert repo_links, "the README links to the guides"
    for link in repo_links:
        assert (REPO / link.removeprefix(prefix).split("#")[0]).exists(), link


def test_readme_says_the_hooks_need_a_posix_system():
    flat = " ".join(README.split())
    assert "Linux and macOS" in flat and "Windows" in flat


def test_readme_says_the_actions_report_files_belong_to_root():
    action = README.split("### GitHub Action")[1].split("\n## ")[0]
    assert "belong to root" in " ".join(action.split())


# -- files that must not be in the public tree ----


def test_the_red_run_transcript_is_not_shipped():
    assert not (REPO / "docs" / "red-run-phase1.txt").exists()


#: Everything the image build leaves out is an ordinary build, cache or source-control name.
DOCKERIGNORE_ALLOWED = {
    ".git", ".github", ".venv", ".pytest_cache", ".ruff_cache", ".coverage", "__pycache__",
    "*.egg-info", "build", "dist", "reports", "tests", "docs", "examples", "nightly",
}  # fmt: skip


def test_dockerignore_names_only_ordinary_build_and_cache_entries():
    lines = (REPO / ".dockerignore").read_text().split()
    assert set(lines) <= DOCKERIGNORE_ALLOWED


# -- the release script ----


def _check_script() -> str:
    steps = RELEASE["jobs"]["check"]["steps"]
    return next(s["run"] for s in steps if s.get("id") == "meta")


def _run_release_check(tmp_path: Path, tag: str, package_version: str) -> tuple[int, dict]:
    src = tmp_path / "src" / "ocpp_test_suite"
    src.mkdir(parents=True)
    (src / "__init__.py").write_text(f'__version__ = "{package_version}"\n')
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    if not (bin_dir / "python").exists():
        (bin_dir / "python").symlink_to(sys.executable)
    out = tmp_path / "out.txt"
    out.write_text("")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "GITHUB_REF_NAME": tag,
        "GITHUB_OUTPUT": str(out),
    }
    done = subprocess.run(
        ["bash", "-e", "-c", _check_script()], cwd=tmp_path, env=env, capture_output=True, text=True
    )
    values = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return done.returncode, values


@pytest.mark.parametrize(
    ("tag", "floating"),
    [
        ("v0.1.0", "true"),
        ("v0.12.3", "true"),
        ("v1.0.0", "true"),
        ("v1.4.2", "true"),
        ("v2.0.0", "false"),
        ("v0.2.0rc1", "false"),
        ("v0.2.0a1", "false"),
        ("v0.2.0b2", "false"),
        ("v0.2.0.dev1", "false"),
        ("v0.2.0.post1", "false"),
        ("v1.0.0-rc.1", "false"),
    ],
)
def test_only_plain_0x_and_1x_releases_move_the_floating_tag(tmp_path, tag, floating):
    code, values = _run_release_check(tmp_path, tag, tag.removeprefix("v"))
    assert code == 0
    assert values["floating"] == floating
    assert values["version"] == tag.removeprefix("v")


def test_a_tag_that_differs_from_the_package_version_stops_the_release(tmp_path):
    code, values = _run_release_check(tmp_path, "v0.2.0", "0.1.0")
    assert code != 0 and "floating" not in values


def test_the_package_version_comes_from_the_one_line_the_release_tag_is_checked_against():
    """Hatch reads the wheel version from ``__init__.py``, the line the release tag must match.

    This pins the wiring only; the release workflow's own check is exercised above.
    """
    assert "version" in PROJECT["project"]["dynamic"]
    assert "version" not in PROJECT["project"]
    path = PROJECT["tool"]["hatch"]["version"]["path"]
    assert path == "src/ocpp_test_suite/__init__.py"
    assert path in "\n".join(step.get("run", "") for step in RELEASE["jobs"]["check"]["steps"])


# -- the Dockerfile, read without its comments ----


def _dockerfile_instructions() -> list[str]:
    """Instructions with comments dropped and backslash continuations joined."""
    text = "\n".join(
        line
        for line in (REPO / "Dockerfile").read_text().splitlines()
        if not line.lstrip().startswith("#")
    )
    return [
        " ".join(part.split()) for part in re.sub(r"\\\n", " ", text).splitlines() if part.strip()
    ]


def test_the_default_image_really_drops_root_in_an_instruction_not_a_comment():
    instructions = _dockerfile_instructions()
    last_from = max(i for i, line in enumerate(instructions) if line.startswith("FROM "))
    assert "USER ocpp" in instructions[last_from:]
    assert instructions[last_from].endswith("AS cli")


def test_the_base_image_installs_curl_and_the_ca_bundle_in_an_instruction_not_a_comment():
    installs = [line for line in _dockerfile_instructions() if "apt-get install" in line]
    assert len(installs) == 1
    packages = installs[0].split("--no-install-recommends")[1].split("&&")[0].split()
    assert {"ca-certificates", "curl"} <= set(packages)
