"""A temporary public tunnel to a CSMS on this machine.

The default simulator runs in the cloud, so it cannot reach a CSMS on ``localhost`` or a
private network. ``ocpp-test run --tunnel`` starts a tunnel program the user has installed,
runs the suite against the tunnel's public address and stops the program afterwards.

This module opens no OCPP connection. It starts a program, the way a trigger hook does.
"""

from __future__ import annotations

from urllib.parse import SplitResult, urlsplit

from ocpp_test_suite._hosts import is_local_host
from ocpp_test_suite.adapters import SetupError


def _parse(csms_url: str) -> SplitResult:
    """Split ``csms_url``. The URL is never echoed: it may carry a password."""
    try:
        parts = urlsplit(csms_url)
        parts.port  # noqa: B018 - reading it checks that the port is a number
    except ValueError:
        parts = None
    if parts is None or not parts.hostname:
        raise SetupError(
            "--tunnel needs the CSMS URL in the form ws://host:port/path, for example "
            "ws://localhost:9000/ocpp."
        )
    return parts


def local_target(csms_url: str) -> str:
    """Return the ``http://host:port`` the tunnel program should forward to.

    Only a plain ``ws://`` URL with a loopback or private host is accepted. A missing port
    stays missing, which the tunnel program reads as port 80.
    """
    parts = _parse(csms_url)
    if parts.scheme == "wss":
        raise SetupError(
            "--tunnel supports plain ws:// targets only. Your CSMS URL uses wss://, so open "
            "a tunnel by hand (see docs/tunnel.md)."
        )
    if parts.scheme != "ws":
        raise SetupError(
            "--tunnel needs a ws:// CSMS URL, for example ws://localhost:9000/ocpp."
        )
    if parts.username is not None or parts.password is not None:
        raise SetupError(
            "The CSMS URL has a user name or password in it. Remove it and pass the password "
            "with --password or OCPP_TEST_PASSWORD."
        )
    host = parts.hostname or ""
    if not is_local_host(host):
        raise SetupError(
            f"The CSMS at {host} is not on this machine or a private network, so no tunnel "
            "needed: run without --tunnel."
        )
    shown = f"[{host}]" if ":" in host else host
    return f"http://{shown}" + (f":{parts.port}" if parts.port is not None else "")


def public_url(address: str, csms_url: str) -> str:
    """Return the URL the simulator should use: ``wss://`` on the tunnel's host, same path."""
    host = urlsplit(address).netloc
    if not host:
        raise SetupError(f"The tunnel program printed an address that cannot be used: {address}")
    parts = urlsplit(csms_url)
    query = f"?{parts.query}" if parts.query else ""
    return f"wss://{host}{parts.path}{query}"
