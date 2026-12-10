"""Placeholder rendering for scenario values, and a small JSONPath reader.

``render`` replaces ``{{name}}`` and ``{{a.b.c}}`` placeholders inside strings, recursing into
dicts and lists. A string that is exactly one placeholder keeps the type of the value it points
to; a placeholder embedded in longer text is converted with ``str``. Two names are built in:
``now`` (UTC, ISO-8601 with milliseconds and a ``Z`` suffix) and ``uuid`` (a fresh UUID4 on
every use). Context entries win over the built-ins.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

_PLACEHOLDER = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")


class UnresolvedTemplate(Exception):  # noqa: N818 - part of the public interface
    """A placeholder names a value that the context does not hold."""

    def __init__(self, name: str) -> None:
        super().__init__(f"unresolved template placeholder: {name!r}")
        self.name = name


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


_BUILTINS = {"now": _now, "uuid": lambda: str(uuid.uuid4())}


def _lookup(name: str, ctx: dict[str, Any]) -> Any:
    parts = name.split(".")
    if not name or "" in parts:
        raise UnresolvedTemplate(name)
    if parts[0] in ctx:
        current: Any = ctx[parts[0]]
        rest = parts[1:]
    elif len(parts) == 1 and parts[0] in _BUILTINS:
        return _BUILTINS[parts[0]]()
    else:
        raise UnresolvedTemplate(name)
    for part in rest:
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            raise UnresolvedTemplate(name)
    return current


def render(value: Any, ctx: dict[str, Any]) -> Any:
    """Render every placeholder in ``value`` (a string, dict, list or scalar)."""
    if isinstance(value, str):
        whole = _PLACEHOLDER.fullmatch(value)
        if whole:
            return _lookup(whole.group(1), ctx)
        return _PLACEHOLDER.sub(lambda m: str(_lookup(m.group(1), ctx)), value)
    if isinstance(value, dict):
        return {key: render(item, ctx) for key, item in value.items()}
    if isinstance(value, list):
        return [render(item, ctx) for item in value]
    return value


_STEP = re.compile(r"\.([A-Za-z_][\w-]*)|\[(\d+)\]")


def jsonpath_get(doc: Any, path: str) -> Any:
    """Read ``path`` from ``doc``. Supports ``$``, ``.key`` and ``[n]``.

    Raises ``ValueError`` for a malformed path and ``KeyError`` when the path leads nowhere.
    """
    if not path.startswith("$"):
        raise ValueError(f"JSONPath must start with '$': {path!r}")
    current = doc
    pos = 1
    while pos < len(path):
        match = _STEP.match(path, pos)
        if not match:
            raise ValueError(f"unsupported JSONPath syntax at offset {pos}: {path!r}")
        pos = match.end()
        key, index = match.groups()
        try:
            if key is not None:
                if not isinstance(current, dict):
                    raise KeyError(key)
                current = current[key]
            else:
                if not isinstance(current, list):
                    raise KeyError(int(index))
                current = current[int(index)]
        except (KeyError, IndexError):
            step = key if key is not None else f"[{index}]"
            raise KeyError(f"{path}: nothing at {step}") from None
    return current
