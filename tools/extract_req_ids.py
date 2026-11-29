"""Print requirement ids from a local OCPP specification text. Ids only, never spec text.

The text comes from ``pdftotext -layout`` of a PDF you obtained from the Open Charge Alliance.
Nothing read from it is stored except the ids this tool prints.

    python tools/extract_req_ids.py spec.txt --version 2.0.1      # B01, B01.FR.01, FR.01 ...
    python tools/extract_req_ids.py spec.txt --version 2.0.1-j    # OCPP-J:4.2.3 ...
    python tools/extract_req_ids.py spec.txt --version 1.6        # 1.6:4.1, 1.6:5.3 ...
    python tools/extract_req_ids.py spec.txt --version 1.6-j      # 1.6J:4.2.3 ...

Which sections count as requirements is a choice made here and nowhere else:

* ``2.0.1``: use case ids (``B01``) from the table of contents, requirement ids
  (``B01.FR.02``, ``FR.03``) from the whole text.
* ``2.0.1-j`` and ``1.6-j``: numbered sections of chapters 3 and up (1.6-j: 3 to 7).
* ``1.6``: numbered sections of the operations chapters 4 and 5, plus the data type section
  numbers in ``EXTRA_1_6`` that a scenario cites.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

FR_ID = re.compile(r"\b[A-P]\d{2}\.FR\.\d{2}\b")
GENERIC_FR_ID = re.compile(r"(?<![\w.])FR\.\d{2}\b")
USE_CASE_TOC = re.compile(r"^\s*([A-P]\d{2}) - \S")
#: A numbered section heading, in the table of contents or in the body.
SECTION = re.compile(r"^\s*(\d+(?:\.\d+)+)\.?\s+[A-Z]")
TOP_SECTION = re.compile(r"^(\d+)\.\s+[A-Z]")

#: OCPP 1.6 data type sections that a scenario cites (the operations chapters carry the rest).
EXTRA_1_6 = ("7.2",)


def _sort_key(section: str) -> tuple[int, ...]:
    return tuple(int(part) for part in section.split("."))


def part2_ids(text: str) -> list[str]:
    use_cases = {m.group(1) for line in text.splitlines() if (m := USE_CASE_TOC.match(line))}
    fr_ids = set(FR_ID.findall(text))
    generic = set(GENERIC_FR_ID.findall(text))
    return sorted(use_cases | fr_ids | generic)


def sections(text: str, chapters: range) -> list[str]:
    found = set()
    for line in text.splitlines():
        match = SECTION.match(line)
        if match and int(match.group(1).split(".")[0]) in chapters:
            found.add(match.group(1))
    return sorted(found, key=_sort_key)


def ids(text: str, version: str) -> list[str]:
    if version == "2.0.1":
        return part2_ids(text)
    if version == "2.0.1-j":
        return [f"OCPP-J:{s}" for s in sections(text, range(3, 10))]
    if version == "1.6-j":
        return [f"1.6J:{s}" for s in sections(text, range(3, 8))]
    if version == "1.6":
        found = set(sections(text, range(4, 6))) | set(EXTRA_1_6)
        return [f"1.6:{s}" for s in sorted(found, key=_sort_key)]
    raise ValueError(f"unknown version {version!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("spec", type=Path, help="text of the specification (pdftotext -layout)")
    parser.add_argument("--version", required=True, choices=["1.6", "1.6-j", "2.0.1", "2.0.1-j"])
    args = parser.parse_args(argv)
    for requirement in ids(args.spec.read_text(encoding="utf-8"), args.version):
        print(requirement)
    return 0


if __name__ == "__main__":
    sys.exit(main())
