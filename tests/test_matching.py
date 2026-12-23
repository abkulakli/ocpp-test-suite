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


@pytest.mark.parametrize(
    ("want", "actual", "ok"),
    [
        ({"key": {"$empty": True}}, {}, True),
        ({"key": {"$empty": True}}, {"key": []}, True),
        ({"key": {"$empty": True}}, {"key": ""}, True),
        ({"key": {"$empty": True}}, {"key": {}}, True),
        ({"key": {"$empty": True}}, {"key": None}, True),
        ({"key": {"$empty": True}}, {"key": 0}, False),
        ({"key": {"$empty": True}}, {"key": False}, False),
        ({"key": {"$empty": True}}, {"key": ["A"]}, False),
        ({"key": {"$not_empty": True}}, {}, False),
        ({"key": {"$not_empty": True}}, {"key": []}, False),
        ({"key": {"$not_empty": True}}, {"key": ""}, False),
        ({"key": {"$not_empty": True}}, {"key": 0}, True),
        ({"key": {"$not_empty": True}}, {"key": ["A"]}, True),
        ({"t": {"$future": True}}, {"t": "2999-01-01T00:00:00Z"}, True),
        ({"t": {"$future": True}}, {"t": "2999-01-01T00:00:00"}, True),
        ({"t": {"$future": True}}, {"t": "2000-01-01T00:00:00Z"}, False),
        ({"t": {"$future": True}}, {"t": "2000-01-01T00:00:00"}, False),
        ({"t": {"$future": True}}, {"t": "2999-01-01t00:00:00z"}, True),
        ({"t": {"$future": True}}, {"t": "2000-01-01t00:00:00z"}, False),
        ({"t": {"$future": True}}, {"t": "not a time"}, False),
        ({"t": {"$future": True}}, {"t": 5}, False),
        ({"t": {"$future": True}}, {}, False),
        ({"key": {"$any_of": [{"$empty": True}, ["A"]]}}, {}, True),
        ({"key": {"$any_of": [{"$empty": True}, ["A"]]}}, {"key": ["A"]}, True),
        ({"key": {"$any_of": [{"$empty": True}, ["A"]]}}, {"key": ["B"]}, False),
        ({"key": {"$any_of": [{"$not_empty": True}, 0]}}, {}, False),
        ({"l": [{"$not_empty": True}]}, {"l": ["", "x"]}, True),
    ],
)
def test_presence_and_time_operators(want, actual, ok):
    assert (mismatch(want, actual) is None) is ok


@pytest.mark.parametrize(
    ("want", "actual", "message"),
    [
        ({"k": {"$empty": True}}, {"k": ["A"]}, "k: expected nothing, got ['A']"),
        ({"k": {"$not_empty": True}}, {"k": ""}, "k: expected a value, got ''"),
        ({"k": {"$not_empty": True}}, {}, "k: missing"),
        (
            {"t": {"$future": True}},
            {"t": "2000-01-01T00:00:00"},
            "t: expected a time in the future, got '2000-01-01T00:00:00'",
        ),
    ],
)
def test_operator_mismatches_say_what_was_expected(want, actual, message):
    assert mismatch(want, actual) == message


def test_a_time_that_is_exactly_now_is_not_in_the_future(monkeypatch):
    monkeypatch.setattr("time.time", lambda: 1000.0)
    assert mismatch({"$future": True}, "not a time") is not None
    assert mismatch({"$future": True}, "1970-01-01T00:16:40Z") is not None
    assert mismatch({"$future": True}, "1970-01-01T00:16:41Z") is None
