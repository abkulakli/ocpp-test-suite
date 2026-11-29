import json

import pytest

from ocpp_test_suite.frames import (
    Call,
    CallError,
    CallResult,
    FrameError,
    encode_call,
    parse_frame,
)


def test_parse_each_frame_type():
    assert parse_frame('[2, "u1", "Heartbeat", {}]') == Call("u1", "Heartbeat", {})
    assert parse_frame('[3, "u1", {"status": "Accepted"}]') == CallResult(
        "u1", {"status": "Accepted"}
    )
    assert parse_frame('[4, "u1", "NotImplemented", "nope", {"a": 1}]') == CallError(
        "u1", "NotImplemented", "nope", {"a": 1}
    )


def test_call_error_defaults():
    assert parse_frame('[4, "u", "InternalError", "", {}]').details == {}


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "{}",
        "[]",
        '[2, "u", "Heartbeat"]',
        '[2, "u", "Heartbeat", {}, 1]',
        '[2, 1, "Heartbeat", {}]',
        '[2, "u", 5, {}]',
        '[2, "u", "Heartbeat", []]',
        '[3, "u", []]',
        '[3, "u"]',
        '[4, "u", "Code", "desc"]',
        '[4, "u", "Code", "desc", []]',
        '[4, "u", 1, "desc", {}]',
        '[4, "u", "Code", 1, {}]',
        '[5, "u", "Action", {}]',
        '["2", "u", "Heartbeat", {}]',
        '[true, "u", "Heartbeat", {}]',
    ],
)
def test_parse_rejects_bad_frames(text):
    with pytest.raises(FrameError) as exc:
        parse_frame(text)
    assert str(exc.value)
    assert exc.value.reason == str(exc.value)


def test_encode_call_roundtrip():
    text = encode_call("u9", "Authorize", {"idTag": "X"})
    assert json.loads(text) == [2, "u9", "Authorize", {"idTag": "X"}]
    assert parse_frame(text) == Call("u9", "Authorize", {"idTag": "X"})
