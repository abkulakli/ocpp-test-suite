# Running a simulator on your own machine

The `ocpp-cp-simulator` adapter drives the open-source
[ocpp-cp-simulator](https://github.com/shiv3/ocpp-cp-simulator) daemon (Apache-2.0). The daemon
runs on your machine or network, next to your central system. You need no account, no API key
and no usage quota. You need no tunnel either, because your CSMS can be on `localhost` or a
private address. Nothing leaves your network.

Select it with `--simulator ocpp-cp-simulator`. It drives OCPP 1.6, 2.0.1 and 2.1 stations; the
adapter asks the daemon for `OCPP-1.6J`, `OCPP-2.0.1` or `OCPP-2.1` to match `--ocpp`.

## Start the daemon

Run the published image and publish its control port on the loopback interface only:

```bash
docker run -d --name ocpp-cp-sim -p 127.0.0.1:9700:9700 ghcr.io/shiv3/ocpp-cp-simulator:latest
```

For a reproducible run, pin a release tag (`X.Y.Z`) instead of `latest`. The control endpoint can
create stations and send traffic, so keep it on a loopback or private interface and never
expose it to the internet. If you must reach it over a network, start the daemon with Basic
Auth (see the simulator's own documentation) and set the two variables below.

## Run the suite

```bash
ocpp-test run --simulator ocpp-cp-simulator \
  --csms-url ws://host.docker.internal:8080/ocpp \
  --cp-id TEST-001 --ocpp 1.6
```

The daemon opens the connection, so it reads `--csms-url` from its own point of view. A CSMS on
your laptop is `localhost` for a daemon running directly on the laptop. For a daemon inside a
container it is `host.docker.internal`, the host's address, or a shared Docker network name.

## Settings

| Variable | Meaning | Default |
| --- | --- | --- |
| `OCPP_CP_SIMULATOR_URL` | Where the daemon listens. | `http://127.0.0.1:9700` |
| `OCPP_CP_SIMULATOR_USER` | Basic Auth user, only if the daemon requires one. | unset |
| `OCPP_CP_SIMULATOR_PASSWORD` | Basic Auth password, same condition. | unset |

The adapter reads the password from the environment only, sends it in a request header and never
prints it.

## What has been run

On 2026-12-24 the adapter ran all 92 OCPP 1.6 scenarios against SteVe 3.15.0, and all 92 passed. The
run was split over three charge point ids and took 119 seconds. On 2026-12-27 it ran all 200
OCPP 2.0.1 scenarios against CitrineOS 2.1.0 with the daemon image
`ghcr.io/shiv3/ocpp-cp-simulator:latest` (it reports version `73403a8-dev`): 198 passed. The 18 display and cost scenarios added later ran there too, and all passed. The OCPP 2.1
scenarios ran on 2026-12-21 against the same CitrineOS: 34 of 35 passed. The two failures
with 2.0.1 and the one with 2.1 are deviations of CitrineOS itself. The runs are in
[docs/e2e-phase1.md](e2e-phase1.md).

## How it works

The adapter talks to the daemon's `POST /mcp` endpoint (JSON-RPC 2.0) and uses these tools:

| Suite step | Daemon tool |
| --- | --- |
| open a station | `cp_create`, `cp_connect` |
| `send` | `send_ocpp_call` (payload as given, no schema check, the answer is not applied to the station) |
| `send_raw` | `send_raw_frame` |
| `set_reply` | `set_response_override` (persistent) and `clear_response_overrides` |
| `disconnect`, `reconnect` | `cp_disconnect`, `cp_connect` |
| the frame log | `get_logs`, read for the `Sent:` and `Received:` lines the daemon writes for every frame, and for its connect and close lines |
| close a station | `cp_delete` |

Every check runs on that frame log, so a verdict reads the same as with any other simulator.

## What to expect

- The daemon registers itself when it connects. It sends its own BootNotification and
  StatusNotification before the first step of a scenario, so a scenario's own boot step is a
  second registration. Central systems accept that.
- The daemon seeds every new station with a scenario of its own that plugs a car in and waits
  for a remote start. The adapter removes it before the station connects, so only the
  suite's traffic and the daemon's own registration reach your CSMS. If your daemon does not
  know that scenario, the adapter ignores the refusal.
- The frame log comes from the daemon's in-process log, and its timestamps are the daemon's
  clock, not the wire's. A daemon on another machine needs a clock that agrees with yours, or a
  scenario's time limits will not mean what they say.
- The log window is the newest 1000 entries. When the window has scrolled past frames, the frame
  log carries a `gap` entry. The suite does not act on it, so a scenario that needs a frame the
  window lost fails on that frame.
- Each scenario opens a fresh station with the same id. Some central systems still count the id as
  connected for a few seconds after the last station closed and refuse the new connection
  (CitrineOS answers HTTP 401). For an id it closed itself, the adapter retries that refusal for up
  to 15 seconds before it stops the run; a refusal of an id it has not used before stops the run at
  once, because it is a real answer such as a wrong password. A `reconnect` step gets the same
  15 seconds for that kind of refusal, because the CSMS had accepted the station just before.
  The refused attempts do not appear in the frame log.
- The daemon limits how fast it takes requests and answers HTTP 429 above that. The adapter waits
  and repeats the request (after `Retry-After` when the daemon sends one, otherwise after a
  second), for up to 10 seconds per request, and then stops the run.
- Security profile 3 (a client certificate) is not supported by this adapter. Profiles 0, 1 and
  2 work, with the station id as the Basic Auth user.
