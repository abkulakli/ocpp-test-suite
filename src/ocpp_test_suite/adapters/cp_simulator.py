"""Adapter for the open-source ``ocpp-cp-simulator`` daemon (Apache-2.0, run on your own machine).

The daemon keeps each charge point on its side and exposes a control endpoint, ``POST /mcp``,
that speaks JSON-RPC 2.0 (the Model Context Protocol). This adapter creates a station with a
tool call, drives it with further tool calls and reads the station's log back as the suite's
:class:`~ocpp_test_suite.adapters.Frame` list. It never opens an OCPP connection itself.

Nothing leaves your machine: the daemon runs next to your central system, so the CSMS can be
on ``localhost`` or a private network and no account, key or tunnel is needed.

Configuration, all from the environment (or constructor arguments):

* ``OCPP_CP_SIMULATOR_URL``: the daemon, default ``http://127.0.0.1:9700``.
* ``OCPP_CP_SIMULATOR_USER`` and ``OCPP_CP_SIMULATOR_PASSWORD``: HTTP Basic credentials, only
  when the daemon was started with them. They are sent in a request header and never put into
  an error message.

The control endpoint can create stations and send traffic, so keep it on a loopback or private
interface and never expose it to the internet.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from ocpp_test_suite._iso import unix_seconds
from ocpp_test_suite.adapters import (
    ALL_CAPABILITIES,
    AdapterSetupError,
    Frame,
    StationSpec,
    _forget_refused_attempts,
)

DEFAULT_BASE_URL = "http://127.0.0.1:9700"
URL_ENV = "OCPP_CP_SIMULATOR_URL"
USER_ENV = "OCPP_CP_SIMULATOR_USER"
PASSWORD_ENV = "OCPP_CP_SIMULATOR_PASSWORD"

#: Seconds a request may take. A call waits for the CSMS's answer, which the daemon bounds itself.
HTTP_TIMEOUT = 40.0
#: Most recent log entries read per poll; the daemon returns the newest ones.
LOG_WINDOW = 1000
#: Seconds between repeats of a request the daemon's limit refused, without a Retry-After.
RATE_LIMIT_WAIT = 1.0
#: Most seconds one request may spend waiting for that limit.
RATE_LIMIT_TIMEOUT = 10.0
#: Entries compared to find where the previous poll ended inside the new one.
_ANCHOR = 5

_VERSIONS = {"1.6": "OCPP-1.6J", "2.0.1": "OCPP-2.0.1", "2.1": "OCPP-2.1"}
_FRAME_LINE = re.compile(r"^(Sent|Received):\s*(?P<text>.*)$", re.DOTALL)
_OPENED = re.compile(r"\b(connected|opened)\b", re.IGNORECASE)
_CLOSED = re.compile(r"\bclosed?\b", re.IGNORECASE)
_CODE = re.compile(r"\bcode[:= ]+(\d+)", re.IGNORECASE)
_ALREADY_THERE = re.compile(r"already exist|duplicate|conflict", re.IGNORECASE)
_REASON = re.compile(r"\breason[:= ]+([^,]*)", re.IGNORECASE)
#: A handshake the CSMS answered with something other than an upgrade. Right after a station
#: with the same id was closed, the CSMS may still count that id as connected and refuse.
_TEMPORARY_REFUSAL = re.compile(r"Expected 101 status code|HTTP (401|403|429|503)\b")


class _Unreachable(AdapterSetupError):
    """No HTTP answer at all, so a request may have reached the daemon anyway."""


class _HandshakeRefused(AdapterSetupError):
    """The CSMS refused the WebSocket upgrade, which may be temporary for a just-closed id."""


class _ToolError(AdapterSetupError):
    """The daemon answered a tool call with an error result."""


def _check_url(url: str) -> None:
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
        has_credentials = bool(parts.username or parts.password)
    except ValueError:
        valid, has_credentials = False, False
    if has_credentials:
        raise AdapterSetupError(
            f"The ocpp-cp-simulator URL in {URL_ENV} must not carry a user name or password. "
            f"Set {USER_ENV} and {PASSWORD_ENV} instead."
        )
    if not valid:
        raise AdapterSetupError(
            f"The ocpp-cp-simulator URL {url!r} is not valid. Check {URL_ENV}: it must start "
            "with http:// (or https://) and name a host."
        )


@dataclass
class _Station:
    cp_id: str
    csms_url: str = ""
    #: Every log entry seen so far, as a comparable key, so the next poll can find its start.
    seen: list[str] = field(default_factory=list)
    frames: list[Frame] = field(default_factory=list)
    last_seq: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def _entry_key(entry: object) -> str:
    try:
        return json.dumps(entry, sort_keys=True)
    except (TypeError, ValueError):
        return repr(entry)


def _convert(entry: object) -> tuple[str, str, str | None, dict | None] | None:
    """One log entry as ``(direction, text, event, detail)``, or ``None`` to skip it."""
    if not isinstance(entry, dict):
        return None
    message, kind = entry.get("message"), entry.get("type")
    if not isinstance(message, str):
        return None
    if kind in ("OCPP", "WebSocket"):
        match = _FRAME_LINE.match(message)
        if match is not None:
            direction = "to_csms" if match.group(1) == "Sent" else "from_csms"
            return direction, match["text"], None, None
    if kind == "WebSocket":
        if _CLOSED.search(message):
            code, reason = _CODE.search(message), _REASON.search(message)
            detail = {
                "code": int(code.group(1)) if code else None,
                "reason": reason.group(1).strip() if reason else None,
            }
            return "event", "", "closed", detail
        if _OPENED.search(message):
            return "event", "", "connected", {"url": None, "subprotocol": None}
    return None


class CpSimulatorAdapter:
    """Adapter for the ocpp-cp-simulator daemon. Every capability is supported."""

    name = "ocpp-cp-simulator"

    def __init__(
        self,
        base_url: str | None = None,
        http: httpx.AsyncClient | None = None,
        *,
        poll_interval: float = 0.25,
        connect_timeout: float = 20.0,
        settle_timeout: float = 15.0,
        rate_limit_wait: float = RATE_LIMIT_WAIT,
        rate_limit_timeout: float = RATE_LIMIT_TIMEOUT,
    ) -> None:
        """Build the adapter.

        ``base_url`` defaults to ``OCPP_CP_SIMULATOR_URL`` and then to the local daemon.
        ``http`` is an optional client to use instead of a private one. ``poll_interval`` and
        ``connect_timeout`` (seconds) control how a connection is awaited. ``settle_timeout``
        is how long a refused connect is retried when the CSMS may not yet have noticed that
        this adapter closed the same station id a moment ago (CitrineOS takes about five
        seconds to drop a connection it did not see close cleanly). It bounds the retry of a
        refused reconnect too.

        A request the daemon refuses with HTTP 429 is repeated after its Retry-After header,
        or after ``rate_limit_wait`` seconds, for at most ``rate_limit_timeout`` seconds of
        waiting per request.
        """
        chosen = base_url or os.environ.get(URL_ENV) or DEFAULT_BASE_URL
        _check_url(chosen)
        self._base_url = chosen.rstrip("/")
        user, password = os.environ.get(USER_ENV), os.environ.get(PASSWORD_ENV)
        self._secrets: set[str] = {password} if password else set()
        self._auth: str | None = None
        if user and password:
            token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
            self._auth = f"Basic {token}"
        self._http = http
        self._owned: httpx.AsyncClient | None = None
        self._poll_interval = poll_interval
        self._connect_timeout = connect_timeout
        self._settle_timeout = settle_timeout
        self._rate_limit_wait = rate_limit_wait
        self._rate_limit_timeout = rate_limit_timeout
        #: Ids this adapter closed itself: only for these is a refused connect retried.
        self._released: set[str] = set()
        self._stations: dict[str, _Station] = {}
        self._initialized = False
        self._session: str | None = None
        self._next_id = 0

    def capabilities(self) -> frozenset[str]:
        return ALL_CAPABILITIES

    # --- plumbing ---------------------------------------------------------------------

    def _scrub(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text

    def _client(self) -> httpx.AsyncClient:
        if self._http is not None:
            return self._http
        if self._owned is None:
            self._owned = httpx.AsyncClient(timeout=HTTP_TIMEOUT)
        return self._owned

    async def _release_client(self) -> None:
        if not self._stations and self._owned is not None:
            client, self._owned = self._owned, None
            await client.aclose()

    def _station(self, handle: str) -> _Station:
        station = self._stations.get(handle)
        if station is None:
            raise AdapterSetupError(f"No open station {handle!r} on the ocpp-cp-simulator adapter.")
        return station

    def _retry_delay(self, response: httpx.Response) -> float:
        try:
            seconds = float(response.headers.get("retry-after", ""))
        except ValueError:
            seconds = 0.0
        return seconds if seconds > 0 else self._rate_limit_wait

    async def _post(self, body: dict) -> httpx.Response:
        """Send one request, waiting out the daemon's request limit.

        The daemon refuses with HTTP 429 before it handles a request, so repeating it is safe.
        A caller with a deadline of its own can therefore return up to ``rate_limit_timeout``
        seconds late per request; it still reads the answer before it looks at the clock.
        """
        give_up = time.monotonic() + self._rate_limit_timeout
        while True:
            response = await self._post_once(body)
            if response.status_code != 429:
                return response
            delay = self._retry_delay(response)
            if time.monotonic() + delay > give_up:
                raise AdapterSetupError(
                    f"The ocpp-cp-simulator at {self._base_url} kept refusing a request because "
                    "of its request limit (HTTP 429), and waiting would take more than "
                    f"{self._rate_limit_timeout:g} seconds. Check that nothing else is sending "
                    "requests to the daemon, then run again."
                )
            await asyncio.sleep(delay)

    async def _post_once(self, body: dict) -> httpx.Response:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._auth:
            headers["Authorization"] = self._auth
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        problem = ""
        name = ""
        try:
            response = await self._client().post(
                self._base_url + "/mcp", content=json.dumps(body), headers=headers
            )
        except httpx.TimeoutException as exc:
            problem, name = "timeout", type(exc).__name__
        except httpx.HTTPError as exc:
            problem, name = "network", type(exc).__name__
        if problem == "timeout":
            raise _Unreachable(
                f"The ocpp-cp-simulator at {self._base_url} timed out ({name}). Try again."
            )
        if problem == "network":
            raise _Unreachable(
                f"Cannot reach the ocpp-cp-simulator at {self._base_url} ({name}). Start the "
                f"daemon, and check {URL_ENV} if you set it."
            )
        if response.status_code in (401, 403):
            raise AdapterSetupError(
                f"The ocpp-cp-simulator at {self._base_url} rejected the credentials. Check "
                f"{USER_ENV} and {PASSWORD_ENV}."
            )
        if response.status_code == 404:
            raise AdapterSetupError(
                f"The ocpp-cp-simulator at {self._base_url} has no MCP endpoint (HTTP 404). "
                "Start a daemon version that serves POST /mcp."
            )
        if response.status_code >= 400 and response.status_code != 429:
            raise AdapterSetupError(
                f"The ocpp-cp-simulator at {self._base_url} answered HTTP {response.status_code}."
            )
        return response

    @staticmethod
    def _read(response: httpx.Response) -> dict:
        """The JSON-RPC message in a plain JSON or a server-sent-event body."""
        text = response.text
        message: object = None
        if "text/event-stream" in response.headers.get("content-type", ""):
            for line in text.splitlines():
                if line.startswith("data:"):
                    with contextlib.suppress(ValueError):
                        message = json.loads(line[5:].strip())
        else:
            with contextlib.suppress(ValueError):
                message = json.loads(text)
        if not isinstance(message, dict):
            raise AdapterSetupError(
                "The ocpp-cp-simulator answered in a form this adapter does not understand."
            )
        return message

    async def _rpc(self, method: str, params: dict | None = None) -> dict:
        self._next_id += 1
        body: dict = {"jsonrpc": "2.0", "id": self._next_id, "method": method}
        if params is not None:
            body["params"] = params
        response = await self._post(body)
        if response.status_code == 202:
            return {}
        session = response.headers.get("mcp-session-id")
        if session:
            self._session = session
        message = self._read(response)
        error = message.get("error")
        if isinstance(error, dict):
            raise AdapterSetupError(
                f"The ocpp-cp-simulator refused {method}: {self._scrub(str(error.get('message')))}"
            )
        result = message.get("result")
        return result if isinstance(result, dict) else {}

    async def _initialize(self) -> None:
        if self._initialized:
            return
        await self._rpc(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "ocpp-test-suite", "version": "1"},
            },
        )
        self._initialized = True
        # A notification has no answer; a daemon that does not know it is not a problem.
        with contextlib.suppress(AdapterSetupError):
            await self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def _tool(self, name: str, *, strict: bool = False, **arguments: Any) -> Any:
        """Call one tool and return its decoded JSON result."""
        await self._initialize()
        result = await self._rpc("tools/call", {"name": name, "arguments": arguments})
        texts = [
            item.get("text")
            for item in result.get("content") or []
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        ]
        text = texts[0] if texts else ""
        if result.get("isError"):
            raise _ToolError(f"The ocpp-cp-simulator could not run {name}: {self._scrub(text)}")
        try:
            return json.loads(text) if text else {}
        except ValueError:
            if strict:
                raise AdapterSetupError(
                    f"The ocpp-cp-simulator answered {name} in a form this adapter does not "
                    "understand."
                ) from None
            return {}

    # --- open and close ---------------------------------------------------------------

    def check_ready(self) -> None:
        """Nothing to check up front: the daemon is reached when the first station opens."""

    async def open_station(self, spec: StationSpec) -> str:
        try:
            return await self._open(spec)
        except BaseException:
            await asyncio.shield(self._release_client())
            raise

    async def _open(self, spec: StationSpec) -> str:
        if spec.security_profile == 3:
            raise AdapterSetupError(
                "Security profile 3 needs a client certificate, which this adapter cannot "
                "send. Use security profile 0, 1 or 2."
            )
        # A refused upgrade is retried only for an id this adapter closed itself a moment ago:
        # the CSMS may still hold the old connection. A first refusal is a real answer (wrong
        # password, unknown id) and stops the run at once.
        retry_until = time.monotonic() + self._settle_timeout
        retry = spec.cp_id in self._released
        while True:
            try:
                return await self._create_and_connect(spec)
            except _HandshakeRefused:
                if not retry or time.monotonic() >= retry_until:
                    raise
                await asyncio.sleep(max(self._poll_interval, 0.2))

    async def _create_and_connect(self, spec: StationSpec) -> str:
        body: dict = {
            "cpId": spec.cp_id,
            "wsUrl": spec.csms_url,
            "ocppVersion": _VERSIONS.get(spec.ocpp, f"OCPP-{spec.ocpp}"),
            "connectors": 1,
        }
        if spec.station.get("vendor"):
            body["vendor"] = spec.station["vendor"]
        if spec.station.get("model"):
            body["model"] = spec.station["model"]
        if spec.password:
            body["basicAuth"] = {"username": spec.cp_id, "password": spec.password}
            self._secrets.add(spec.password)
        try:
            await self._tool("cp_create", **body)
        except _Unreachable:
            # The create may have gone through before the answer was lost: take it back.
            await asyncio.shield(self._delete_quietly(spec.cp_id))
            raise
        except _ToolError as exc:
            if _ALREADY_THERE.search(exc.message):
                raise AdapterSetupError(
                    f"{exc.message} A station named {spec.cp_id} may be left over from an "
                    "earlier interrupted run: delete it on the daemon or use another --cp-id."
                ) from None
            raise
        station = self._stations[spec.cp_id] = _Station(spec.cp_id, spec.csms_url)
        try:
            await self._clear_default_scenarios(spec.cp_id)
            await self._connect(spec.cp_id)
            await self._await_connection(station, 0, "connect")
        except BaseException:
            await asyncio.shield(self._delete_quietly(spec.cp_id))
            raise
        self._released.discard(spec.cp_id)
        return spec.cp_id

    async def _connect(self, cp_id: str) -> None:
        try:
            await self._tool("cp_connect", cpId=cp_id)
        except _ToolError as exc:
            if _TEMPORARY_REFUSAL.search(exc.message):
                raise _HandshakeRefused(exc.message) from None
            raise

    async def _clear_default_scenarios(self, cp_id: str) -> None:
        """Remove the scenario the daemon seeds on every new station.

        Left in place it starts when the boot is accepted and plugs a car in, starts and stops
        transactions on its own, so its traffic would mix into every scenario's frame log.
        """
        try:
            listed = await self._tool(
                "call_method", cpId=cp_id, method="list_scenarios", params={"connector": 1}
            )
        except _ToolError:
            return  # a daemon without the method has no seeded scenario to remove
        for item in listed if isinstance(listed, list) else []:
            scenario_id = item.get("scenarioId") if isinstance(item, dict) else None
            if isinstance(scenario_id, str):
                with contextlib.suppress(_ToolError):
                    await self._tool(
                        "call_method",
                        cpId=cp_id,
                        method="remove_scenario",
                        params={"connector": 1, "scenarioId": scenario_id},
                    )

    async def _await_connection(self, station: _Station, scanned: int, verb: str) -> None:
        """Poll the log until a ``connected`` event follows position ``scanned``.

        Opening fails on any ``closed`` event. After a reconnect, a ``closed`` event that carries
        a code belongs to the connection that was dropped on purpose and is skipped, unless its
        reason is a refused handshake.
        """
        deadline = time.monotonic() + self._connect_timeout
        while True:
            await self._refresh(station)
            for frame in station.frames[scanned:]:
                if frame.event == "connected":
                    return
                if frame.event != "closed":
                    continue
                detail = frame.detail or {}
                reason = detail.get("reason") or "no reason given"
                refusal = _TEMPORARY_REFUSAL.search(str(reason))
                if verb == "connect" or refusal or not detail.get("code"):
                    raise (_HandshakeRefused if refusal else AdapterSetupError)(
                        f"The CSMS at {station.csms_url} closed the connection of station "
                        f"{station.cp_id} ({self._scrub(str(reason))}). Check the URL, the station "
                        "id and the password."
                    )
            if time.monotonic() >= deadline:
                what = "connect" if verb == "connect" else "reconnect"
                raise AdapterSetupError(
                    f"Station {station.cp_id} did not {what} to {station.csms_url} within "
                    f"{self._connect_timeout:g} seconds."
                )
            await asyncio.sleep(self._poll_interval)

    async def _delete_quietly(self, cp_id: str) -> None:
        self._released.add(cp_id)
        with contextlib.suppress(Exception):
            await self._tool("cp_delete", cpId=cp_id, stopTransactions=False)
        self._stations.pop(cp_id, None)

    async def close_station(self, handle: str) -> None:
        self._station(handle)
        self._released.add(handle)
        try:
            # A station that is already gone is not a problem when closing.
            with contextlib.suppress(_ToolError):
                await self._tool("cp_delete", cpId=handle, stopTransactions=False)
        finally:
            self._stations.pop(handle, None)
            await self._release_client()

    # --- sending ----------------------------------------------------------------------

    async def send(self, handle: str, action: str, payload: dict) -> str:
        self._station(handle)
        outcome = await self._tool(
            "send_ocpp_call",
            cpId=handle,
            action=action,
            payload=payload,
            skipValidation=True,
            applyResponse=False,
        )
        message_id = outcome.get("messageId") if isinstance(outcome, dict) else None
        if not isinstance(message_id, str):
            raise AdapterSetupError(
                "The ocpp-cp-simulator did not return a message id for the call."
            )
        return message_id

    async def send_raw(self, handle: str, text: str) -> None:
        self._station(handle)
        # The reply is read from the log like every other frame, so nothing is awaited here.
        await self._tool("send_raw_frame", cpId=handle, frame=text, waitMs=0, collectMs=0)

    async def set_reply(
        self, handle: str, action: str, reply: dict | None, call_error: str | None = None
    ) -> None:
        self._station(handle)
        if reply is not None:
            await self._tool(
                "set_response_override",
                cpId=handle,
                action=action,
                mode="callResult",
                payload=reply,
                persistent=True,
            )
        elif call_error is not None:
            await self._tool(
                "set_response_override",
                cpId=handle,
                action=action,
                mode="callError",
                errorCode=call_error,
                errorDescription="",
                errorDetails={},
                persistent=True,
            )
        else:
            await self._tool("clear_response_overrides", cpId=handle, action=action)

    # --- network control --------------------------------------------------------------

    async def disconnect(self, handle: str) -> None:
        self._station(handle)
        await self._tool("cp_disconnect", cpId=handle, stopTransactions=False)

    async def reconnect(self, handle: str) -> None:
        """Connect again and return once the CSMS connection is up.

        The CSMS had accepted this station, so a temporary refusal means it has not yet
        noticed the disconnect. It is retried for ``settle_timeout`` seconds, and the closes of
        the refused attempts are left out of the frame log.
        """
        station = self._station(handle)
        await self._refresh(station)
        first = mark = len(station.frames)
        retry_until = time.monotonic() + self._settle_timeout
        refused = False
        while True:
            try:
                await self._connect(handle)
                await self._await_connection(station, mark, "reconnect")
                break
            except _HandshakeRefused:
                if time.monotonic() >= retry_until:
                    raise
            refused = True
            await asyncio.sleep(max(self._poll_interval, 0.2))
            # Read what the refused attempt logged, so it cannot answer for the next one.
            await self._refresh(station)
            mark = len(station.frames)
        if refused:
            _forget_refused_attempts(station.frames, first, _TEMPORARY_REFUSAL)

    # --- the log ----------------------------------------------------------------------

    async def frames(self, handle: str, after_seq: int) -> list[Frame]:
        station = self._station(handle)
        await self._refresh(station)
        return [f for f in station.frames if f.seq > after_seq]

    async def _refresh(self, station: _Station) -> None:
        """Read the newest log entries and cache the ones not seen before."""
        async with station.lock:
            result = await self._tool(
                "get_logs", strict=True, cpId=station.cp_id, limit=LOG_WINDOW, order="asc"
            )
            if isinstance(result, dict):
                result = result.get("logs") or result.get("entries") or []
            entries = result if isinstance(result, list) else []
            keys = [_entry_key(e) for e in entries]
            start, gap = self._first_new(station.seen, keys)
            if gap:
                self._append(station, time.time(), "event", "", "gap",
                             {"reason": "log_window", "skipped": None})  # fmt: skip
            for entry in entries[start:]:
                converted = _convert(entry)
                if converted is not None:
                    at = unix_seconds(entry.get("timestamp"))  # type: ignore[union-attr]
                    self._append(station, at, *converted)
            station.seen.extend(keys[start:])
            del station.seen[: -_ANCHOR * 4]

    @staticmethod
    def _first_new(seen: list[str], keys: list[str]) -> tuple[int, bool]:
        """Index in ``keys`` where unseen entries start, and whether entries were missed."""
        if not seen or not keys:
            return 0, False
        size = min(_ANCHOR, len(seen))
        anchor = seen[-size:]
        for end in range(len(keys), size - 1, -1):
            if keys[end - size : end] == anchor:
                return end, False
        return 0, True

    @staticmethod
    def _append(
        station: _Station,
        at: float,
        direction: str,
        text: str,
        event: str | None,
        detail: dict | None,
    ) -> None:
        station.last_seq += 1
        station.frames.append(
            Frame(station.last_seq, at, direction, text, event, detail)  # type: ignore[arg-type]
        )
