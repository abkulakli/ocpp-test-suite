"""A stand-in for the tunnel program, so tests need no network and no real tunnel.

``install(mode)`` writes an executable script named ``cloudflared`` into a temporary
directory and puts that directory first on ``PATH``. The script records its process id in
``<dir>/tunnel.pid`` before it does anything else, so a test can ask whether it is still alive.

Modes: ``normal`` prints the address on stderr and then waits; ``late`` prints it on stdout
after one second; ``silent`` prints nothing and waits; ``exits`` prints an error and exits 1;
``api_error`` prints only the line a quick tunnel logs when it cannot be created (it names the
service's own API host); ``api_error_then_address`` prints that line and then the real address.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

ADDRESS = "https://quiet-demo-1234.trycloudflare.com"
API_ERROR_LINE = (
    'ERR failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": '
    "dial tcp: lookup api.trycloudflare.com: no such host"
)

_SCRIPT = """#!{python}
import os, sys, time
with open({pid_file!r}, "w") as handle:
    handle.write(str(os.getpid()))
mode = {mode!r}
if mode == "normal":
    print("INF Requesting new quick Tunnel on trycloudflare.com...", file=sys.stderr, flush=True)
    print("INF |  {address}  |", file=sys.stderr, flush=True)
    time.sleep(300)
elif mode == "late":
    time.sleep(1)
    print("{address}", flush=True)
    time.sleep(300)
elif mode == "silent":
    time.sleep(300)
elif mode == "api_error":
    print({api_error!r}, file=sys.stderr, flush=True)
    time.sleep(300)
elif mode == "api_error_then_address":
    print({api_error!r}, file=sys.stderr, flush=True)
    print("INF |  {address}  |", file=sys.stderr, flush=True)
    time.sleep(300)
elif mode == "exits":
    print("error: bind failed", file=sys.stderr, flush=True)
    sys.exit(1)
"""


def process_alive(pid: int) -> bool:
    """True while a process with this id exists (a reaped process no longer does)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class FakeTunnel:
    def __init__(self, directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.directory = directory
        self._monkeypatch = monkeypatch
        self.pid_file = directory / "tunnel.pid"

    def install(self, mode: str = "normal") -> Path:
        script = self.directory / "cloudflared"
        script.write_text(
            _SCRIPT.format(
                python=sys.executable,
                pid_file=str(self.pid_file),
                mode=mode,
                address=ADDRESS,
                api_error=API_ERROR_LINE,
            )
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        self._monkeypatch.setenv("PATH", f"{self.directory}{os.pathsep}{os.environ['PATH']}")
        return script

    @property
    def started(self) -> bool:
        return self.pid_file.exists()

    @property
    def pid(self) -> int:
        return int(self.pid_file.read_text())


@pytest.fixture
def fake_tunnel(tmp_path, monkeypatch) -> FakeTunnel:
    directory = tmp_path / "tunnel-bin"
    directory.mkdir()
    return FakeTunnel(directory, monkeypatch)
