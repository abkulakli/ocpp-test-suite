"""Subset matching of expected payload fragments."""

from __future__ import annotations

import pytest

from ocpp_test_suite._matching import mismatch


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ({"status": "Accepted"}, {"status": "Accepted", "x": 1}),
        ({"a": {"b": 1}}, {"a": {"b": 1, "c": 2}}),
        ({"n": 5}, {"n": 5.0}),
        ({"l": [{"k": 1}]}, {"l": [{"k": 0}, {"k": 1, "z": 2}]}),
        ({"l": []}, {"l": [1]}),
        ({"b": True}, {"b": True}),
        ({}, {"anything": 1}),
        ({"s": {"$any_of": ["Invalid", "Unknown"]}}, {"s": "Unknown"}),
        ({"s": {"$any_of": ["Invalid", "Unknown"]}}, {"s": "Invalid"}),
        ({"a": {"$any_of": [{"b": 1}, {"c": 2}]}}, {"a": {"c": 2, "d": 3}}),
    ],
)
def test_matches(expected, actual):
    assert mismatch(expected, actual) is None


@pytest.mark.parametrize(
    ("expected", "actual", "needle"),
    [
        ({"status": "Accepted"}, {"status": "Rejected"}, "status"),
        ({"status": "Accepted"}, {}, "missing"),
        ({"a": {"b": 1}}, {"a": 5}, "a"),
        ({"a": {"b": 1}}, {"a": {"b": 2}}, "a.b"),
        ({"l": [{"k": 1}]}, {"l": [{"k": 0}]}, "l"),
        ({"l": [1]}, {"l": "x"}, "l"),
        ({"b": True}, {"b": 1}, "b"),
        ({"n": 1}, {"n": True}, "n"),
        ({"s": {"$any_of": ["Invalid", "Unknown"]}}, {"s": "Accepted"}, "s"),
        ({"s": {"$any_of": ["Invalid", "Unknown"]}}, {}, "missing"),
    ],
)
def test_mismatches(expected, actual, needle):
    result = mismatch(expected, actual)
    assert result is not None and needle in result
