"""The coverage matrix: derived counts, the ``coverage`` command and the README block."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from ocpp_test_suite import coverage
from ocpp_test_suite.cli import main

REPO = Path(__file__).resolve().parents[1]
README_STUB = "# title\n\n<!-- coverage:start -->\n<!-- coverage:end -->\n\ntail\n"


def write_matrix(directory: Path, version_file: str, requirements: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / version_file).write_text(
        yaml.safe_dump({"requirements": requirements}), encoding="utf-8"
    )


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    """A copy of the real matrices and a stub README, so a test can break one thing."""
    shutil.copytree(REPO / "coverage", tmp_path / "coverage")
    (tmp_path / "README.md").write_text(README_STUB, encoding="utf-8")
    return tmp_path


def run_coverage(workdir: Path, *args: str):
    return CliRunner().invoke(
        main,
        [
            "coverage",
            "--coverage-dir",
            str(workdir / "coverage"),
            "--readme",
            str(workdir / "README.md"),
            *args,
        ],
    )


def refresh_readme(workdir: Path) -> None:
    result = run_coverage(workdir, "--write")
    assert result.exit_code == 0, result.output


def test_unknown_ref_fails_check(workdir):
    path = workdir / "coverage" / "v16.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    del doc["requirements"]["1.6:4.1"]
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    refresh_readme(workdir)
    result = run_coverage(workdir, "--check")
    assert result.exit_code == 1
    assert "1.6:4.1" in result.output
    assert "not in the coverage matrix" in result.output


def test_not_wire_testable_requires_reason(workdir):
    path = workdir / "coverage" / "v201.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    doc["requirements"]["A01"] = {"status": "not_wire_testable"}
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    refresh_readme(workdir)
    result = run_coverage(workdir, "--check")
    assert result.exit_code == 1
    assert "A01" in result.output and "reason" in result.output

    doc["requirements"]["A01"]["reason"] = "Concerns an operator password the wire never shows."
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    refresh_readme(workdir)
    assert run_coverage(workdir, "--check").exit_code == 0


def test_an_unknown_status_fails_check(workdir):
    path = workdir / "coverage" / "v16.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    doc["requirements"]["1.6:4.3"] = {"status": "done"}
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    result = run_coverage(workdir, "--check")
    assert result.exit_code == 1
    assert "1.6:4.3" in result.output and "status" in result.output


def test_citing_a_not_wire_testable_requirement_fails_check(workdir):
    path = workdir / "coverage" / "v16.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    doc["requirements"]["1.6:4.1"] = {"status": "not_wire_testable", "reason": "Placeholder."}
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    refresh_readme(workdir)
    result = run_coverage(workdir, "--check")
    assert result.exit_code == 1
    assert "1.6:4.1" in result.output and "cited" in result.output


def matrix(**entries):
    return {
        key: coverage.Requirement(key, value.get("status", "planned"), value.get("reason"))
        for key, value in entries.items()
    }


def test_markdown_counts():
    requirements = matrix(
        **{
            "1.6:4.1": {},
            "1.6:4.2": {"status": "planned"},
            "1.6:4.3": {},
            "1.6:5.1": {"status": "planned"},
            "1.6:5.2": {"status": "not_wire_testable", "reason": "Station hardware."},
            "1.6:7.2": {},
            "1.6J:4.2.3": {},
            "1.6J:4.1.2": {"status": "planned"},
        }
    )
    cited = {"1.6:4.1", "1.6:4.3", "1.6:7.2", "1.6J:4.2.3"}
    rows = coverage.summarize("1.6", requirements, cited)
    table = {row.block: (row.covered, row.total, row.not_wire_testable) for row in rows}
    assert table == {
        "Operations (CP→CS)": (2, 3, 0),
        "Operations (CS→CP)": (0, 1, 1),
        "Data types (cited sections only)": (1, 1, 0),
        "OCPP-J": (1, 2, 0),
    }
    text = coverage.render_markdown({"1.6": rows})
    assert "| Operations (CP→CS) | 2 | 3 | 67% | 0 |" in text
    assert "| Operations (CS→CP) | 0 | 1 | 0% | 1 |" in text
    assert "| OCPP-J | 1 | 2 | 50% | 0 |" in text
    assert "| **Total** | 3 | 6 | 50% | 1 |" in text
    total_at = text.index("| **Total** |")
    assert "| Data types (cited sections only) (not in the total) | 1 | 1 | 100% | 0 |" in text
    assert text.index("| Data types") > total_at
    assert "separate rows" in text
    assert "counts as covered only when a scenario checks" in text


def test_blocks_of_ocpp_201_are_the_functional_block_letters():
    assert coverage.block_of("2.0.1", "B01") == "B Provisioning"
    assert coverage.block_of("2.0.1", "G02.FR.03") == "G Availability"
    assert coverage.block_of("2.0.1", "FR.03") == "Generic requirements"
    assert coverage.block_of("2.0.1", "OCPP-J:4.2.3") == "OCPP-J"
    rows = coverage.summarize("2.0.1", matrix(B01={}, P02={}), {"B01"})
    assert [(r.block, r.covered, r.total) for r in rows] == [
        ("B Provisioning", 1, 1),
        ("P Data Transfer", 0, 1),
    ]


def test_blocks_of_ocpp_21_add_the_three_new_functional_blocks():
    assert coverage.block_of("2.1", "B01") == "B Provisioning"
    assert coverage.block_of("2.1", "I02.FR.03") == "I Tariff and Cost"
    assert coverage.block_of("2.1", "Q01") == "Q Bidirectional Power Transfer"
    assert coverage.block_of("2.1", "R01.FR.02") == "R DER Control"
    assert coverage.block_of("2.1", "S01") == "S Battery Swapping"
    assert coverage.block_of("2.1", "FR.03") == "Generic requirements"
    assert coverage.block_of("2.1", "OCPP-J:4.2.3") == "OCPP-J"
    assert coverage.block_of("2.0.1", "Q01") == "Other"
    rows = coverage.summarize("2.1", matrix(B01={}, S01={}), {"S01"})
    assert [(r.block, r.covered, r.total) for r in rows] == [
        ("B Provisioning", 0, 1),
        ("S Battery Swapping", 1, 1),
    ]


def test_the_ocpp_21_matrix_lists_the_use_cases_the_scenarios_cite():
    matrix_21 = coverage.load_matrix(REPO / "coverage" / "v21.yaml")
    assert {"B01", "B01.FR.02", "Q01", "R01", "S01", "FR.03", "OCPP-J:4.2.3"} <= set(matrix_21)
    assert coverage.MATRIX_FILES["2.1"] == "v21.yaml"
    assert coverage.VERSION_TITLES["2.1"] == "OCPP 2.1"


def test_the_readme_table_has_a_section_for_ocpp_21():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert "#### OCPP 2.1\n" in readme
    assert "| Q Bidirectional Power Transfer |" in readme


def test_markdown_flag_prints_the_table(workdir):
    result = run_coverage(workdir, "--markdown")
    assert result.exit_code == 0
    assert "| Operations (CP→CS) |" in result.output
    assert "| B Provisioning |" in result.output


def test_readme_block_stale(workdir):
    refresh_readme(workdir)
    assert run_coverage(workdir, "--check").exit_code == 0
    readme = workdir / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8").replace("| 0 |", "| 9 |", 1))
    result = run_coverage(workdir, "--check")
    assert result.exit_code == 1
    assert "README" in result.output and "stale" in result.output


def test_an_end_marker_before_the_start_marker_is_missing_markers(workdir):
    (workdir / "README.md").write_text(
        "# t\n<!-- coverage:end -->\nbody\n<!-- coverage:start -->\n", encoding="utf-8"
    )
    for flag in ("--check", "--write"):
        result = run_coverage(workdir, flag)
        assert result.exit_code == 1 and "coverage:start" in result.output
    assert (workdir / "README.md").read_text(encoding="utf-8").count("body") == 1


@pytest.mark.parametrize("reason", [5, True, ["x"], "   ", ""])
def test_a_reason_that_is_not_a_non_blank_string_fails_check(workdir, reason):
    path = workdir / "coverage" / "v201.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    doc["requirements"]["A01"] = {"status": "not_wire_testable", "reason": reason}
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    refresh_readme(workdir)
    result = run_coverage(workdir, "--check")
    assert result.exit_code == 1 and "A01" in result.output and "reason" in result.output


def test_the_readme_needs_the_markers(workdir):
    (workdir / "README.md").write_text("# no markers\n", encoding="utf-8")
    result = run_coverage(workdir, "--check")
    assert result.exit_code == 1
    assert "coverage:start" in result.output


def test_write_keeps_the_text_around_the_block(workdir):
    refresh_readme(workdir)
    text = (workdir / "README.md").read_text(encoding="utf-8")
    assert text.startswith("# title\n\n<!-- coverage:start -->\n")
    assert text.endswith("<!-- coverage:end -->\n\ntail\n")
    refresh_readme(workdir)
    assert (workdir / "README.md").read_text(encoding="utf-8") == text


def test_the_committed_matrices_and_readme_pass_check():
    result = CliRunner().invoke(
        main,
        [
            "coverage",
            "--check",
            "--coverage-dir",
            str(REPO / "coverage"),
            "--readme",
            str(REPO / "README.md"),
        ],
    )
    assert result.exit_code == 0, result.output


def test_the_readme_block_uses_neutral_wording():
    block = (REPO / "README.md").read_text(encoding="utf-8")
    block = block.split("<!-- coverage:start -->")[1].split("<!-- coverage:end -->")[0]
    assert "counts as covered only when a scenario checks" in block
    for word in ("certified", "complian", "official"):
        assert word not in block.lower()


def load_tool():
    spec = importlib.util.spec_from_file_location(
        "extract_req_ids", REPO / "tools" / "extract_req_ids.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_extractor_prints_ids_from_a_synthetic_part2_text():
    tool = load_tool()
    text = (
        "    B01 - Cold Boot . . . . . 44\n"
        "B01.FR.02  something\nB01.FR.02 again\nZ99.FR.01 not a block\n"
        "FR.03  generic\n"
        "  (B01.FR.02, B01.FR.77) a cross-reference list\nsee FR.04 elsewhere\n"
    )
    assert tool.ids(text, "2.0.1") == ["B01", "B01.FR.02", "FR.03"]


def test_extractor_reads_section_numbers_from_synthetic_texts():
    tool = load_tool()
    text = (
        "3.1. Client request\n4.2. Boot\n4.2.1. Sub\n6.1. Authorize.req\n"
        "1.1. Intro\n  1.6 ocpp1.6\n"
    )
    assert tool.ids(text, "1.6") == ["1.6:4.2", "1.6:4.2.1", "1.6:7.2"]
    assert tool.ids(text, "1.6-j") == ["1.6J:3.1", "1.6J:4.2", "1.6J:4.2.1", "1.6J:6.1"]
    assert tool.ids(text, "2.0.1-j") == [
        "OCPP-J:3.1", "OCPP-J:4.2", "OCPP-J:4.2.1", "OCPP-J:6.1", "OCPP-J:9",
    ]  # fmt: skip


def test_extractor_knows_the_ocpp_21_blocks_and_chapters():
    tool = load_tool()
    text = (
        "    Q01 - V2X Authorization . . . . 508\n    S01 - Battery Swap . . . . 570\n"
        "    T01 - not a block . . . 1\n"
        "Q01.FR.02 row\nS01.FR.10 row\nT01.FR.01 row\nFR.07 (2.1) generic\n"
        "3.2. Maintaining support\n4.2.4. SEND\n1.1. Intro\n"
    )
    assert tool.ids(text, "2.1") == ["FR.07", "Q01", "Q01.FR.02", "S01", "S01.FR.10"]
    assert tool.ids(text, "2.1-j") == ["OCPP-J:3.2", "OCPP-J:4.2.4"]
    # 2.0.1 keeps the blocks A to P only.
    assert tool.ids(text, "2.0.1") == ["FR.07"]


def test_extractor_reads_requirement_numbers_with_three_digits():
    tool = load_tool()
    text = "K01.FR.99 row\nK01.FR.104 row\nA00.FR.001 row\nK01.FR.1000 too long\nFR.104 generic\n"
    assert tool.ids(text, "2.1") == ["A00.FR.001", "FR.104", "K01.FR.104", "K01.FR.99"]


def test_a_requirement_number_with_three_digits_belongs_to_its_block():
    assert coverage.block_of("2.1", "K01.FR.104") == "K Smart Charging"
    assert coverage.block_of("2.0.1", "A00.FR.001") == "A Security"
    assert coverage.block_of("2.1", "FR.104") == "Generic requirements"
    assert coverage.block_of("2.1", "K01.FR.1000") == "Other"


def test_check_and_write_say_what_they_did(workdir):
    wrote = run_coverage(workdir, "--write")
    assert wrote.exit_code == 0 and wrote.output == ""
    checked = run_coverage(workdir, "--check")
    assert checked.exit_code == 0 and checked.output.strip() == "coverage matrix ok"
    printed = run_coverage(workdir)
    assert "coverage matrix ok" not in printed.output and "| **Total** |" in printed.output


def test_write_fails_only_when_the_markers_are_missing_not_for_a_bad_matrix(workdir):
    path = workdir / "coverage" / "v16.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    del doc["requirements"]["1.6:4.1"]
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    assert run_coverage(workdir, "--write").exit_code == 0
    (workdir / "README.md").write_text("# none\n", encoding="utf-8")
    result = run_coverage(workdir, "--write")
    assert result.exit_code == 1 and "coverage:start" in result.output


def test_the_ocpp_16_security_refs_have_their_own_block_inside_the_total():
    assert coverage.block_of("1.6", "1.6S:4.1") == "Security extension"
    assert coverage.block_of("1.6", "1.6:4.1") == "Operations (CP→CS)"
    rows = coverage.summarize("1.6", matrix(**{"1.6:4.1": {}, "1.6S:4.1": {}}), {"1.6S:4.1"})
    assert [(r.block, r.covered, r.total) for r in rows] == [
        ("Operations (CP→CS)", 0, 1),
        ("Security extension", 1, 1),
    ]
    assert "| **Total** | 1 | 2 | 50% | 0 |" in coverage.render_markdown({"1.6": rows})


def test_a_security_block_without_entries_adds_no_row():
    rows = coverage.summarize("1.6", matrix(**{"1.6:4.1": {}}), set())
    assert [r.block for r in rows] == ["Operations (CP→CS)"]


def test_the_ocpp_201_matrix_lists_the_ids_of_edition_4():
    text = (REPO / "coverage" / "v201.yaml").read_text(encoding="utf-8")
    ids = set(yaml.safe_load(text)["requirements"])
    assert "(edition 4," in text
    assert {"A00.FR.001", "A02.FR.28", "C07.FR.17", "O01.FR.23", "OCPP-J:5.5"} <= ids
    assert not ids & {
        "A02.FR.09", "A03.FR.09", "B08.FR.19", "C10.FR.06", "E04.FR.07",
        "E04.FR.08", "E06.FR.05", "K10.FR.06", "N02.FR.15",
    }  # fmt: skip
    # Chapter 9 of OCPP-J has no numbered subsections; the extractor names it (EXTRA_2_0_1_J).
    assert "OCPP-J:9" in ids
    assert len(ids) == 1447
