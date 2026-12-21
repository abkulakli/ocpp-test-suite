"""Copy the OCPP JSON schemas out of the installed ``ocpp`` package into this repo.

Run this by hand after installing the pinned package (``pip install ocpp==2.2.0``). The
copied files are committed and are the only runtime source of schemas: the ``ocpp`` package is
not a dependency of ocpp-test-suite.

    python tools/sync_schemas.py
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

VERSIONS = ("v16", "v201", "v21")
ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "src" / "ocpp_test_suite" / "schemas"
NOTICE = ROOT / "NOTICE"
MIT_MARKERS = (
    "Permission is hereby granted, free of charge",
    "Copyright (c) 2019 The Mobility House",
)


def check_notice(notice: Path = NOTICE) -> None:
    """Stop unless NOTICE carries the MIT text and holder line the copied schemas need."""
    try:
        text = notice.read_text(encoding="utf-8")
    except OSError as exc:
        sys.exit(f"NOTICE must hold the MIT licence of the ocpp package: cannot read it: {exc}")
    missing = [m for m in MIT_MARKERS if m not in text]
    if missing:
        sys.exit(f"NOTICE must hold the MIT licence of the ocpp package; missing: {missing[0]!r}")


def sync(dest: Path = DEST) -> dict[str, int]:
    check_notice()
    try:
        import ocpp
    except ImportError:
        sys.exit("The 'ocpp' package is required for syncing: pip install ocpp==2.2.0")
    source_root = Path(ocpp.__file__).resolve().parent
    counts: dict[str, int] = {}
    for version in VERSIONS:
        source = source_root / version / "schemas"
        target = dest / version
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        files = sorted(source.glob("*.json"))
        for file in files:
            shutil.copyfile(file, target / file.name)
        counts[version] = len(files)
    return counts


if __name__ == "__main__":
    for name, count in sync().items():
        print(f"{name}: {count} schema files")
