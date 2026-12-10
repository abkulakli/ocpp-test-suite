"""Trigger hooks: shell commands the user supplies to start CSMS-initiated flows."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import tempfile
from dataclasses import dataclass

_STDERR_TAIL = 500


@dataclass(frozen=True)
class HookOutcome:
    name: str
    code: int | None
    stderr_tail: str
    timeout: float
    timed_out: bool = False
    #: Set when the hook could not be started at all.
    error: str | None = None

    @property
    def failed(self) -> bool:
        return self.timed_out or self.error is not None or self.code != 0

    @property
    def message(self) -> str:
        if self.error is not None:
            return f'trigger hook "{self.name}" could not run: {self.error}'
        if self.timed_out:
            return f'trigger hook "{self.name}" timed out after {self.timeout:g}s and was killed'
        return f'trigger hook "{self.name}" exited {self.code}: {self.stderr_tail or "(no stderr)"}'


def _kill(proc: asyncio.subprocess.Process) -> None:
    # The hook runs in its own session, so its children go down with it.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)


async def run_hook(name: str, command: str, env: dict[str, str], timeout: float) -> HookOutcome:
    """Run ``command`` with ``sh -c``; kill it when it outlives ``timeout`` seconds.

    Stderr goes to a temporary file, not a pipe, so a background child that inherited it
    cannot keep the hook "running" after the shell itself has exited.
    """
    with tempfile.TemporaryFile() as err:
        try:
            proc = await asyncio.create_subprocess_exec(
                "sh",
                "-c",
                command,
                env={**os.environ, **env},
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=err,
                start_new_session=True,
            )
        except OSError as exc:
            return HookOutcome(name, None, "", timeout, error=str(exc))
        try:
            await asyncio.wait_for(proc.wait(), timeout)
        except asyncio.TimeoutError:  # a different class from TimeoutError before Python 3.11
            _kill(proc)
            await proc.wait()
            return HookOutcome(name, None, "", timeout, timed_out=True)
        except asyncio.CancelledError:
            _kill(proc)
            await proc.wait()
            raise
        err.seek(0, os.SEEK_END)
        err.seek(max(0, err.tell() - _STDERR_TAIL * 4))
        tail = err.read().decode("utf-8", errors="replace").strip()
        return HookOutcome(name, proc.returncode, tail[-_STDERR_TAIL:], timeout)
