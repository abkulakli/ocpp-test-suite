"""Subset matching of an expected payload fragment against an actual payload."""

from __future__ import annotations

from typing import Any

#: The single key of an alternatives object: ``{"$any_of": [a, b]}``.
ANY_OF = "$any_of"


def _same_scalar(expected: Any, actual: Any) -> bool:
    # bool is an int in Python; JSON keeps them apart, so do we.
    if isinstance(expected, bool) or isinstance(actual, bool):
        return isinstance(expected, bool) and isinstance(actual, bool) and expected == actual
    return expected == actual


def mismatch(expected: Any, actual: Any, path: str = "$") -> str | None:
    """Return why ``actual`` does not contain ``expected``, or ``None`` when it does.

    A dict matches when every expected key is present and matches. A list matches when every
    expected item matches at least one actual item (order and extra items do not matter).
    Anything else must be equal. An object whose only key is ``$any_of`` holds a list of
    alternatives; the actual value may match any one of them (for a field the specification
    allows several values for).
    """
    options = expected.get(ANY_OF) if isinstance(expected, dict) and len(expected) == 1 else None
    if isinstance(options, list):
        problems = [mismatch(option, actual, path) for option in options]
        if any(problem is None for problem in problems):
            return None
        return f"{_name(path)}: expected one of {_short(options)}, got {_short(actual)}"
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return f"{_name(path)}: expected an object, got {_short(actual)}"
        for key, want in expected.items():
            if key not in actual:
                return f"{_name(path, key)}: missing"
            problem = mismatch(want, actual[key], f"{path}.{key}")
            if problem:
                return problem
        return None
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return f"{_name(path)}: expected a list, got {_short(actual)}"
        for item in expected:
            if not any(mismatch(item, candidate, path) is None for candidate in actual):
                return f"{_name(path)}: no item matches {_short(item)}"
        return None
    if _same_scalar(expected, actual):
        return None
    return f"{_name(path)}: expected {_short(expected)}, got {_short(actual)}"


def _name(path: str, key: str | None = None) -> str:
    full = path if key is None else f"{path}.{key}"
    return full.removeprefix("$.") if full != "$" else full


def _short(value: Any) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."
