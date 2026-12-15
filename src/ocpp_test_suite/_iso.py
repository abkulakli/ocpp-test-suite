"""Read the ISO 8601 timestamps simulators put in their logs as Unix seconds."""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone

_ISO_MOMENT = re.compile(
    r"(?P<head>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})"
    r"(?:[.,](?P<fraction>\d+))?"
    r"(?P<zone>Z|[+-]\d{2}(?::?\d{2})?)?"
)


def unix_seconds(value: object) -> float:
    """An ISO 8601 timestamp as Unix seconds; the current time when it cannot be read.

    The standard library reads it first, so every form the running Python accepts keeps
    working. Python 3.10's ``datetime.fromisoformat`` rejects a ``Z`` suffix and any fraction
    that is not 3 or 6 digits long, so when it fails the text is put into a form 3.10 reads.
    """
    if not isinstance(value, str):
        return time.time()
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        moment = _read_iso_loosely(value)
    if moment is None:
        return time.time()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _read_iso_loosely(text: str) -> datetime | None:
    match = _ISO_MOMENT.fullmatch(text)
    if match is None:
        return None
    clean = match["head"]
    if match["fraction"]:
        clean += "." + match["fraction"][:6].ljust(6, "0")
    zone = match["zone"]
    if zone == "Z":
        zone = "+00:00"
    elif zone:
        digits = zone[1:].replace(":", "")
        zone = f"{zone[0]}{digits[:2]}:{digits[2:] or '00'}"
    try:
        return datetime.fromisoformat(clean + (zone or ""))
    except ValueError:
        return None
