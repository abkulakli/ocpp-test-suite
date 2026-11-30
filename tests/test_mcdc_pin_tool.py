"""The pin harness skips extra names from the environment when it copies the tree."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent / "tools" / "mcdc_pin.py"


@pytest.fixture
def mcdc_pin():
    spec = importlib.util.spec_from_file_location("mcdc_pin_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop(spec.name, None)


def test_the_copy_skips_the_built_in_names(mcdc_pin, monkeypatch):
    monkeypatch.delenv(mcdc_pin.IGNORE_ENV, raising=False)
    skipped = mcdc_pin.copy_ignore()("/x", [".venv", "src", "notes-dir", "a.egg-info"])
    assert skipped == {".venv", "a.egg-info"}


def test_names_in_the_environment_are_skipped_too(mcdc_pin, monkeypatch):
    monkeypatch.setenv(mcdc_pin.IGNORE_ENV, "notes-dir, scratch ,")
    skipped = mcdc_pin.copy_ignore()("/x", [".venv", "src", "notes-dir", "scratch"])
    assert skipped == {".venv", "notes-dir", "scratch"}



def test_the_page_headline_has_two_ratios_and_no_generic_only_claim():
    page = (TOOL.parent.parent / "docs" / "mcdc-phase1.md").read_text()
    head = page.split("## How to read the numbers")[0]
    assert "pinning rule 426 of 426 conditions (100%)" in head
    assert "both values  338 of 426 conditions (79.3%)" in head
    assert "generic-only" not in page
    assert "no generic-only pin" not in page
