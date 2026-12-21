# Writing an adapter

The suite never opens an OCPP connection. An adapter does that work: it creates a simulated station somewhere (a hosted simulator's API, a local process, a library), tells the station what to send, and reports every frame the station exchanged with your CSMS. The suite reads that frame log and judges it. Because all checks run on the log, a second simulator needs no change to a scenario.

The contract lives in `ocpp_test_suite/adapters/__init__.py`. This page is the short version. Two adapters ship as working examples: `adapters/simitnow.py` drives a hosted REST API, and `adapters/cp_simulator.py` drives a local daemon through JSON-RPC over HTTP and reads its log back as frames.

## The shape of an adapter

An adapter is a class with a `name`, a no-argument constructor and these methods. All of them except `capabilities` are `async`.

```python
from ocpp_test_suite.adapters import (
    Adapter,
    AdapterSetupError,
    Frame,
    QuotaExceeded,
    StationSpec,
)


class MySimulatorAdapter:
    name = "mysim"

    def capabilities(self) -> frozenset[str]:
        return frozenset({"send", "frames"})

    async def open_station(self, spec: StationSpec) -> str: ...
    async def send(self, handle: str, action: str, payload: dict) -> str: ...
    async def send_raw(self, handle: str, text: str) -> None: ...
    async def set_reply(
        self, handle: str, action: str, reply: dict | None, call_error: str | None = None
    ) -> None: ...
    async def disconnect(self, handle: str) -> None: ...
    async def reconnect(self, handle: str) -> None: ...
    async def close_station(self, handle: str) -> None: ...
    async def frames(self, handle: str, after_seq: int) -> list[Frame]: ...
```

`isinstance(MySimulatorAdapter(), Adapter)` is true when the shape is right.

| Method | What it does |
| --- | --- |
| `capabilities()` | Which optional abilities the adapter has. See below. |
| `open_station(spec)` | Creates one station and connects it to the CSMS. Returns an opaque handle (a string) that identifies the station in every later call. The suite calls it once per scenario, so each scenario gets a fresh station. |
| `send(handle, action, payload)` | Makes the station send a request (a CALL) with the given action and payload. Returns the message id the request went out with. The suite matches the CSMS's answer to that id. |
| `send_raw(handle, text)` | Makes the station send the text as it is, on its open connection. Used for negative checks such as a truncated frame. |
| `set_reply(handle, action, reply, call_error)` | Sets what the station answers when the CSMS calls `action`: the `reply` payload, or an error with the code `call_error`. `reply=None, call_error=None` restores the simulator's own default. |
| `disconnect(handle)` | Drops the station's connection. |
| `reconnect(handle)` | Opens the connection again, with the same station. |
| `close_station(handle)` | Ends the station and frees what it holds. The suite calls it after every scenario, also after a failure. |
| `frames(handle, after_seq)` | Returns every frame with `seq` greater than `after_seq`, in order. |

`StationSpec` carries what you need to create the station: `csms_url`, `cp_id`, `ocpp` (`"1.6"`, `"2.0.1"` or `"2.1"`), `password` (Basic auth, or `None`), `security_profile` and `station` (vendor, model and serial). The `csms_url` has no charge point id at the end; the station adds its own.

## The frame log

`frames` is the part that matters most. Every check runs on it, so a missing frame turns into a false failure.

A `Frame` has:

- `seq`: an integer that grows by one for every entry of a station's log. The suite passes the last `seq` it saw back as `after_seq`.
- `at`: a Unix timestamp in seconds, taken when the frame crossed the wire. The suite decides whether an answer was late from this value, not from when it polled, so do not stamp frames when `frames()` runs.
- `direction`: `to_csms` for frames the station sent, `from_csms` for frames the CSMS sent, `event` for connection events.
- `text`: the frame exactly as it went over the wire (`[2,"id","Heartbeat",{}]`), empty for events.
- `event` and `detail`, for events only: `"connected"` with `detail={"url": ..., "subprotocol": ...}`, and `"closed"` with `detail={"code": ..., "reason": ...}`.

The log has to hold both directions, including the CSMS's calls that the station answered by itself, and a connection close nobody asked for. Return it in order and keep it for at least as long as one scenario runs.

## Capabilities

`capabilities()` returns a subset of these names:

| Capability | Needed by scenarios that |
| --- | --- |
| `send` | send any request. Every scenario needs it. |
| `frames` | read the frame log. Every scenario needs it. |
| `send_raw` | send raw text, such as the malformed-frame check. |
| `set_reply` | decide the station's answer to a CSMS call, as the remote start, stop and reset checks do. |
| `disconnect` | drop and restore the connection, as the reconnect check does. |

A scenario that needs a capability the adapter lacks is reported as `skipped` with the reason, never as a failure. You can ship an adapter that does less and grow it later.

If a method finds out at run time that it cannot do something, raise `CapabilityMissing("send_raw")`. The scenario is skipped the same way.

## Checking readiness early (optional)

An adapter may have a synchronous `check_ready()` method that raises `AdapterSetupError` when it already knows the run cannot work, for example when no key is set, without making any request. `ocpp-test run --tunnel` calls it before it opens a tunnel, so a run that is bound to fail does not expose the CSMS first. Adapters without the method are simply not checked.

## Errors

Every error that should stop the run derives from `SetupError`. The CLI prints its message on one line, without a traceback, and exits with code 2.

- `AdapterSetupError(message)`: the adapter cannot continue. A bad or missing key, a simulator that is down, a CSMS the simulator cannot reach. Write the message for a person: say what was tried and what to do next.
- `QuotaExceeded(message, plans_url)`: the simulator's usage quota is used up. The scenario in progress and every later one are reported as skipped, and the report shows `plans_url` once.

Raise them from the constructor, from `open_station` or from any later method. Keep secrets out of messages and frames. The suite removes the SimItNow adapter's API key and the Basic auth password from its output, but it cannot know the credentials of yours.

## Registering the adapter

Ship the adapter as its own package and register it under the `ocpp_test_suite.adapters` entry-point group. The entry-point name is what users pass to `--simulator`; keep it equal to `name`.

```toml
[project.entry-points."ocpp_test_suite.adapters"]
mysim = "my_package.adapter:MySimulatorAdapter"
```

After `pip install my-package`, this works:

```bash
ocpp-test run --simulator mysim --csms-url wss://csms.example.com/ocpp --cp-id TEST01 --ocpp 1.6
```

The suite imports only the adapter you ask for, so a broken adapter never affects another. An unknown name is reported together with the names that are installed.

## Trying it

- `ocpp-test run --simulator mysim --csms-url wss://csms.example.com/ocpp --cp-id TEST01 --ocpp 1.6 --select heartbeat` is the smallest real run: registration plus a heartbeat.
- The suite's own tests use a fake adapter, `tests/fake_adapter.py` in this repository, that replays scripted frame logs, correct and broken. It is a good model for the behaviour a real adapter has to reproduce, and it shows how to unit-test yours without a network.
- Run `ocpp-test list --ocpp 1.6` to see which scenarios need which capabilities (`needs:`). A first adapter with only `send` and `frames` runs the ones that need nothing else.
