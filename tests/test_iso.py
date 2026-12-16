"""The loose ISO 8601 reader that Python 3.10 needs (3.11 and later read these forms natively)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from ocpp_test_suite._iso import _read_iso_loosely, unix_seconds

UTC = timezone.utc


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-15T10:00:00Z", datetime(2026, 12, 15, 10, 0, 0, tzinfo=UTC)),
        (
            "2026-12-15T10:00:00+03:00",
            datetime(2026, 12, 15, 10, 0, tzinfo=timezone(timedelta(hours=3))),
        ),
        (
            "2026-12-15T10:00:00+0300",
            datetime(2026, 12, 15, 10, 0, tzinfo=timezone(timedelta(hours=3))),
        ),
        (
            "2026-12-15T10:00:00+03",
            datetime(2026, 12, 15, 10, 0, tzinfo=timezone(timedelta(hours=3))),
        ),
        (
            "2026-12-15T10:00:00-0530",
            datetime(2026, 12, 15, 10, 0, tzinfo=timezone(-timedelta(hours=5, minutes=30))),
        ),
        ("2026-12-15 10:00:00.5Z", datetime(2026, 12, 15, 10, 0, 0, 500000, tzinfo=UTC)),
        ("2026-12-15T10:00:00.1234567Z", datetime(2026, 12, 15, 10, 0, 0, 123456, tzinfo=UTC)),
        ("2026-12-15T10:00:00", datetime(2026, 12, 15, 10, 0, 0)),
    ],
)
def test_the_loose_reader_reads_every_form_it_promises(text, expected):
    assert _read_iso_loosely(text) == expected


@pytest.mark.parametrize("text", ["", "yesterday", "2026-12-15", "2026-13-45T10:00:00Z"])
def test_the_loose_reader_gives_up_on_what_is_not_a_moment(text):
    assert _read_iso_loosely(text) is None


def test_unix_seconds_falls_back_to_the_clock_for_what_it_cannot_read():
    before = datetime.now(UTC).timestamp()
    assert unix_seconds("garbage") >= before
    assert unix_seconds(None) >= before
    assert unix_seconds("2026-12-15T10:00:00Z") == pytest.approx(1797328800.0)
