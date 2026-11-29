"""Secret redaction, applied to every string a report writer emits."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

MASK = "***"

# scheme://user:password@host -> scheme://***@host (any userinfo, not only a password). The
# userinfo ends at the first / ? or #, so an "@" later in a path or query is left alone.
_URL_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*://)[^/?#\s@\"'<>\\]+@")
# Authorization: Basic <token> / Bearer <token>, also as a JSON key ("authorization": "...")
_AUTH_HEADER = re.compile(r"(authorization\W{0,6})(Basic|Bearer)\s+[^\s\"',;]+", re.IGNORECASE)


def redact(text: str, secrets: Iterable[str | None] = ()) -> str:
    """Replace every secret, URL credential and authorization value in ``text`` with ``***``.

    Empty or ``None`` secrets are ignored. A secret is also matched in its JSON-escaped form,
    because a frame log holds it that way when it contains a quote or a backslash.
    """
    variants: set[str] = set()
    for secret in secrets:
        if not secret:
            continue
        variants.add(secret)
        escaped = json.dumps(secret)[1:-1]
        variants.add(escaped)
    for secret in sorted(variants, key=len, reverse=True):
        text = text.replace(secret, MASK)
    text = _URL_USERINFO.sub(rf"\1{MASK}@", text)
    return _AUTH_HEADER.sub(rf"\1\2 {MASK}", text)
