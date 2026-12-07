"""A temporary public tunnel to a CSMS on this machine.

The SimItNow simulator runs in the cloud, so it cannot reach a CSMS on ``localhost`` or a
private network. ``ocpp-test run --tunnel`` starts a tunnel program the user has installed,
runs the suite against the tunnel's public address and stops the program afterwards.

This module opens no OCPP connection. It starts a program, the way a trigger hook does.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from types import FrameType
from urllib.parse import SplitResult, urlsplit

from ocpp_test_suite._hosts import is_local_host
from ocpp_test_suite.adapters import SetupError

TUNNEL_PROGRAM = "cloudflared"
#: Seconds to wait for the program to print its public address.
START_TIMEOUT = 30.0
#: Extra arguments for the program, after ``tunnel --url <target>``.
EXTRA_ARGS: tuple[str, ...] = ()

# The service's own API host shows up in the error it logs when a tunnel cannot be created,
# so it is never taken for a tunnel address.
_ADDRESS = re.compile(r"https://(?!api\.)[A-Za-z0-9-]+\.trycloudflare\.com")
_OUTPUT_TAIL = 300
_POLL = 0.05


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
    if parts.scheme not in ("ws", "wss"):
        raise SetupError("--tunnel needs a ws:// CSMS URL, for example ws://localhost:9000/ocpp.")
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
    if parts.scheme == "wss":
        raise SetupError(
            "--tunnel supports plain ws:// targets only. Your CSMS URL uses wss://, so open "
            "a tunnel by hand (see docs/tunnel.md)."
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


@dataclass(frozen=True)
class Tunnel:
    """A running tunnel: the URL the simulator should use, and whether the program is gone."""

    url: str
    _process: subprocess.Popen = field(repr=False, compare=False)

    def exited_early(self) -> bool:
        return self._process.poll() is not None


def _tail(handle) -> str:
    """The last of the program's output on one line, for an error message."""
    handle.seek(0)
    text = handle.read().decode("utf-8", errors="replace")
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    return " | ".join(lines)[-_OUTPUT_TAIL:]


def _wait_for_address(process: subprocess.Popen, output, program: str, timeout: float) -> str:
    deadline = time.monotonic() + timeout
    while True:
        output.seek(0)
        found = _ADDRESS.search(output.read().decode("utf-8", errors="replace"))
        if found:
            return found.group(0)
        if process.poll() is not None:
            raise SetupError(
                f"{program} stopped with exit code {process.returncode} before it gave a "
                f"public address: {_tail(output) or '(no output)'}"
            )
        if time.monotonic() >= deadline:
            raise SetupError(
                f"{program} gave no address within {timeout:g} seconds: "
                f"{_tail(output) or '(no output)'}"
            )
        time.sleep(_POLL)


def _kill(process: subprocess.Popen) -> None:
    # The program runs in its own session, so anything it started goes down with it.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


#: Signals that end the process without Python's cleanup unless they are handled. SIGHUP is what
#: a closing terminal sends; the program runs in its own session, so it would not get it.
_END_SIGNALS = (signal.SIGTERM, signal.SIGHUP)


def _raise_exit_on_signal(signum: int, frame: FrameType | None) -> None:
    raise SystemExit(128 + signum)


@contextlib.contextmanager
def open_tunnel(
    csms_url: str, *, program: str = TUNNEL_PROGRAM, timeout: float | None = None
) -> Iterator[Tunnel]:
    """Start the tunnel program for ``csms_url``, yield the public URL, stop the program.

    The program is stopped when the body ends, raises, is interrupted, or the process gets
    SIGTERM or SIGHUP (a closed terminal). Every problem is a :class:`SetupError`.
    ``timeout`` defaults to :data:`START_TIMEOUT`, read when the tunnel opens.
    """
    wait = START_TIMEOUT if timeout is None else timeout
    target = local_target(csms_url)
    if shutil.which(program) is None:
        raise SetupError(
            f"--tunnel needs {program} on your PATH, and it was not found. Install it, or open "
            "a tunnel by hand (see docs/tunnel.md)."
        )
    with tempfile.TemporaryFile() as output:
        try:
            process = subprocess.Popen(
                [program, "tunnel", "--url", target, *EXTRA_ARGS],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=output,
                start_new_session=True,
            )
        except OSError as exc:
            raise SetupError(f"{program} could not be started: {exc}") from exc
        previous: dict[int, object] = {}
        if threading.current_thread() is threading.main_thread():
            for signum in _END_SIGNALS:
                previous[signum] = signal.signal(signum, _raise_exit_on_signal)
        try:
            address = _wait_for_address(process, output, program, wait)
            yield Tunnel(public_url(address, csms_url), process)
        finally:
            for signum, handler in previous.items():
                if handler is not None:
                    signal.signal(signum, handler)
            _kill(process)
