"""Subset matching of an expected payload fragment against an actual payload."""

from __future__ import annotations

import time
from typing import Any

from ocpp_test_suite._iso import unix_seconds

#: The single key of an alternatives object: ``{"$any_of": [a, b]}``.
ANY_OF = "$any_of"
#: The single key of an operator object, whose value is ``true``: ``{"$empty": true}``.
EMPTY = "$empty"
NOT_EMPTY = "$not_empty"
FUTURE = "$future"
#: The single key of an operator object whose value is a string: ``{"$ignore_case": "a1"}``.
IGNORE_CASE = "$ignore_case"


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

    ``{"$empty": true}`` wants nothing: an absent key, ``null``, or an empty string, list or
    object. ``{"$not_empty": true}`` wants a present value that is none of those.
    ``{"$future": true}`` wants a timestamp later than now; one without a zone is read as UTC.
    ``{"$ignore_case": "text"}`` wants that text, written in any case (for a case-insensitive
    type such as identifierString).
    """
    operator = _operator(expected)
    if operator == EMPTY:
        if _is_empty(actual):
            return None
        return f"{_name(path)}: expected nothing, got {_short(actual)}"
    if operator == NOT_EMPTY:
        if not _is_empty(actual):
            return None
        return f"{_name(path)}: expected a value, got {_short(actual)}"
    if operator == FUTURE:
        if _is_future(actual):
            return None
        return f"{_name(path)}: expected a time in the future, got {_short(actual)}"
    if operator == IGNORE_CASE:
        wanted = expected[IGNORE_CASE]
        if _same_text(wanted, actual):
            return None
        return f"{_name(path)}: expected {_short(wanted)} in any case, got {_short(actual)}"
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
                if _accepts_absent(want):
                    continue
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


def _operator(expected: Any) -> str | None:
    """The operator ``expected`` stands for, or ``None`` when it is an ordinary value."""
    if isinstance(expected, dict) and len(expected) == 1:
        key, value = next(iter(expected.items()))
        if key in (EMPTY, NOT_EMPTY, FUTURE) and value is True:
            return key
        # Whatever a placeholder left here, the object stays an operator, never a value.
        if key == IGNORE_CASE:
            return key
    return None


def _accepts_absent(expected: Any) -> bool:
    if _operator(expected) == EMPTY:
        return True
    if isinstance(expected, dict) and len(expected) == 1:
        options = expected.get(ANY_OF)
        return isinstance(options, list) and any(_accepts_absent(option) for option in options)
    return False


def _same_text(wanted: Any, actual: Any) -> bool:
    return (
        isinstance(wanted, str)
        and isinstance(actual, str)
        and wanted.casefold() == actual.casefold()
    )


def _is_empty(value: Any) -> bool:
    # 0 and false are values.
    return value is None or (isinstance(value, str | list | dict) and not value)


def _is_future(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    # RFC 3339 allows a lower-case "t" and "z"; the reader knows the upper-case ones.
    moment = unix_seconds(value.upper())
    # unix_seconds answers "now" for text it cannot read, so read the clock after it.
    return moment > time.time()


def _name(path: str, key: str | None = None) -> str:
    full = path if key is None else f"{path}.{key}"
    return full.removeprefix("$.")


def _short(value: Any) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."
