"""The default adapter: it drives stations on the SimItNow cloud simulator over its REST API.

A station lives on the simulator's side. This adapter creates it with frame recording
switched on, then reads the recorded frames back and turns them into the suite's
:class:`~ocpp_test_suite.adapters.Frame` list. It never opens an OCPP connection itself.

The API key is read from ``SIMITNOW_API_KEY`` (or passed to the constructor). It is sent
only in a request header and never put into an error message.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

import httpx

from ocpp_test_suite._hosts import is_local_url
from ocpp_test_suite.adapters import (
    ALL_CAPABILITIES,
    AdapterSetupError,
    Frame,
    QuotaExceeded,
    StationSpec,
)

DEFAULT_BASE_URL = "https://api.simitnow.com"
API_KEY_ENV = "SIMITNOW_API_KEY"
BASE_URL_ENV = "SIMITNOW_API_URL"
API_KEY_HEADER = "SIMITNOW-API-KEY"
#: Where a user can see the plans; the anchor is the pricing section of the home page.
PLANS_URL = "https://www.simitnow.com/#pricing"

#: Records asked for per page of the frame log (the API accepts 1 to 1000).
PAGE_LIMIT = 1000
#: Seconds a request may take; the API itself gives a call 30 seconds.
HTTP_TIMEOUT = 30.0

_DIRECTIONS = {"sent": "to_csms", "received": "from_csms"}

#: A refused WebSocket upgrade with one of these statuses can be a moment's refusal: a CSMS that
#: still counts the station id as connected answers 401, a busy one 429 or 503.
_TEMPORARY_REFUSAL = re.compile(r"HTTP (401|403|429|503)\b")


class _Unreachable(AdapterSetupError):
    """The API could not be reached at all (no HTTP answer), so a create may have gone through."""


def check_reachable_url(url: str) -> str | None:
    """Return a message when ``url`` points somewhere the cloud simulator cannot reach.

    That covers ``localhost``, loopback and private or link-local addresses, ``.local`` style
    names and bare host names with no dot. A URL that cannot be parsed is left to the
    simulator, which answers it with a clear error of its own. ``None`` means no problem.
    """
    if not is_local_url(url):
        return None
    return (
        f"The CSMS URL {url} points at this machine or a private network, and the simulator "
        "runs in the cloud, so it cannot reach it. Test a CSMS with a public address, put a "
        "tunnel in front of yours, or run with --tunnel (see docs/tunnel.md in the "
        "ocpp-test-suite repository)."
    )


def _check_api_url(url: str) -> None:
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        valid = False
    if not valid:
        raise AdapterSetupError(
            f"The SimItNow API URL {url!r} is not valid. Check {BASE_URL_ENV}: it must start "
            "with https:// (or http://) and name a host."
        )


@dataclass
class _Station:
    """What the adapter remembers about one station between calls."""

    cp_id: str
    csms_url: str = ""
    cursor: str | None = None
    frames: list[Frame] = field(default_factory=list)
    last_seq: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def _body(response: httpx.Response) -> dict:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


_ISO_MOMENT = re.compile(
    r"(?P<head>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})"
    r"(?:[.,](?P<fraction>\d+))?"
    r"(?P<zone>Z|[+-]\d{2}(?::?\d{2})?)?"
)


def _unix_seconds(value: object) -> float:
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


def _convert(record: object) -> tuple[str, str, str | None, dict | None] | None:
    """One API record as ``(direction, text, event, detail)``, or ``None`` to skip it."""
    if not isinstance(record, dict):
        return None
    kind = record.get("kind")
    if kind == "frame":
        direction = _DIRECTIONS.get(record.get("direction"))
        raw = record.get("raw")
        if direction is None or not isinstance(raw, str):
            return None
        return direction, raw, None, None
    if kind == "gap":
        detail = {"reason": record.get("reason"), "skipped": record.get("skipped")}
        return "event", "", "gap", detail
    if kind == "connection":
        event = record.get("event")
        if event == "opened":
            detail = {"url": record.get("url"), "subprotocol": record.get("subprotocol")}
            return "event", "", "connected", detail
        if event in ("closed", "failed"):
            code = record.get("code") if event == "closed" else None
            return "event", "", "closed", {"code": code, "reason": record.get("reason")}
    return None


class _HandshakeRefused(AdapterSetupError):
    """The CSMS refused the WebSocket upgrade with a status that can be temporary.

    Some central systems still count a station id as connected for a moment after it closed,
    and refuse the next connection with the same id.
    """


class SimItNowAdapter:
    """Adapter for the SimItNow simulator. Every capability is supported."""

    name = "simitnow"

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        http: httpx.AsyncClient | None = None,
        *,
        poll_interval: float = 0.5,
        connect_timeout: float = 20.0,
        settle_timeout: float = 5.0,
    ) -> None:
        """Build the adapter.

        ``base_url`` defaults to ``SIMITNOW_API_URL`` and then to the public API. ``api_key``
        defaults to ``SIMITNOW_API_KEY``; a missing key is reported when the first station is
        opened, before any request. ``http`` is an optional client to use instead of a private
        one. ``poll_interval`` and ``connect_timeout`` (seconds) control how a station is
        awaited. ``settle_timeout`` is how long a create is retried when the simulator still
        holds a station id this adapter has just deleted.
        """
        chosen = base_url or os.environ.get(BASE_URL_ENV) or DEFAULT_BASE_URL
        _check_api_url(chosen)
        self._base_url = chosen.rstrip("/")
        self._api_key = api_key if api_key is not None else os.environ.get(API_KEY_ENV)
        self._http = http
        self._owned: httpx.AsyncClient | None = None
        self._poll_interval = poll_interval
        self._connect_timeout = connect_timeout
        self._settle_timeout = settle_timeout
        self._stations: dict[str, _Station] = {}
        #: Ids this adapter deleted; the simulator may take a moment to free them.
        self._released: set[str] = set()

    def capabilities(self) -> frozenset[str]:
        return ALL_CAPABILITIES

    # --- plumbing ---------------------------------------------------------------------

    def _scrub(self, text: str) -> str:
        if self._api_key:
            return text.replace(self._api_key, "***")
        return text

    def _client(self) -> httpx.AsyncClient:
        if self._http is not None:
            return self._http
        if self._owned is None:
            self._owned = httpx.AsyncClient(timeout=HTTP_TIMEOUT)
        return self._owned

    async def _release_client(self) -> None:
        """Close the private client once no station is open any more."""
        if not self._stations and self._owned is not None:
            client, self._owned = self._owned, None
            await client.aclose()

    def _station(self, handle: str) -> _Station:
        station = self._stations.get(handle)
        if station is None:
            raise AdapterSetupError(f"No open station {handle!r} on the SimItNow adapter.")
        return station

    @staticmethod
    def _path(cp_id: str) -> str:
        return f"/v2/cs/{quote(cp_id, safe='')}"

    async def _call(
        self, method: str, path: str, *, json: dict | None = None, params: dict | None = None
    ) -> httpx.Response:
        """Send one request. Maps the answers every call shares: bad key and 429."""
        # The httpx error is only read inside the except blocks and the AdapterSetupError is
        # raised after them, so the error (whose request holds the key header) is not chained.
        problem = ""
        name = ""
        try:
            response = await self._client().request(
                method,
                self._base_url + path,
                json=json,
                params=params,
                headers={API_KEY_HEADER: self._api_key or ""},
            )
        except httpx.InvalidURL:
            problem = "url"
        except httpx.TimeoutException as exc:
            problem, name = "timeout", type(exc).__name__
        except httpx.HTTPError as exc:
            problem, name = "network", type(exc).__name__
        if problem == "url":
            raise AdapterSetupError(
                f"The SimItNow API URL {self._base_url!r} is not valid. Check {BASE_URL_ENV}."
            )
        if problem == "timeout":
            raise _Unreachable(
                f"SimItNow at {self._base_url} timed out ({name}). Try again in a moment."
            )
        if problem == "network":
            raise _Unreachable(
                f"Cannot reach SimItNow at {self._base_url} ({name}). "
                f"Check your network connection, and {BASE_URL_ENV} if you set it."
            )
        if response.status_code in (401, 403):
            raise AdapterSetupError("SimItNow rejected the API key")
        if response.status_code == 429:
            self._raise_for_limit(response)
        return response

    def _detail(self, response: httpx.Response) -> str:
        data = _body(response)
        text = data.get("message") or data.get("error")
        return self._scrub(text) if isinstance(text, str) else ""

    def _raise_for_limit(self, response: httpx.Response) -> None:
        data = _body(response)
        error = data.get("error")
        if error == "quota_exceeded":
            text = data.get("message")
            message = (
                self._scrub(text)
                if isinstance(text, str)
                else "The SimItNow message allowance for this API key is used up."
            )
            raise QuotaExceeded(message, plans_url=PLANS_URL)
        if error == "frame_log_limit":
            raise AdapterSetupError(
                "Your SimItNow account has reached the maximum number of stations whose frames "
                "can be recorded. Stations left over from an earlier interrupted run count "
                "too: delete them in the portal at https://www.simitnow.com and run again."
            )

    def _expect(self, response: httpx.Response, what: str, *ok: int) -> httpx.Response:
        if response.status_code in ok:
            return response
        detail = self._detail(response)
        suffix = f": {detail}" if detail else ""
        raise AdapterSetupError(f"SimItNow could not {what} (HTTP {response.status_code}{suffix}).")

    # --- open and close ---------------------------------------------------------------

    async def open_station(self, spec: StationSpec) -> str:
        try:
            return await self._open(spec)
        except BaseException:
            await asyncio.shield(self._release_client())
            raise

    async def _create(self, cp_id: str, body: dict) -> httpx.Response:
        """PUT the station. A create that may have arrived anyway is deleted again."""
        try:
            response = await self._call("PUT", self._path(cp_id), json=body)
        except _Unreachable:
            await self._delete_quietly(cp_id)
            raise
        if response.status_code >= 500:
            await self._delete_quietly(cp_id)  # the create may have gone through before it failed
        return response

    def check_ready(self) -> None:
        """Raise ``AdapterSetupError`` when no API key is set. Makes no request."""
        if not self._api_key:
            raise AdapterSetupError(
                f"{API_KEY_ENV} is not set. Sign up at https://www.simitnow.com and export "
                f"your API key as {API_KEY_ENV}."
            )

    async def _open(self, spec: StationSpec) -> str:
        self.check_ready()
        hint = check_reachable_url(spec.csms_url)
        if hint is not None:
            raise AdapterSetupError(hint)
        if spec.security_profile == 3:
            raise AdapterSetupError(
                "Security profile 3 needs a client certificate, which this adapter cannot "
                "send. Use security profile 0, 1 or 2."
            )
        # A refused upgrade is retried only for an id this adapter closed itself a moment ago:
        # the CSMS may not have noticed yet. A first refusal is a real answer (wrong password,
        # unknown id) and stops the run at once.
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
        # The API appends the charge point id to the CSMS URL itself, so the URL goes as given.
        body: dict = {"csmsUrl": spec.csms_url, "protocol": f"ocpp{spec.ocpp}", "frameLog": True}
        if spec.password:
            body["security"] = {"basicAuth": {"password": spec.password}}
        response = await self._create(spec.cp_id, body)
        settle_until = time.monotonic() + self._settle_timeout
        while (
            response.status_code == 409
            and spec.cp_id in self._released
            and time.monotonic() < settle_until
        ):
            # The simulator frees an id a moment after the delete is answered.
            await asyncio.sleep(self._poll_interval)
            response = await self._create(spec.cp_id, body)
        if response.status_code == 409:
            raise AdapterSetupError(
                f"A SimItNow station named {spec.cp_id} already exists, probably left by an "
                "earlier interrupted run. Delete it in the portal at https://www.simitnow.com "
                "or use another --cp-id."
            )
        self._expect(response, "create the station", 200, 201)
        self._released.discard(spec.cp_id)
        station = self._stations[spec.cp_id] = _Station(spec.cp_id, spec.csms_url)
        try:
            await self._await_connection(station, 0, "connect")
        except BaseException:
            await asyncio.shield(self._delete_quietly(spec.cp_id))
            raise
        return spec.cp_id

    async def _await_connection(self, station: _Station, scanned: int, verb: str) -> None:
        """Poll the frame log until a ``connected`` event follows position ``scanned``.

        Opening a station fails on any ``closed`` event. After a reconnect, a ``closed`` event
        that carries a close code belongs to the connection that was dropped on purpose and is
        skipped; one without a code is a failed attempt.
        """
        csms_url = station.csms_url
        hint = "If your CSMS is on a private network, see docs/tunnel.md about tunnels."
        deadline = time.monotonic() + self._connect_timeout
        while True:
            await self._refresh(station)
            for frame in station.frames[scanned:]:
                detail = frame.detail or {}
                if frame.event == "connected":
                    return
                if frame.event == "closed" and (verb == "connect" or detail.get("code") is None):
                    reason = detail.get("reason") or "no reason given"
                    refusal = verb == "connect" and _TEMPORARY_REFUSAL.search(str(reason))
                    raise (_HandshakeRefused if refusal else AdapterSetupError)(
                        f"The simulator could not {verb} to your CSMS at {csms_url}: "
                        f"{self._scrub(str(reason))}. {hint}"
                    )
            scanned = len(station.frames)
            if time.monotonic() >= deadline:
                raise AdapterSetupError(
                    f"The simulator did not {verb} to your CSMS at {csms_url} within "
                    f"{self._connect_timeout:g} seconds. Check the URL and that the charge "
                    f"point id is known to the CSMS. {hint}"
                )
            await asyncio.sleep(self._poll_interval)

    async def _delete_quietly(self, cp_id: str) -> None:
        self._released.add(cp_id)
        with contextlib.suppress(Exception):
            await self._call("DELETE", self._path(cp_id))
        self._stations.pop(cp_id, None)

    async def close_station(self, handle: str) -> None:
        self._released.add(handle)
        try:
            response = await self._call("DELETE", self._path(handle))
            if response.status_code != 404:  # 404: the station is already gone
                self._expect(response, "delete the station", 200)
        finally:
            self._stations.pop(handle, None)
            await self._release_client()

    # --- sending ----------------------------------------------------------------------

    async def _call_while_connecting(
        self, method: str, path: str, body: dict | None = None
    ) -> httpx.Response:
        """Like ``_call``, but a 409 that says the station is still connecting is retried."""
        deadline = time.monotonic() + self._connect_timeout
        while True:
            response = await self._call(method, path, json=body)
            connecting = _body(response).get("connectionStatus") == "connecting"
            if response.status_code == 409 and connecting and time.monotonic() < deadline:
                await asyncio.sleep(self._poll_interval)
                continue
            return response

    async def _post_message(self, handle: str, body: dict) -> dict:
        self._station(handle)
        path = f"{self._path(handle)}/messages"
        response = await self._call_while_connecting("POST", path, body)
        if response.status_code == 409 and _body(response).get("error") == "not_connected":
            raise AdapterSetupError(
                "The station is not connected to the CSMS, so nothing was sent."
            )
        self._expect(response, "send the message", 200, 202)
        return _body(response)

    async def send(self, handle: str, action: str, payload: dict) -> str:
        body = {"action": action, "payload": payload, "timeoutSeconds": 0}
        message_id = (await self._post_message(handle, body)).get("messageId")
        if not isinstance(message_id, str):
            raise AdapterSetupError("SimItNow did not return a message id for the call.")
        return message_id

    async def send_raw(self, handle: str, text: str) -> None:
        await self._post_message(handle, {"raw": text})

    async def set_reply(
        self, handle: str, action: str, reply: dict | None, call_error: str | None = None
    ) -> None:
        self._station(handle)
        path = f"{self._path(handle)}/replies/{quote(action, safe='')}"
        if reply is not None:
            response = await self._call("PUT", path, json={"result": reply})
        elif call_error is not None:
            error = {"code": call_error, "description": "", "details": {}}
            response = await self._call("PUT", path, json={"error": error})
        else:
            response = await self._call("DELETE", path)
        self._expect(response, f"set the reply for {action}", 200)

    # --- network control --------------------------------------------------------------

    async def _network(self, handle: str, step: str) -> bool:
        """Switch the station's network; ``False`` means it already was in that state."""
        self._station(handle)
        response = await self._call_while_connecting("POST", f"{self._path(handle)}/network/{step}")
        if response.status_code == 409 and "already" in self._detail(response):
            return False
        self._expect(response, f"{step} the station", 200)
        return True

    async def disconnect(self, handle: str) -> None:
        await self._network(handle, "disconnect")

    async def reconnect(self, handle: str) -> None:
        """Ask the station to reconnect and return once the CSMS connection is up again.

        The API answers before the WebSocket handshake is done, and a message sent in that
        window gets ``not_connected``. So wait for the next ``connected`` event.
        """
        station = self._station(handle)
        await self._refresh(station)
        mark = len(station.frames)
        if await self._network(handle, "connect"):
            await self._await_connection(station, mark, "reconnect")

    # --- the frame log ----------------------------------------------------------------

    async def frames(self, handle: str, after_seq: int) -> list[Frame]:
        station = self._station(handle)
        await self._refresh(station)
        return [f for f in station.frames if f.seq > after_seq]

    async def _refresh(self, station: _Station) -> None:
        """Page the frame log from the stored cursor and cache every new record."""
        async with station.lock:
            while True:
                params: dict = {"limit": PAGE_LIMIT}
                if station.cursor:
                    params["after"] = station.cursor
                path = f"{self._path(station.cp_id)}/frames"
                response = await self._call("GET", path, params=params)
                self._expect(response, "read the frame log", 200)
                body = _body(response)
                if body.get("gap"):
                    self._append(station, time.time(), "event", "", "gap",
                                 {"reason": "cursor_expired", "skipped": None})  # fmt: skip
                for record in body.get("frames") or []:
                    converted = _convert(record)
                    if converted is not None:
                        at = _unix_seconds(record.get("timestamp"))
                        self._append(station, at, *converted)
                cursor = body.get("nextCursor")
                moved = isinstance(cursor, str) and cursor != station.cursor
                if moved:
                    station.cursor = cursor
                if not (body.get("hasMore") and moved):
                    return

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
