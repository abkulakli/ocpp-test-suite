"""Docs, examples and release files: they agree with the code and keep the project's rules."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from ocpp_test_suite.cli import main
from ocpp_test_suite.model import Trigger
from ocpp_test_suite.profile import KEYS, load_profile
from ocpp_test_suite.runner import collect_scenarios

REPO = Path(__file__).resolve().parents[1]
README = (REPO / "README.md").read_text(encoding="utf-8")
ACTION = yaml.safe_load((REPO / "action.yml").read_text(encoding="utf-8"))

PROSE_FILES = [
    REPO / "README.md",
    REPO / "CONTRIBUTING.md",
    REPO / "docs" / "profile.md",
    REPO / "docs" / "writing-scenarios.md",
    REPO / "docs" / "writing-an-adapter.md",
    REPO / "docs" / "tunnel.md",
    REPO / "docs" / "mcdc-phase1.md",
    REPO / "docs" / "reviews-phase1.md",
    REPO / "examples" / "ocpp-test.yaml",
    REPO / "examples" / "github-workflow.yml",
    REPO / "action.yml",
    REPO / "Dockerfile",
    REPO / ".github" / "workflows" / "release.yml",
]
# "certificate" is a thing OCPP handles. It stays banned where it words a claim about this tool,
# and so does every other form of the word. tests/test_nightly.py uses the same pattern.
BANNED = re.compile(
    r"certif(?!icates?(?:\b|_))"
    r"|certificates?\s+of\s+\w"
    r"|(?:conformance|conformity)[\s-]+certificate"
    r"|certificate-ready"
    r"|issues?\s+a\s+certificate"
    r"|complian|official|turkey",
    re.IGNORECASE,
)

DISCLAIMER = (
    "ocpp-test-suite is an independent project. It is not affiliated with or endorsed by the "
    "Open Charge Alliance. OCPP is a trademark of the Open Charge Alliance. Passing these "
    "checks is not certification of any kind."
)


def _without_generated_block(text: str) -> str:
    return re.sub(r"<!-- coverage:start -->.*?<!-- coverage:end -->", "", text, flags=re.S)


def _sections(text: str) -> list[str]:
    return re.findall(r"^## (.+)$", text, flags=re.M)


# -- README -------------------------------------------------------------------------------


def test_readme_follows_the_section_plan():
    assert _sections(README) == [
        "Quickstart",
        "Reaching your CSMS",
        "Results and exit codes",
        "Profile and hooks",
        "Writing scenarios",
        "Using another simulator",
        "Coverage",
        "Disclaimer",
        "Contributing",
        "License",
    ]


def test_readme_intro_is_simulator_neutral():
    """Any simulator works; the two that ship an adapter are named once each, side by side."""
    intro = README.split("## Quickstart")[0]
    assert "any simulator" in intro
    assert "adapter" in intro
    assert "default simulator" not in intro.lower()
    assert "Two adapters ship with the suite today" in intro
    assert intro.count("SimItNow") == 1
    assert intro.count("ocpp-cp-simulator") == 1


def test_readme_names_simitnow_only_where_setup_needs_it():
    """Outside the adapter and setup text the README does not promote a simulator."""
    sections = README.split("\n## ")
    named = [s.splitlines()[0] for s in sections[1:] if "SimItNow" in s or "simitnow.com" in s]
    assert named == ["Quickstart", "Reaching your CSMS"]
    assert README.count("](https://www.simitnow.com") == 1, "one sign-up link, in the Quickstart"


SIMULATORS = {
    "ocpp-cp-simulator": "https://github.com/shiv3/ocpp-cp-simulator",
    "simitnow": "https://www.simitnow.com",
}


def test_the_quickstart_table_gives_each_simulator_a_link_and_its_flag():
    quickstart = README.split("## Quickstart")[1].split("\n### ")[0]
    rows = [line for line in quickstart.splitlines() if line.startswith("| [")]
    assert len(rows) == len(SIMULATORS)
    for row, (name, link) in zip(rows, SIMULATORS.items(), strict=True):
        assert f"]({link})" in row
        assert f"`--simulator {name}`" in row


def test_every_quickstart_route_has_one_example_per_simulator():
    """No route may work for one simulator only, and none may rely on the unstated choice."""
    quickstart = README.split("## Quickstart")[1].split("\n## ")[0]
    for route in ("### pip", "### Docker", "### GitHub Action"):
        section = quickstart.split(route)[1].split("\n### ")[0]
        examples = re.findall(r"```(?:bash|yaml)\n(.*?)```", section, flags=re.S)
        named = [n for e in examples for n in re.findall(r"simulator:? (\S+)", e)]
        assert named == list(SIMULATORS), route


def test_quickstart_has_the_three_routes_and_the_key():
    quickstart = README.split("## Quickstart")[1].split("\n## ")[0]
    for heading in ("### pip", "### Docker", "### GitHub Action"):
        assert heading in quickstart
    assert "SIMITNOW_API_KEY" in quickstart
    assert "pip install ocpp-test-suite" in quickstart


def test_the_disclaimer_is_in_the_readme_in_full():
    section = README.split("## Disclaimer")[1].split("\n## ")[0]
    assert " ".join(section.split()) == DISCLAIMER


# The review record quotes an old tracked link on purpose (a mutation it describes).
RECORDS = {REPO / "docs" / "reviews-phase1.md"}
NEUTRAL_FILES = [p for p in PROSE_FILES if p not in RECORDS] + [
    REPO / "nightly" / "README.md",
    REPO / "docs" / "e2e-phase1.md",
]


def test_no_prose_file_carries_a_marketing_link():
    found = {str(p): p.read_text(encoding="utf-8").count("utm_") for p in NEUTRAL_FILES}
    assert {p: n for p, n in found.items() if n} == {}


def test_no_prose_file_calls_one_simulator_the_default():
    found = [
        str(p)
        for p in NEUTRAL_FILES
        if "default simulator" in p.read_text(encoding="utf-8").lower()
    ]
    assert found == []


def test_the_quickstart_asks_for_a_csms_the_simulator_can_reach():
    quickstart = README.split("## Quickstart")[1].split("\n## ")[0]
    assert "A CSMS your simulator can reach" in quickstart
    assert "internet" not in quickstart


def test_every_in_page_anchor_in_the_readme_resolves():
    prose = re.sub(r"^```.*?^```", "", README, flags=re.MULTILINE | re.DOTALL)
    headings = re.findall(r"^#{2,4} (.+)$", prose, flags=re.MULTILINE)
    slugs = {re.sub(r"[^a-z0-9 -]", "", h.lower()).replace(" ", "-") for h in headings}
    anchors = set(re.findall(r"\]\(#([^)]+)\)", README))
    assert anchors, "the README links to its own sections"
    assert anchors <= slugs, anchors - slugs


def test_the_readme_coverage_block_is_current():
    result = CliRunner().invoke(main, ["coverage", "--check"], catch_exceptions=False)
    assert result.exit_code == 0, result.output


def test_the_word_guard_allows_the_noun_certificate_and_nothing_near_it():
    for allowed in ("a client certificate", "charging profiles and certificates"):
        assert not BANNED.search(allowed), allowed
    for allowed in ("a manufacturer root certificate", "Get the installed certificates"):
        assert not BANNED.search(allowed), allowed
    for allowed in ("v16.security.central_certificate_refused", "install_certificates_twice"):
        assert not BANNED.search(allowed), allowed
    for claim in (
        "Certified",
        "certified_station",
        "certification",
        "certifies",
        "we certify",
        "certificated",
        "a certificate of conformance",
        "Certificates of\nquality",
        "a conformance certificate",
        "conformity certificates",
        "certificate-ready",
        "we issue a certificate",
        "the tool issues a certificate",
    ):
        assert BANNED.search(claim), claim


@pytest.mark.parametrize("path", PROSE_FILES, ids=lambda p: str(p.relative_to(REPO)))
def test_no_endorsement_words(path):
    text = path.read_text(encoding="utf-8")
    text = _without_generated_block(text)
    text = text.replace("ca-certificates", "")  # the Debian package name the Dockerfile installs
    # Names of OCPP itself, which a hook author has to read as they are spelled.
    text = text.replace("GetInstalledCertificateIds", "").replace("certificateType", "").replace(
        "V2GCertificateChain", ""
    )
    if path.name == "README.md":
        text = text.replace(DISCLAIMER.split(" Passing")[0], "").replace(
            "Passing these checks is not certification of any kind.", ""
        )
    assert not BANNED.search(text), BANNED.search(text).group(0)


def _links(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [m for m in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", text) if "://" not in m]


@pytest.mark.parametrize(
    "path",
    [p for p in PROSE_FILES if p.suffix == ".md"],
    ids=lambda p: str(p.relative_to(REPO)),
)
def test_relative_links_resolve(path):
    for link in _links(path):
        assert (path.parent / link).resolve().exists(), f"{path.name}: broken link {link}"


# -- the YAML in the docs actually loads --------------------------------------------------


def _scenario_blocks(text: str) -> list[str]:
    blocks = re.findall(r"```yaml\n(.*?)```", text, flags=re.S)
    return [b for b in blocks if re.match(r"id: v(16|201)\.", b)]


def test_the_example_scenarios_in_the_docs_load_and_list(tmp_path):
    blocks = _scenario_blocks(README) + _scenario_blocks(
        (REPO / "docs" / "writing-scenarios.md").read_text(encoding="utf-8")
    )
    assert len(blocks) == 2
    for index, block in enumerate(blocks):
        root = tmp_path / str(index)
        folder = root / "v16" / "core"
        folder.mkdir(parents=True)
        # The fragment the example includes is the packaged one: give the folder a copy.
        fragments = root / "v16" / "_fragments"
        fragments.mkdir()
        packaged = REPO / "src/ocpp_test_suite/scenarios/v16/_fragments/boot.yaml"
        (fragments / "boot.yaml").write_text(packaged.read_text())
        (folder / "doc_example.yaml").write_text(block.replace("heartbeat_is_fast", "doc_example"))
        result = CliRunner().invoke(
            main, ["list", "--ocpp", "1.6", "--scenarios-dir", str(root), "--select", "doc_example"]
        )
        assert result.exit_code == 0, result.output
        assert "1 scenario for OCPP 1.6" in result.output


def test_example_profile_loads_and_covers_every_hook_the_scenarios_use():
    profile = load_profile(REPO / "examples" / "ocpp-test.yaml")
    assert set(profile.id_tokens) == {"valid", "invalid"}
    used = {
        step.hook
        for version in ("1.6", "2.0.1", "2.1")
        for scenario in collect_scenarios(version)
        for step in scenario.steps
        if isinstance(step, Trigger)
    }
    assert set(profile.hooks) == used


def test_profile_doc_lists_every_key_and_every_hook():
    doc = (REPO / "docs" / "profile.md").read_text(encoding="utf-8")
    keys = re.findall(r"^\| `(\w+)` \|", doc.split("## Keys")[1].split("\n## ")[0], flags=re.M)
    assert set(keys) == set(KEYS)
    hooks_section = doc.split("### Hook names")[1].split("\n### ")[0]
    documented = set(re.findall(r"^\| `(\w+)` \|", hooks_section, flags=re.M))
    used = {
        step.hook
        for version in ("1.6", "2.0.1", "2.1")
        for scenario in collect_scenarios(version)
        for step in scenario.steps
        if isinstance(step, Trigger)
    }
    assert documented == used


def test_profile_doc_states_the_review_contracts():
    doc = " ".join((REPO / "docs" / "profile.md").read_text(encoding="utf-8").split())
    for needle in (
        "must be a token your CSMS will refuse",
        "`Invalid`, `Blocked` or `Expired`",
        "`Invalid`, `Unknown`, `Blocked` or `Expired`",
        "`id_token_type`",
        "`ISO14443`",
        "sh -c",
        "OCPP_CP_ID",
        "OCPP_EVSE_ID",
        "OCPP_CONNECTOR_ID",
        "OCPP_ID_TOKEN",
        "OCPP_TRANSACTION_ID",
        "must use `OCPP_TRANSACTION_ID`",
        "OCPP_RESERVATION_ID",
        "`id_tokens.expired`",
        "`id_tokens.blocked`",
        "`id_tokens.sibling`",
        "Use a test CSMS: a hook may create state in the CSMS",
        "exit with code 0",
        "`hooks_timeout`",
        "after the hook started",
        "either reset type",
        "`expected_boot_status: Accepted`",
        "`Pending` or `Rejected`",
        "one transaction per token",
    ):
        assert needle in doc, f"docs/profile.md no longer says: {needle}"


# -- the example workflow and the release workflow ------------------------------------------


def test_example_workflow_uses_only_real_action_inputs_and_the_secret():
    workflow = yaml.safe_load((REPO / "examples" / "github-workflow.yml").read_text())
    steps = workflow["jobs"]["ocpp"]["steps"]
    runs = [s for s in steps if str(s.get("uses", "")).startswith("abkulakli/ocpp-test-suite@")]
    assert len(runs) == 1
    step = runs[0]
    assert set(step["with"]) <= set(ACTION["inputs"])
    required = {name for name, spec in ACTION["inputs"].items() if spec.get("required")}
    assert required <= set(step["with"])
    assert step["env"]["SIMITNOW_API_KEY"] == "${{ secrets.SIMITNOW_API_KEY }}"
    include = workflow["jobs"]["ocpp"]["strategy"]["matrix"]["include"]
    assert [row["ocpp"] for row in include] == ["1.6", "2.0.1", "2.1"]
    assert len({row["cp-id"] for row in include}) == 3, "one charge point id per version"
    uploads = [s for s in steps if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    assert uploads and uploads[0].get("if") == "always()"
    # The reports the action writes are the ones the upload step picks up.
    assert "ocpp-test-results" in uploads[0]["with"]["path"]
    assert step["with"]["junit"].startswith("ocpp-test-results/")
    assert step["with"]["html"].startswith("ocpp-test-results/")


def test_release_workflow_publishes_package_images_and_moves_v1():
    release = yaml.safe_load((REPO / ".github" / "workflows" / "release.yml").read_text())
    triggers = release.get("on") or release.get(True)
    assert triggers["push"]["tags"] == ["v*"]
    jobs = release["jobs"]
    assert jobs["pypi"]["permissions"]["id-token"] == "write"
    text = (REPO / ".github" / "workflows" / "release.yml").read_text()
    assert "pypa/gh-action-pypi-publish" in text
    assert text.count("linux/amd64,linux/arm64") == 2
    assert "target: cli" in text and "target: action" in text
    assert "ghcr.io/abkulakli/ocpp-test-suite" in text
    assert "refs/tags/v1" in text
    assert set(jobs["move-v1"]["needs"]) == {"check", "pypi", "image"}


def test_dockerfile_default_image_is_non_root_and_runs_ocpp_test():
    text = (REPO / "Dockerfile").read_text()
    stages = re.split(r"^FROM ", text, flags=re.M)[1:]
    assert stages[-1].startswith("base AS cli"), "the last stage is the default build"
    assert "USER ocpp" in stages[-1]
    assert 'ENTRYPOINT ["ocpp-test"]' in stages[-1]
    assert "python:3.13-slim" in stages[0]
    action_stage = next(s for s in stages if s.startswith("base AS action"))
    assert "USER" not in action_stage, "GitHub runs a container action as root"


def test_dockerfile_installs_curl_for_the_documented_hooks():
    text = (REPO / "Dockerfile").read_text()
    base = re.split(r"^FROM ", text, flags=re.M)[1]
    assert "apt-get install -y --no-install-recommends" in base
    assert "curl" in base and "ca-certificates" in base
    assert "rm -rf /var/lib/apt/lists/*" in base
    # Both final images build on the stage that has curl.
    assert text.count("FROM base AS") == 2


def test_release_pypi_job_can_read_the_repository():
    release = yaml.safe_load((REPO / ".github" / "workflows" / "release.yml").read_text())
    assert release["jobs"]["pypi"]["permissions"] == {"id-token": "write", "contents": "read"}


def test_docs_say_where_hooks_run_and_that_the_cli_flag_stops_at_two():
    profile = " ".join((REPO / "docs" / "profile.md").read_text().split())
    assert "inside the container" in profile and "`localhost`" in profile
    assert "`--security-profile` takes 0 to 2" in profile
    tunnel = (REPO / "docs" / "tunnel.md").read_text()
    assert "inside the container" in " ".join(tunnel.split())


# Written in two pieces so that this file does not match itself.
PEM_HEADER = re.compile(rb"-----BEGIN [A-Z0-9 ]*" + rb"(?:PRIVATE KEY|CERTIFICATE)")


def test_no_tracked_file_holds_a_private_key_or_a_certificate():
    if not (REPO / ".git").exists():
        pytest.skip("not a git checkout, so there is no list of tracked files")
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO, capture_output=True, check=True
    ).stdout
    tracked = [REPO / name for name in listed.decode().split("\0") if name]
    assert len(tracked) > 100, "git lists the files of the repository"
    found = [str(p) for p in tracked if p.is_file() and PEM_HEADER.search(p.read_bytes())]
    assert found == []


def test_the_pem_guard_sees_a_key_and_a_certificate_header():
    for label in ("PRIVATE KEY", "RSA PRIVATE KEY", "EC PRIVATE KEY", "CERTIFICATE"):
        assert PEM_HEADER.search(f"-----BEGIN {label}-----".encode()), label
    assert not PEM_HEADER.search(b"-----BEGIN PUBLIC KEY-----")


def test_the_pem_guard_is_skipped_outside_a_git_checkout(tmp_path, monkeypatch):
    monkeypatch.setitem(globals(), "REPO", tmp_path)
    with pytest.raises(pytest.skip.Exception, match="not a git checkout"):
        test_no_tracked_file_holds_a_private_key_or_a_certificate()
