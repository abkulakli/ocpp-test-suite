"""Load scenario YAML files into :class:`~ocpp_test_suite.model.Scenario` objects.

Layout: ``<root>/<vdir>/**/*.yaml`` (or ``.yml``) where ``vdir`` is ``v16`` (OCPP 1.6), ``v201``
(OCPP 2.0.1) or ``v21`` (OCPP 2.1). Files below a ``_fragments`` directory are not scenarios;
they hold step lists that scenarios pull in with ``include: _fragments/<file>.yaml`` (a path
relative to ``<root>/<vdir>/``; a ``v21/`` file also finds fragments of ``v201/``).

A ``v201/`` file with ``also: ["2.1"]`` is a 2.1 scenario too: loading 2.1 yields it with the
``v201.`` of its id replaced by ``v21.``, and ``source`` stays the 2.0.1 file.

Every problem in a user-supplied file raises :class:`ScenarioFileError`, which names the file
and, for step problems, the step as ``steps[<index>]`` (0-based). It is a
:class:`~ocpp_test_suite.adapters.SetupError`, so the CLI reports it without a traceback.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import replace
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from ocpp_test_suite._matching import ANY_OF, EMPTY, FUTURE, IGNORE_CASE, NOT_EMPTY
from ocpp_test_suite.adapters import SetupError
from ocpp_test_suite.model import (
    Await,
    Capture,
    Disconnect,
    Expect,
    Include,
    Reconnect,
    Scenario,
    Send,
    SendRaw,
    SetReply,
    Sleep,
    Step,
    Trigger,
)
from ocpp_test_suite.profile import FEATURES

FRAGMENTS_DIR = "_fragments"
_SUFFIXES = ("*.yaml", "*.yml")
#: libyaml reads the same documents several times faster; not every PyYAML build has it.
_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

#: Version directory name -> the ``ocpp`` value scenarios in it must declare.
VERSION_DIRS = {"v16": "1.6", "v201": "2.0.1", "v21": "2.1"}
_ALIASES = {"1.6": "v16", "2.0.1": "v201", "2.1": "v21"}

#: Step kind keys, in the order used to describe them in messages.
STEP_KINDS = (
    "send",
    "send_raw",
    "set_reply",
    "await",
    "capture",
    "sleep",
    "disconnect",
    "reconnect",
    "trigger",
    "include",
)

_DURATION = re.compile(r"^([0-9]+(?:\.[0-9]+)?)(ms|s)$")


class ScenarioFileError(SetupError):
    """A scenario file is unreadable, invalid, or conflicts with another."""

    def __init__(self, path: Path, message: str, note: str = "") -> None:
        self.path = path
        self.message = message
        super().__init__(f"{path}{note}: {message}")


def _also_note(scenario: Scenario) -> str:
    """What to add after the path of a shared file, whose own id starts with ``v201.``."""
    folder = next(part for part in reversed(scenario.source.parts) if part in VERSION_DIRS)
    return (
        ' (through its also: ["2.1"])'
        if scenario.id.startswith("v21.") and folder == "v201"
        else ""
    )


def duplicate_id_error(scenario: Scenario, first: Scenario) -> ScenarioFileError:
    """The error for ``scenario``, which has the id of the already loaded ``first``."""
    return ScenarioFileError(
        scenario.source,
        f"duplicate scenario id {scenario.id!r}, also defined in {first.source}{_also_note(first)}",
        _also_note(scenario),
    )


@cache
def _schema() -> dict:
    text = resources.files("ocpp_test_suite").joinpath("scenario_schema.json").read_text("utf-8")
    return json.loads(text)


@cache
def _file_validator() -> Draft202012Validator:
    return Draft202012Validator(_schema())


@cache
def _step_validator(kind: str) -> Draft202012Validator:
    return Draft202012Validator(
        {"$ref": f"#/$defs/step_{kind}", "$defs": _schema()["$defs"]},
    )


def _first_error(validator: Draft202012Validator, doc: Any) -> str | None:
    error = best_match(validator.iter_errors(doc))
    if error is None:
        return None
    where = ".".join(str(part) for part in error.absolute_path)
    return f"{where}: {error.message}" if where else error.message


def _seconds(value: int | float | str) -> float:
    if isinstance(value, str):
        number, unit = _DURATION.match(value).groups()  # type: ignore[union-attr]
        return float(number) / 1000 if unit == "ms" else float(number)
    return float(value)


def _expect(raw: dict | None) -> Expect:
    if not raw:
        return Expect()
    call_error = raw.get("call_error")
    if isinstance(call_error, str):
        call_error = [call_error]
    return Expect(
        within=_seconds(raw["within"]) if "within" in raw else None,
        match=raw.get("match"),
        call_error=tuple(call_error) if call_error else None,
        close_is_warn=raw.get("close_is_warn", False),
        no_answer_is_warn=raw.get("no_answer_is_warn", False),
        no_answer_is_ok=raw.get("no_answer_is_ok", False),
    )


def _build_step(kind: str, raw: dict) -> Step | Include:
    if kind == "send":
        return Send(
            raw["send"],
            raw.get("payload", {}),
            _expect(raw.get("expect")),
            raw.get("setup", False),
            raw.get("resend_while_pending", False),
        )
    if kind == "send_raw":
        return SendRaw(raw["send_raw"], _expect(raw.get("expect")))
    if kind == "set_reply":
        return SetReply(raw["set_reply"], raw.get("reply"), raw.get("call_error"))
    if kind == "await":
        return Await(
            raw["await"],
            _seconds(raw["within"]),
            raw.get("match"),
            raw.get("after_send", False),
        )
    if kind == "capture":
        return Capture(dict(raw["capture"]))
    if kind == "sleep":
        return Sleep(_seconds(raw["sleep"]))
    if kind == "disconnect":
        return Disconnect()
    if kind == "reconnect":
        return Reconnect()
    if kind == "trigger":
        return Trigger(raw["trigger"])
    return Include(raw["include"])


def _operator_problem(value: Any, path: str = "match") -> str | None:
    """Why a match operator inside ``value`` is malformed, or ``None`` when all are fine."""
    if isinstance(value, dict):
        for operator in (EMPTY, NOT_EMPTY, FUTURE):
            if operator not in value:
                continue
            if value[operator] is not True:
                return f"{path}: {operator} must be true"
            if len(value) > 1:
                return f"{path}: an object with {operator} must have no other keys"
        if IGNORE_CASE in value:
            if not isinstance(value[IGNORE_CASE], str):
                return f"{path}: {IGNORE_CASE} must be a string"
            if len(value) > 1:
                return f"{path}: an object with {IGNORE_CASE} must have no other keys"
        if ANY_OF in value:
            alternatives = value[ANY_OF]
            if not isinstance(alternatives, list) or not alternatives:
                return f"{path}: {ANY_OF} must be a non-empty list of alternatives"
            if len(value) > 1:
                return f"{path}: an object with {ANY_OF} must have no other keys"
        for key, item in value.items():
            problem = _operator_problem(item, f"{path}.{key}")
            if problem:
                return problem
    elif isinstance(value, list):
        for index, item in enumerate(value):
            problem = _operator_problem(item, f"{path}[{index}]")
            if problem:
                return problem
    return None


def _parse_step(raw: Any, path: Path, index: int) -> Step | Include:
    where = f"steps[{index}]"
    if not isinstance(raw, dict):
        raise ScenarioFileError(
            path, f"{where}: a step must be a mapping, got {type(raw).__name__}"
        )
    kind = next((key for key in raw if key in STEP_KINDS), None)
    if kind is None:
        unknown = ", ".join(repr(key) for key in raw) or "(empty step)"
        raise ScenarioFileError(
            path,
            f"{where}: unknown step key {unknown}; a step starts with one of: "
            + ", ".join(STEP_KINDS),
        )
    problem = _first_error(_step_validator(kind), raw)
    if problem:
        raise ScenarioFileError(path, f"{where} ({kind}): {problem}")
    if "resend_while_pending" in raw and raw.get("send") != "BootNotification":
        raise ScenarioFileError(
            path, f"{where} ({kind}): resend_while_pending is only for BootNotification"
        )
    match = raw.get("match") if kind == "await" else (raw.get("expect") or {}).get("match")
    problem = _operator_problem(match)
    if problem:
        raise ScenarioFileError(path, f"{where} ({kind}): {problem}")
    return _build_step(kind, raw)


def _read_yaml(path: Path) -> Any:
    try:
        return yaml.load(path.read_text(encoding="utf-8"), Loader=_YAML_LOADER)
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        detail = " ".join(str(exc).split())
        raise ScenarioFileError(path, f"invalid YAML: {detail}") from exc
    except OSError as exc:
        raise ScenarioFileError(path, f"cannot read file: {exc.strerror or exc}") from exc


def _resolve_steps(
    raw_steps: list, path: Path, roots: tuple[Path, ...], chain: tuple[Path, ...]
) -> list[Step]:
    """Parse ``raw_steps`` of ``path``; ``chain`` holds the files being included.

    An include is looked up in each of the version folders ``roots`` in turn and may not leave
    them.
    """
    steps: list[Step] = []
    for index, raw in enumerate(raw_steps):
        step = _parse_step(raw, path, index)
        if not isinstance(step, Include):
            steps.append(step)
            continue
        where = f"steps[{index}]"
        allowed = [root.resolve() for root in roots]
        targets = [(root / step.path).resolve() for root in roots]
        inside = [t for t in targets if any(t.is_relative_to(root) for root in allowed)]
        if not inside:
            folders = " and ".join(f"{root.name}/" for root in roots)
            raise ScenarioFileError(
                path, f"{where}: include {step.path!r} points outside {folders}"
            )
        target = next((t for t in inside if t.is_file()), inside[0])
        if target in chain:
            cycle = " -> ".join(p.name for p in (*chain, target))
            raise ScenarioFileError(path, f"{where}: include cycle ({cycle})")
        if not target.is_file():
            raise ScenarioFileError(path, f"{where}: include {step.path!r} does not exist")
        doc = _read_yaml(target)
        fragment = doc.get("steps") if isinstance(doc, dict) else doc
        if not isinstance(fragment, list) or not fragment:
            raise ScenarioFileError(
                target, "a fragment is a non-empty list of steps (or a mapping with 'steps')"
            )
        steps.extend(_resolve_steps(fragment, target, roots, (*chain, target)))
    return steps


def _needs(steps: Iterable[Step]) -> frozenset[str]:
    needs = {"send", "frames"}
    for step in steps:
        if isinstance(step, SendRaw):
            needs.add("send_raw")
        elif isinstance(step, SetReply):
            needs.add("set_reply")
        elif isinstance(step, Disconnect | Reconnect):
            needs.add("disconnect")
    return frozenset(needs)


def _read_scenario(path: Path, vdir: str) -> dict:
    """The document of a scenario file, checked except for its steps."""
    doc = _read_yaml(path)
    if not isinstance(doc, dict):
        raise ScenarioFileError(path, "a scenario file is a mapping with id, title, ocpp, ...")
    problem = _first_error(_file_validator(), doc)
    if problem:
        raise ScenarioFileError(path, problem)
    if not doc["id"].startswith(f"{vdir}."):
        raise ScenarioFileError(
            path, f"id {doc['id']!r} does not start with {vdir}. but the file is in {vdir}/"
        )
    if doc["ocpp"] != VERSION_DIRS[vdir]:
        raise ScenarioFileError(
            path, f"ocpp is {doc['ocpp']!r} but the file is in {vdir}/ ({VERSION_DIRS[vdir]})"
        )
    if "also" in doc and vdir != "v201":
        raise ScenarioFileError(path, "also: only a file in v201/ can say it")
    for name in doc.get("requires", ()):
        head, dot, feature = name.partition(".")
        if head == "features" and dot and feature not in FEATURES:
            raise ScenarioFileError(
                path,
                f"requires: unknown feature {name!r}; the known features are: "
                + ", ".join(FEATURES),
            )
    return doc


def _scenario(doc: dict, path: Path, roots: tuple[Path, ...]) -> Scenario:
    steps = tuple(_resolve_steps(doc["steps"], path, roots, (path.resolve(),)))
    return Scenario(
        id=doc["id"],
        title=doc["title"],
        ocpp=doc["ocpp"],
        spec_refs=tuple(doc["spec_refs"]),
        summary=doc["summary"],
        tags=tuple(doc.get("tags", ())),
        requires=tuple(doc.get("requires", ())),
        needs=_needs(steps),
        steps=steps,
        source=path,
    )


def _files(vroot: Path) -> list[Path]:
    """The scenario files below ``vroot``, fragments left out; none if the folder is absent."""
    found = sorted(p for suffix in _SUFFIXES for p in vroot.rglob(suffix))
    return [p for p in found if FRAGMENTS_DIR not in p.relative_to(vroot).parts]


def load_scenarios(
    root: Path,
    version: str,
    select: Iterable[str] = (),
    tags: Iterable[str] = (),
) -> list[Scenario]:
    """Load the scenarios of one OCPP version from ``<root>/<vdir>/``, sorted by id.

    ``version`` is the directory name (``v16``, ``v201``, ``v21``) or the OCPP version (``1.6``,
    ``2.0.1``, ``2.1``). ``select`` keeps scenarios whose id contains any of the given substrings;
    ``tags`` keeps scenarios that carry all of the given tags. Every file is validated even
    when it is filtered out, so a broken file is never silently ignored.

    2.1 is the files of ``v21/`` plus the ``v201/`` files that say ``also: ["2.1"]``. Of the
    other ``v201/`` files only the steps are left unread here; 2.0.1 checks them.
    """
    vdir = _ALIASES.get(version, version)
    if vdir not in VERSION_DIRS:
        raise ValueError(f"unknown version {version!r}; expected one of: {', '.join(VERSION_DIRS)}")
    vroot = Path(root) / vdir
    shared = Path(root) / "v201"
    roots = (vroot, shared) if vdir == "v21" else (vroot,)

    scenarios: dict[str, Scenario] = {}

    def add(scenario: Scenario) -> None:
        if scenario.id in scenarios:
            raise duplicate_id_error(scenario, scenarios[scenario.id])
        scenarios[scenario.id] = scenario

    for path in _files(vroot):
        add(_scenario(_read_scenario(path, vdir), path, roots))
    if vdir == "v21":
        for path in _files(shared):
            doc = _read_scenario(path, "v201")
            if "also" in doc:
                base = _scenario(doc, path, (shared,))
                add(replace(base, id="v21." + base.id.removeprefix("v201."), ocpp="2.1"))

    wanted_substrings = tuple(select)
    wanted_tags = frozenset(tags)
    return [
        s
        for _, s in sorted(scenarios.items())
        if (not wanted_substrings or any(sub in s.id for sub in wanted_substrings))
        and wanted_tags <= set(s.tags)
    ]
