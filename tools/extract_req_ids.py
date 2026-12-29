"""Print requirement ids from a local OCPP specification text. Ids only, never spec text.

The text comes from ``pdftotext -layout`` of a PDF you obtained from the Open Charge Alliance.
Nothing read from it is stored except the ids this tool prints.

    python tools/extract_req_ids.py spec.txt --version 2.0.1      # B01, B01.FR.01, FR.01 ...
    python tools/extract_req_ids.py spec.txt --version 2.0.1-j    # OCPP-J:4.2.3 ...
    python tools/extract_req_ids.py spec.txt --version 2.1        # B01, Q01.FR.01, FR.07 ...
    python tools/extract_req_ids.py spec.txt --version 2.1-j      # OCPP-J:4.2.3 ...
    python tools/extract_req_ids.py spec.txt --version 1.6        # 1.6:4.1, 1.6:5.3 ...
    python tools/extract_req_ids.py spec.txt --version 1.6-j      # 1.6J:4.2.3 ...

Which sections count as requirements is a choice made here and nowhere else:

* ``2.0.1``: use case ids (``B01``) from the table of contents, requirement ids
  (``B01.FR.02``, ``FR.03``) from the rows that define them. An id that is only named in a
  cross-reference list (one such id exists) is not listed.
* ``2.1`` reads the same way and also takes the blocks Q, R and S that 2.1 adds. ``2.1-j``
  reads the OCPP-J guide of 2.1 like ``2.0.1-j``.
* ``2.0.1-j`` and ``1.6-j``: numbered sections of chapters 3 and up (1.6-j: 3 to 7); ``2.0.1-j``
  also takes the whole chapters in ``EXTRA_2_0_1_J`` that a scenario cites.
* ``1.6``: numbered sections of the operations chapters 4 and 5, plus the data type section
  numbers in ``EXTRA_1_6`` that a scenario cites.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

#: A requirement is defined where its id starts a table row. An id that only appears inside a
#: sentence or a cross-reference list is not a requirement of its own and is not listed.
FR_ID = re.compile(r"^\s*([A-S]\d{2}\.FR\.\d{2,3})(?:\s|$)", re.MULTILINE)
GENERIC_FR_ID = re.compile(r"^\s*(FR\.\d{2,3})(?:\s|$)", re.MULTILINE)
USE_CASE_TOC = re.compile(r"^\s*([A-S]\d{2}) - \S")
#: A numbered section heading, in the table of contents or in the body.
SECTION = re.compile(r"^\s*(\d+(?:\.\d+)+)\.?\s+[A-Z]")
TOP_SECTION = re.compile(r"^(\d+)\.\s+[A-Z]")

#: OCPP 1.6 data type sections that a scenario cites (the operations chapters carry the rest).
EXTRA_1_6 = ("7.2",)
#: OCPP-J 2.0.1 chapter 9 (customData) is cited as a whole: it has no numbered subsections.
EXTRA_2_0_1_J = ("9",)


def _sort_key(section: str) -> tuple[int, ...]:
    return tuple(int(part) for part in section.split("."))


def part2_ids(text: str, last_block: str = "P") -> list[str]:
    """Use case, requirement and generic ids; blocks run from A to ``last_block``."""
    use_cases = {m.group(1) for line in text.splitlines() if (m := USE_CASE_TOC.match(line))}
    fr_ids = set(FR_ID.findall(text))
    generic = set(GENERIC_FR_ID.findall(text))
    found = use_cases | fr_ids | generic
    return sorted(i for i in found if i.startswith("FR.") or i[0] <= last_block)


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
    if version == "2.1":
        return part2_ids(text, "S")
    if version in ("2.0.1-j", "2.1-j"):
        found = sections(text, range(3, 10))
        if version == "2.0.1-j":
            found = sorted([*found, *EXTRA_2_0_1_J], key=_sort_key)
        return [f"OCPP-J:{s}" for s in found]
    if version == "1.6-j":
        return [f"1.6J:{s}" for s in sections(text, range(3, 8))]
    if version == "1.6":
        found = set(sections(text, range(4, 6))) | set(EXTRA_1_6)
        return [f"1.6:{s}" for s in sorted(found, key=_sort_key)]
    raise ValueError(f"unknown version {version!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("spec", type=Path, help="text of the specification (pdftotext -layout)")
    versions = ["1.6", "1.6-j", "2.0.1", "2.0.1-j", "2.1", "2.1-j"]
    parser.add_argument("--version", required=True, choices=versions)
    args = parser.parse_args(argv)
    for requirement in ids(args.spec.read_text(encoding="utf-8"), args.version):
        print(requirement)
    return 0


if __name__ == "__main__":
    sys.exit(main())
