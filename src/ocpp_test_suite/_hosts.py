"""One rule for "this URL points at this machine or a private network".

The cloud simulator cannot reach such a URL, and the tunnel option exists for exactly those
URLs, so both use the same answer.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan")


def is_local_host(host: str) -> bool:
    """True for loopback and private addresses, ``.local`` style names and dotless names."""
    host = host.rstrip(".")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith(_LOCAL_SUFFIXES)
    return not address.is_global


def is_local_url(url: str) -> bool:
    """True when ``url`` names a local host. A URL that cannot be parsed is not called local."""
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return False
    return host is not None and is_local_host(host)
