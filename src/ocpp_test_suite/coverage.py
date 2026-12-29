"""The requirements matrix: which requirements the packaged scenarios cover.

A matrix file lists requirement ids (a use case, a requirement of it, or a section number of
the OCPP-J guide). Whether a requirement is covered is never stored: it is derived from the
``spec_refs`` of the scenarios. The only stored states are ``planned`` (the default) and
``not_wire_testable``, which needs a reason of one line.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

PLANNED = "planned"
NOT_WIRE_TESTABLE = "not_wire_testable"
STATUSES = (PLANNED, NOT_WIRE_TESTABLE)

README_START = "<!-- coverage:start -->"
README_END = "<!-- coverage:end -->"

#: The matrix file name of each OCPP version, inside the coverage directory.
MATRIX_FILES = {"1.6": "v16.yaml", "2.0.1": "v201.yaml", "2.1": "v21.yaml"}
VERSION_TITLES = {"1.6": "OCPP 1.6", "2.0.1": "OCPP 2.0.1", "2.1": "OCPP 2.1"}

BLOCKS_16 = (
    "Operations (CP→CS)",
    "Operations (CS→CP)",
    "Data types (cited sections only)",
    "OCPP-J",
    "Security extension",
)
BLOCKS_201 = {
    "A": "A Security",
    "B": "B Provisioning",
    "C": "C Authorization",
    "D": "D Local Authorization List Management",
    "E": "E Transactions",
    "F": "F Remote Control",
    "G": "G Availability",
    "H": "H Reservation",
    "I": "I Tariff and Cost",
    "J": "J Meter Values",
    "K": "K Smart Charging",
    "L": "L Firmware Management",
    "M": "M ISO 15118 Certificate Management",
    "N": "N Diagnostics",
    "O": "O Display Message",
    "P": "P Data Transfer",
}
#: OCPP 2.1 keeps the blocks of 2.0.1 and adds three of its own.
BLOCKS_21 = {
    **BLOCKS_201,
    "Q": "Q Bidirectional Power Transfer",
    "R": "R DER Control",
    "S": "S Battery Swapping",
}
GENERIC_BLOCK = "Generic requirements"
OCPP_J_BLOCK = "OCPP-J"
#: The OCPP 1.6 security extension; its refs are "1.6S:<section>".
SECURITY_BLOCK = BLOCKS_16[4]
#: Rows shown below the total instead of inside it (they list only the sections a scenario cites,
#: so adding them would flatter the percentage).
OUTSIDE_TOTAL = frozenset({BLOCKS_16[2]})
BLOCK_ORDER = {
    "1.6": BLOCKS_16,
    "2.0.1": (*BLOCKS_201.values(), GENERIC_BLOCK, OCPP_J_BLOCK),
    "2.1": (*BLOCKS_21.values(), GENERIC_BLOCK, OCPP_J_BLOCK),
}

_USE_CASE = re.compile(r"^([A-S])\d{2}(\.FR\.\d{2,3})?$")
_GENERIC = re.compile(r"^FR\.\d{2,3}$")


class MatrixError(Exception):
    """A matrix file that cannot be read at all."""


@dataclass(frozen=True)
class Requirement:
    id: str
    status: str = PLANNED
    reason: str | None = None


@dataclass(frozen=True)
class BlockRow:
    block: str
    covered: int
    total: int
    not_wire_testable: int

    @property
    def percent(self) -> str:
        return _percent(self.covered, self.total)


def _percent(covered: int, total: int) -> str:
    return f"{(200 * covered + total) // (2 * total)}%" if total else "-"


def load_matrix(path: Path) -> dict[str, Requirement]:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise MatrixError(f"cannot read {path}: {exc}") from exc
    entries = doc.get("requirements") if isinstance(doc, dict) else None
    if not isinstance(entries, dict):
        raise MatrixError(f"{path}: expected a 'requirements' mapping")
    matrix: dict[str, Requirement] = {}
    for key, value in entries.items():
        value = value or {}
        if not isinstance(value, dict):
            raise MatrixError(f"{path}: {key}: expected a mapping, got {value!r}")
        matrix[str(key)] = Requirement(
            str(key), str(value.get("status", PLANNED)), value.get("reason")
        )
    return matrix


def block_of(version: str, ref: str) -> str:
    """The functional block (or chapter group) a requirement id belongs to."""
    if version == "1.6":
        if ref.startswith("1.6J:"):
            return OCPP_J_BLOCK
        if ref.startswith("1.6S:"):
            return SECURITY_BLOCK
        chapter = ref.removeprefix("1.6:").split(".")[0]
        return {"4": BLOCKS_16[0], "5": BLOCKS_16[1], "7": BLOCKS_16[2]}.get(chapter, "Other")
    if ref.startswith("OCPP-J:"):
        return OCPP_J_BLOCK
    if _GENERIC.match(ref):
        return GENERIC_BLOCK
    match = _USE_CASE.match(ref)
    blocks = BLOCKS_21 if version == "2.1" else BLOCKS_201
    return blocks[match.group(1)] if match and match.group(1) in blocks else "Other"


def cited_refs(scenarios: Iterable) -> set[str]:
    return {ref for scenario in scenarios for ref in scenario.spec_refs}


def problems(matrix: dict[str, Requirement], cited: set[str], file_name: str) -> list[str]:
    """Everything that makes ``coverage --check`` fail for one matrix, one line each."""
    found = [
        f"{ref}: cited by a scenario but not in the coverage matrix ({file_name})"
        for ref in sorted(cited - matrix.keys())
    ]
    for req in matrix.values():
        if req.status not in STATUSES:
            found.append(
                f"{req.id}: status must be planned or not_wire_testable, got {req.status!r}"
            )
        elif req.status == NOT_WIRE_TESTABLE:
            if not (isinstance(req.reason, str) and req.reason.strip()):
                found.append(f"{req.id}: not_wire_testable needs a one-line reason")
            if req.id in cited:
                found.append(f"{req.id}: cited by a scenario but marked not_wire_testable")
    return found


def summarize(version: str, matrix: dict[str, Requirement], cited: set[str]) -> list[BlockRow]:
    """Covered and total counts per block; blocks with no entry are left out."""
    counts: dict[str, list[int]] = {}
    for req in matrix.values():
        row = counts.setdefault(block_of(version, req.id), [0, 0, 0])
        if req.status == NOT_WIRE_TESTABLE:
            row[2] += 1
            continue
        row[1] += 1
        row[0] += req.id in cited
    order = BLOCK_ORDER[version]
    names = sorted(counts, key=lambda b: order.index(b) if b in order else len(order))
    return [BlockRow(name, *counts[name]) for name in names]


def render_markdown(tables: dict[str, list[BlockRow]]) -> str:
    """The README block body: one table per OCPP version."""
    parts = [
        "A requirement counts as covered only when a scenario checks the CSMS's behavior for it. "
        "A packaged scenario cites exactly the requirements it checks, so a requirement that "
        "binds only the charging station is never cited. "
        "Requirements marked not wire-testable are counted apart and left out of the totals. "
        "In the OCPP 2.0.1 and 2.1 tables a use case and each of its functional requirements are "
        "separate rows, so the totals count both. A row listed below a total is not part of it.",
    ]
    for version, rows in tables.items():
        inside = [r for r in rows if r.block not in OUTSIDE_TOTAL]
        outside = [r for r in rows if r.block in OUTSIDE_TOTAL]
        covered = sum(r.covered for r in inside)
        total = sum(r.total for r in inside)
        lines = [
            f"#### {VERSION_TITLES[version]}",
            "",
            "| Block | Covered | Total | Percent | Not wire-testable |",
            "| --- | ---: | ---: | ---: | ---: |",
            *(
                f"| {r.block} | {r.covered} | {r.total} | {r.percent} | {r.not_wire_testable} |"
                for r in inside
            ),
            f"| **Total** | {covered} | {total} | {_percent(covered, total)} "
            f"| {sum(r.not_wire_testable for r in inside)} |",
            *(
                f"| {r.block} (not in the total) | {r.covered} | {r.total} | {r.percent} "
                f"| {r.not_wire_testable} |"
                for r in outside
            ),
        ]
        parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n"


def readme_block(text: str) -> str | None:
    """The text between the markers (without the line breaks next to them), or None."""
    start, end = text.find(README_START), text.find(README_END)
    if start < 0 or end < start:
        return None
    return text[start + len(README_START) : end].strip("\n") + "\n"


def with_readme_block(text: str, block: str) -> str:
    start, end = text.index(README_START), text.index(README_END)
    return f"{text[: start + len(README_START)]}\n{block}{text[end:]}"
