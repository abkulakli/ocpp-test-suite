import json

import pytest

from ocpp_test_suite.frames import (
    Call,
    CallError,
    CallResult,
    CallResultError,
    FrameError,
    Send,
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


# --- the two message types OCPP 2.1 adds -------------------------------------------------


def test_2_1_reads_a_call_result_error_and_a_send_frame():
    error = parse_frame('[5, "u1", "FormatViolation", "bad", {"a": 1}]', "2.1")
    assert error == CallResultError("u1", "FormatViolation", "bad", {"a": 1})
    assert isinstance(error, CallError), "a step that waits for an error sees it too"
    assert parse_frame('[6, "u2", "NotifyPeriodicEventStream", {"id": 1}]', "2.1") == Send(
        "u2", "NotifyPeriodicEventStream", {"id": 1}
    )


@pytest.mark.parametrize("version", [None, "1.6", "2.0.1"])
@pytest.mark.parametrize("text", ['[5, "u", "Code", "d", {}]', '[6, "u", "Action", {}]'])
def test_the_older_versions_still_reject_message_types_5_and_6(version, text):
    with pytest.raises(FrameError, match="unsupported message type id"):
        parse_frame(text, version)


@pytest.mark.parametrize(
    "text",
    [
        '[5, "u", "Code", "d"]',
        '[5, "u", 1, "d", {}]',
        '[5, "u", "Code", "d", []]',
        '[6, "u", "Action"]',
        '[6, "u", 3, {}]',
        '[6, "u", "Action", []]',
        '[6, 1, "Action", {}]',
        '[7, "u", "Action", {}]',
    ],
)
def test_2_1_still_rejects_malformed_frames(text):
    with pytest.raises(FrameError):
        parse_frame(text, "2.1")
