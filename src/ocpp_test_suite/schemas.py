"""Validate OCPP message payloads against the bundled JSON schemas.

The schemas live in ``schemas/v16``, ``schemas/v201`` and ``schemas/v21`` next to this module.
They are copied from the MIT-licensed ``ocpp`` package by ``tools/sync_schemas.py`` and
attributed in ``NOTICE``; the ``ocpp`` package itself is not needed at runtime.

File names follow the source package: OCPP 1.6 uses ``<Action>.json`` for a request and
``<Action>Response.json`` for a response; OCPP 2.0.1 and 2.1 use ``<Action>Request.json`` and
``<Action>Response.json``.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path
from typing import Any, Literal

from jsonschema import Draft6Validator

_ROOT = Path(__file__).with_name("schemas")
_ACTION = re.compile(r"[A-Za-z0-9]+")
_DIRS = {"1.6": "v16", "v16": "v16", "2.0.1": "v201", "v201": "v201", "2.1": "v21", "v21": "v21"}


def _version_dir(version: str) -> str:
    try:
        return _DIRS[version]
    except KeyError:
        raise ValueError(
            f"unsupported OCPP version {version!r}; use '1.6', '2.0.1' or '2.1'"
        ) from None


def _file_name(vdir: str, action: str, kind: str) -> str:
    if kind == "response":
        return f"{action}Response.json"
    return f"{action}.json" if vdir == "v16" else f"{action}Request.json"


@cache
def known_actions(version: str) -> frozenset[str]:
    """Names of the actions that have a bundled request schema for ``version``."""
    vdir = _version_dir(version)
    actions = set()
    for path in (_ROOT / vdir).glob("*.json"):
        stem = path.stem
        if vdir == "v16":
            if not stem.endswith("Response"):
                actions.add(stem)
        elif stem.endswith("Request"):
            actions.add(stem.removesuffix("Request"))
    return frozenset(actions)


@cache
def _validator(vdir: str, file_name: str) -> Draft6Validator | None:
    path = _ROOT / vdir / file_name
    if not path.is_file():
        return None
    # Draft 6 on purpose, whatever "$schema" a file declares: under draft 4 a float such as
    # 300.0 is not an integer, but JSON has one number type and encoders differ.
    return Draft6Validator(json.loads(path.read_text(encoding="utf-8")))


def validate(
    version: str,
    action: str,
    kind: Literal["request", "response"],
    payload: Any,
) -> list[str]:
    """Return ``"<json path>: <message>"`` strings; an empty list means the payload is valid.

    An action without a bundled schema yields a single error string. An unsupported version
    raises ``ValueError`` (it is a programming error, not a data error).
    """
    vdir = _version_dir(version)
    if not _ACTION.fullmatch(action):
        return [f"$: no {kind} schema for action {action!r} in OCPP {version}"]
    validator = _validator(vdir, _file_name(vdir, action, kind))
    if validator is None:
        return [f"$: no {kind} schema for action {action!r} in OCPP {version}"]
    errors = sorted(validator.iter_errors(payload), key=lambda e: [str(p) for p in e.path])
    return [f"{_json_path(e.absolute_path)}: {e.message}" for e in errors]


def _json_path(parts: Any) -> str:
    out = "$"
    for part in parts:
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
    return out
