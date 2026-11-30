"""Pin every condition of the package to True and to False and see which tests go red.

This is the harness behind the MC/DC claim in ``docs/mcdc-phase1.md``. No tool measures MC/DC
for Python, so the number is derived the way this script derives it:

1. Find every decision in ``src/ocpp_test_suite``: the test of an ``if``, a conditional
   expression, a ``while`` and a comprehension filter, plus every ``and`` / ``or`` that is used
   as a value. A decision is split into its conditions: the atomic predicates left after
   ``and``, ``or`` and ``not`` are taken apart. The last operand of a value ``or`` / ``and``
   that is a literal (``x or []``, ``x or "none"``) is a default value, not a condition, and is
   left out. Constants and the ``__main__`` guard are left out too.
2. For each condition make two copies of the tree in a scratch directory. In one the condition
   is replaced by ``True``, in the other by ``False`` (a "pin"). Run the unit suite on each copy
   with ``-x`` and record the first test that fails.
3. A condition is **pinned** (the pinning rule) when at least one of its two pins turns a test
   red. It is pinned **with both values** when each pin does. The real tree is never edited.

A test that is the first red test for pins in many different decisions says little about any one
of them: it walks a whole path, so almost anything forced the wrong way breaks it. Such a test is
called *generic* (it is the first red test for pins in ``--generic-at`` different decisions, 20
by default). For every pin that only a generic test reported, ``run`` runs the suite a second time
with all generic tests deselected. If that run is red, the pin is *specific* and names the test
that noticed it; if it stays green, the pin is *generic-only*. Those pins are listed in the report
and marked "(generic)" in the tables, so a reader can see which pins a broad test witnesses. The
report prints two ratios: the pinning rule and both values.

    python tools/mcdc_pin.py run --out pins.json [--jobs 12] [--only adapters/simitnow.py]
    python tools/mcdc_pin.py report pins.json              # the numbers
    python tools/mcdc_pin.py markdown pins.json            # the tables for docs/mcdc-phase1.md
    python tools/mcdc_pin.py list                          # the conditions, no test run

Set ``MCDC_PIN_IGNORE`` (comma separated names) to keep extra local directories out of the
scratch copy.

``run`` needs the dev dependencies and a few minutes of CPU per hundred conditions.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = Path("src") / "ocpp_test_suite"
LITERALS = (ast.Constant, ast.List, ast.Dict, ast.Tuple, ast.Set, ast.JoinedStr)
_BASE_IGNORE = (
    ".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".coverage", "*.egg-info",
    "reports",
)  # fmt: skip
#: Extra names to leave out of the scratch copy, comma separated, for example a local
#: directory that holds notes or build output. Read when the harness copies the tree.
IGNORE_ENV = "MCDC_PIN_IGNORE"


def copy_ignore() -> Callable[[str, list[str]], set[str]]:
    """The ``ignore`` argument for the scratch copy: built-in names plus ``$MCDC_PIN_IGNORE``."""
    extra = [name.strip() for name in os.environ.get(IGNORE_ENV, "").split(",") if name.strip()]
    return shutil.ignore_patterns(*_BASE_IGNORE, *extra)


# -- finding the conditions ---------------------------------------------------------------------


@dataclass(frozen=True)
class Condition:
    file: str  # relative to src/ocpp_test_suite, with forward slashes
    line: int  # 1-based line of the condition
    start: int  # byte offsets into the file
    end: int
    text: str
    decision: str  # "<file>:<line>:<col>" of the decision it belongs to
    decision_line: int

    @property
    def key(self) -> str:
        return f"{self.file}:{self.start}-{self.end}"


def _atoms(node: ast.expr) -> list[ast.expr]:
    if isinstance(node, ast.BoolOp):
        return [a for value in node.values for a in _atoms(value)]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return _atoms(node.operand)
    return [node]


def _is_main_guard(test: ast.expr) -> bool:
    return (
        isinstance(test, ast.Compare)
        and isinstance(test.left, ast.Name)
        and test.left.id == "__name__"
    ) or (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING")


def _consumed_boolops(node: ast.expr) -> set[int]:
    """ids of the BoolOps that ``_atoms`` takes apart, so the value-context scan skips them."""
    found: set[int] = set()
    if isinstance(node, ast.BoolOp):
        found.add(id(node))
        for value in node.values:
            found |= _consumed_boolops(value)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        found |= _consumed_boolops(node.operand)
    return found


def _value_atoms(node: ast.BoolOp) -> list[ast.expr]:
    """Conditions of an and/or used as a value; a trailing literal default is not one."""
    values = list(node.values)
    if isinstance(values[-1], LITERALS):
        values = values[:-1]
    return [a for value in values for a in _atoms(value)]


def find_conditions(path: Path, rel: str) -> list[Condition]:
    data = path.read_bytes()
    tree = ast.parse(data)
    lines = data.split(b"\n")
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln) + 1)

    def offset(lineno: int, col: int) -> int:
        return starts[lineno - 1] + col

    out: dict[str, Condition] = {}
    consumed: set[int] = set()

    def add(atoms: list[ast.expr], decision: ast.AST) -> None:
        d_id = f"{rel}:{decision.lineno}:{decision.col_offset}"
        for atom in atoms:
            if isinstance(atom, ast.Constant):
                continue
            start = offset(atom.lineno, atom.col_offset)
            end = offset(atom.end_lineno, atom.end_col_offset)
            cond = Condition(
                rel, atom.lineno, start, end,
                " ".join(data[start:end].decode().split()), d_id, decision.lineno,
            )  # fmt: skip
            out[cond.key] = cond

    tests: list[ast.expr] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.If | ast.IfExp | ast.While):
            tests.append(node.test)
        elif isinstance(node, ast.comprehension):
            tests.extend(node.ifs)
    for test in tests:
        if _is_main_guard(test):
            continue
        consumed |= _consumed_boolops(test)
        add(_atoms(test), test)
    for node in ast.walk(tree):
        if isinstance(node, ast.BoolOp) and id(node) not in consumed:
            consumed |= _consumed_boolops(node)
            add(_value_atoms(node), node)
    return sorted(out.values(), key=lambda c: c.start)


def package_files(root: Path, only: str | None = None) -> list[tuple[Path, str]]:
    base = root / PACKAGE
    files = sorted(p for p in base.rglob("*.py") if "__pycache__" not in p.parts)
    pairs = [(p, p.relative_to(base).as_posix()) for p in files]
    return [(p, r) for p, r in pairs if only is None or only in r]


def all_conditions(root: Path, only: str | None = None) -> list[Condition]:
    return [c for path, rel in package_files(root, only) for c in find_conditions(path, rel)]


# -- running the pins ---------------------------------------------------------------------------

FAILED = re.compile(r"^(?:FAILED|ERROR) (\S+?)(?: - .*)?$", re.M)


def _short(nodeid: str) -> str:
    return re.sub(r"\.py::", "::", nodeid.removeprefix("tests/"))


def _pytest(copy: Path, extra: list[str], timeout: int) -> tuple[str, list[str]]:
    env = {**os.environ, "PYTHONPATH": str(copy / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    cmd = [
        sys.executable, "-m", "pytest", "-q", "-x", "--tb=no", "-rfE", "-p", "no:cacheprovider",
        *extra,
    ]  # fmt: skip
    try:
        done = subprocess.run(
            cmd, cwd=copy, env=env, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return "timeout", []
    failed = sorted({_short(m) for m in FAILED.findall(done.stdout)})
    if done.returncode == 0:
        return "green", []
    return ("red" if done.returncode == 1 else "error"), failed


def _splice(data: bytes, cond: Condition, value: bool) -> bytes:
    return data[: cond.start] + (b"(True)" if value else b"(False)") + data[cond.end :]


class Workers:
    """A pool of scratch copies of the tree; one pin at a time runs in each copy."""

    def __init__(self, jobs: int, timeout: int, test_args: list[str]) -> None:
        self.jobs, self.timeout, self.test_args = jobs, timeout, test_args
        self.work = Path(tempfile.mkdtemp(prefix="mcdc-pin-"))
        copies = []
        for i in range(jobs):
            copy = self.work / f"w{i}"
            shutil.copytree(ROOT, copy, ignore=copy_ignore())
            copies.append(copy)
        status, _ = _pytest(copies[0], test_args, timeout * 4)
        if status != "green":
            self.close()
            sys.exit(f"the unchanged tree does not pass its tests ({status}); fix that first")
        probe = subprocess.run(
            [sys.executable, "-c", "import ocpp_test_suite as m; print(m.__file__)"],
            cwd=copies[0], env={**os.environ, "PYTHONPATH": str(copies[0] / "src")},
            capture_output=True, text=True,
        )  # fmt: skip
        if str(copies[0]) not in probe.stdout:
            self.close()
            sys.exit(f"the copy does not import its own sources: {probe.stdout.strip()}")
        self.pool = copies
        self.lock = threading.Lock()
        self.done = 0

    def close(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)

    def pin(self, cond: Condition, value: bool, extra: list[str] = ()) -> dict:
        with self.lock:
            copy = self.pool.pop()
        try:
            target = copy / PACKAGE / cond.file
            original = target.read_bytes()
            target.write_bytes(_splice(original, cond, value))
            try:
                status, failed = _pytest(copy, [*self.test_args, *extra], self.timeout)
            finally:
                target.write_bytes(original)
            return {"status": status, "failed": failed}
        finally:
            with self.lock:
                self.pool.append(copy)

    def pin_condition(self, cond: Condition, total: int) -> dict:
        row = {**cond.__dict__, "pins": {}}
        for value in (True, False):
            row["pins"][str(value)] = self.pin(cond, value)
        with self.lock:
            self.done += 1
            print(f"[{self.done}/{total}] {cond.file}:{cond.line}", flush=True)
        return row

    def refine(self, rows: list[dict], generic_at: int) -> None:
        """Re-run, without the generic tests, every pin that only a generic test reported."""
        generic = generic_tests(rows, generic_at)
        deselect = [f"--deselect={_long(t)}" for t in sorted(generic)]
        todo = [
            (row, value, pin)
            for row in rows
            for value, pin in row["pins"].items()
            if _red(pin) and pin["failed"] and all(t in generic for t in pin["failed"])
        ]
        print(f"refining {len(todo)} pins that only a generic test reported", flush=True)

        def one(item) -> None:
            row, value, pin = item
            cond = Condition(**{k: row[k] for k in Condition.__dataclass_fields__})
            pin["refined"] = self.pin(cond, value == "True", deselect)

        with ThreadPoolExecutor(self.jobs) as ex:
            list(ex.map(one, todo))


def run_pins(
    conditions: list[Condition],
    jobs: int,
    timeout: int,
    test_args: list[str],
    out: Path | None,
    generic_at: int,
) -> list[dict]:
    workers = Workers(jobs, timeout, test_args)
    try:
        with ThreadPoolExecutor(jobs) as ex:
            rows = list(ex.map(lambda c: workers.pin_condition(c, len(conditions)), conditions))
        if out is not None:
            out.write_text(json.dumps(rows, indent=1))
        workers.refine(rows, generic_at)
        return rows
    finally:
        workers.close()


def refine_rows(rows: list[dict], jobs: int, timeout: int, test_args: list[str], at: int) -> None:
    for row in rows:
        for pin in row["pins"].values():
            pin.pop("refined", None)
    workers = Workers(jobs, timeout, test_args)
    try:
        workers.refine(rows, at)
    finally:
        workers.close()


def _long(short: str) -> str:
    """``test_x::test_y`` back to a pytest node id."""
    module, _, name = short.partition("::")
    return f"tests/{module}.py::{name}"


# -- reading the results --------------------------------------------------------------------------


def _red(pin: dict) -> bool:
    return pin["status"] in ("red", "error", "timeout")


def generic_tests(rows: list[dict], at: int) -> set[str]:
    """Tests that were the first red test for pins in ``at`` or more different decisions."""
    decisions: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        for pin in row["pins"].values():
            for test in pin["failed"]:
                decisions[test].add(row["decision"])
    return {t for t, d in decisions.items() if len(d) >= at}


def classify(row: dict, generic: set[str]) -> dict:
    """Per pin: red or not, and red through a specific (non-generic) test or not."""
    info = {}
    for value, pin in row["pins"].items():
        failed = pin["failed"]
        refined = pin.get("refined")
        specific = any(t not in generic for t in failed) or (_red(pin) and not failed)
        best = _best(failed, generic)
        if refined is not None and _red(refined):
            specific = True
            best = refined["failed"][0] if refined["failed"] else "-"
        info[value] = {
            "red": _red(pin),
            "specific": specific,
            "status": pin["status"],
            "best": best,
        }
    return info


def _best(failed: list[str], generic: set[str]) -> str:
    if not failed:
        return "-"
    specific = [t for t in failed if t not in generic]
    return (specific or failed)[0]


def summarize(rows: list[dict], at: int, generic: set[str] | None = None) -> dict:
    """The counts for ``rows``; ``generic`` defaults to the tests these rows make generic."""
    generic = generic_tests(rows, at) if generic is None else generic
    n = len(rows)
    pinned = both = 0
    unpinned: list[str] = []
    generic_only: list[str] = []
    timeouts = 0
    for row in rows:
        info = classify(row, generic)
        t, f = info["True"], info["False"]
        timeouts += (t["status"] == "timeout") + (f["status"] == "timeout")
        if t["red"] or f["red"]:
            pinned += 1
        else:
            unpinned.append(f"{row['file']}:{row['line']} {row['text']}")
        if t["red"] and f["red"]:
            both += 1
        for value, pin in info.items():
            if pin["red"] and not pin["specific"]:
                generic_only.append(f"{row['file']}:{row['line']} pinned {value}: {row['text']}")
    return {
        "conditions": n, "pinned": pinned, "both": both,
        "unpinned": unpinned, "generic_only_pins": generic_only, "timeouts": timeouts,
        "generic_tests": sorted(generic), "mutants": 2 * n,
    }  # fmt: skip


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "n/a"


def print_report(rows: list[dict], at: int) -> None:
    s = summarize(rows, at)
    n = s["conditions"]
    print(f"conditions: {n}  mutants: {s['mutants']}  timeouts counted red: {s['timeouts']}")
    print(f"pin rule (one pin red):              {s['pinned']}/{n} = {_pct(s['pinned'], n)}")
    print(f"both values red:                     {s['both']}/{n} = {_pct(s['both'], n)}")
    print(
        f"generic tests (first red test for pins in >= {at} decisions): {len(s['generic_tests'])}"
    )
    for test in s["generic_tests"]:
        print(f"  {test}")
    print(f"conditions no pin turned red: {len(s['unpinned'])}")
    for line in s["unpinned"]:
        print(f"  {line}")
    print(f"pins only a generic test notices: {len(s['generic_only_pins'])}")
    for line in s["generic_only_pins"]:
        print(f"  {line}")


def summary_table(rows: list[dict], at: int) -> list[str]:
    """One line per source file, then the total, with the counts behind the two ratios."""
    by_file: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_file[row["file"]].append(row)
    out = [
        "| File | Conditions | Pinned | Both values red |",
        "| --- | ---: | ---: | ---: |",
    ]
    for file, items in [*by_file.items(), ("**Total**", rows)]:
        s = summarize(items, at, generic_tests(rows, at))  # the whole run decides what is generic
        n = s["conditions"]
        out.append(f"| {file} | {n} | {s['pinned']} | {s['both']} |")
    return [*out, ""]


def markdown(rows: list[dict], at: int) -> str:
    generic = generic_tests(rows, at)
    by_file: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_file[row["file"]].append(row)
    out: list[str] = summary_table(rows, at)
    for file, items in by_file.items():
        out += [
            f"### {file}", "",
            "| Line | Condition | Red when pinned True | Red when pinned False | Status |",
            "| --- | --- | --- | --- | --- |",
        ]  # fmt: skip
        for row in items:
            info = classify(row, generic)
            cells = []
            for value in ("True", "False"):
                pin = info[value]
                if not pin["red"]:
                    cells.append("-")
                elif pin["status"] == "timeout":
                    cells.append("(hangs)")
                else:
                    mark = "" if pin["specific"] else " (generic)"
                    cells.append(f"{pin['best']}{mark}")
            t, f = info["True"], info["False"]
            if not (t["red"] or f["red"]):
                status = "NOT PINNED"
            elif t["red"] and f["red"]:
                status = "both values" if t["specific"] and f["specific"] else "both, generic"
            else:
                status = "one value"
            text = row["text"].replace("|", "\\|")
            out.append(f"| {row['line']} | `{text}` | {cells[0]} | {cells[1]} | {status} |")
        out.append("")
    return "\n".join(out)


def _select(conditions: list[Condition], only: list[str] | None) -> list[Condition]:
    """Keep conditions whose file contains an ``only`` token, or that match ``file:line``."""
    if not only:
        return conditions
    return [
        c
        for c in conditions
        if any(o in c.file if ":" not in o else o == f"{c.file}:{c.line}" for o in only)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    only_help = "only these files (a path fragment) or conditions (file.py:line); repeatable"

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 4))
        p.add_argument("--timeout", type=int, default=150, help="seconds per test run")
        p.add_argument("--generic-at", type=int, default=20)
        p.add_argument("--tests", nargs="*", default=["tests", "--ignore=tests/acceptance"])

    run = sub.add_parser("run", help="pin every condition and record the red tests")
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--only", nargs="*", help=only_help)
    common(run)
    refine = sub.add_parser("refine", help="redo the generic-only check on a results file")
    refine.add_argument("results", type=Path)
    common(refine)
    for name in ("report", "markdown"):
        p = sub.add_parser(name)
        p.add_argument("results", type=Path)
        p.add_argument("--generic-at", type=int, default=20)
    listing = sub.add_parser("list", help="print the conditions without running tests")
    listing.add_argument("--only", nargs="*", help=only_help)
    args = parser.parse_args()
    if args.cmd == "list":
        conditions = _select(all_conditions(ROOT), args.only)
        for c in conditions:
            print(f"{c.file}:{c.line}  {c.text}")
        print(f"{len(conditions)} conditions")
    elif args.cmd == "run":
        conditions = _select(all_conditions(ROOT), args.only)
        rows = run_pins(conditions, args.jobs, args.timeout, args.tests, args.out, args.generic_at)
        args.out.write_text(json.dumps(rows, indent=1))
        print_report(rows, args.generic_at)
    elif args.cmd == "refine":
        rows = json.loads(args.results.read_text())
        refine_rows(rows, args.jobs, args.timeout, args.tests, args.generic_at)
        args.results.write_text(json.dumps(rows, indent=1))
        print_report(rows, args.generic_at)
    else:
        rows = json.loads(args.results.read_text())
        if args.cmd == "report":
            print_report(rows, args.generic_at)
        else:
            print(markdown(rows, args.generic_at))


if __name__ == "__main__":
    main()
