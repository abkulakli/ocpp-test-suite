"""The schemas travel with the licence text their licence asks for."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

REPO = Path(__file__).resolve().parents[1]
NOTICE = (REPO / "NOTICE").read_text(encoding="utf-8")


def load_sync_tool():
    spec = importlib.util.spec_from_file_location(
        "sync_schemas", REPO / "tools" / "sync_schemas.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_notice_carries_the_full_mit_permission_text_and_the_holders_line():
    assert "Copyright (c) 2019 The Mobility House" in NOTICE
    flat = " ".join(NOTICE.split())
    assert "Permission is hereby granted, free of charge" in flat
    assert (
        "The above copyright notice and this permission notice shall be included in all "
        "copies or substantial portions of the Software."
    ) in flat
    assert 'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND' in flat


def test_notice_still_names_the_source_and_ships_in_the_distributions():
    assert "https://github.com/mobilityhouse/ocpp" in NOTICE
    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert "NOTICE" in config["project"]["license-files"]
    assert "NOTICE" in config["tool"]["hatch"]["build"]["targets"]["sdist"]["include"]


def test_the_sync_tool_refuses_to_run_without_the_mit_text(tmp_path):
    tool = load_sync_tool()
    (tmp_path / "NOTICE").write_text("ocpp-test-suite\n")
    with pytest.raises(SystemExit) as exc:
        tool.check_notice(tmp_path / "NOTICE")
    assert "NOTICE" in str(exc.value)
    tool.check_notice(REPO / "NOTICE")  # the real file passes
    with pytest.raises(SystemExit):
        tool.check_notice(tmp_path / "missing")


def test_the_sync_tool_copies_every_version_the_suite_ships_from_the_ocpp_package():
    tool = load_sync_tool()
    assert tool.VERSIONS == ("v16", "v201", "v21")
    assert "ocpp==2.2.0" in (REPO / "tools" / "sync_schemas.py").read_text(encoding="utf-8")


def test_every_shipped_schema_folder_is_covered_by_the_notice_source():
    folders = sorted(p.name for p in (REPO / "src" / "ocpp_test_suite" / "schemas").iterdir())
    assert folders == ["v16", "v201", "v21"]
    assert "version 2.2.0" in NOTICE
