# Running a simulator on your own machine

The `ocpp-cp-simulator` adapter drives the open-source
[ocpp-cp-simulator](https://github.com/shiv3/ocpp-cp-simulator) daemon (Apache-2.0). The daemon
runs on your machine or network, next to your central system, so:

- no account, no API key and no usage quota;
- no tunnel: your CSMS can be on `localhost` or a private address;
- nothing leaves your network.

Select it with `--simulator ocpp-cp-simulator`.

## Start the daemon

Run the published image and publish its control port on the loopback interface only:

```bash
docker run -d --name ocpp-cp-sim -p 127.0.0.1:9700:9700 ghcr.io/shiv3/ocpp-cp-simulator:latest
```

Pin a release tag (`X.Y.Z`) instead of `latest` for a reproducible run. The control endpoint can
create stations and send traffic, so keep it on a loopback or private interface and never
expose it to the internet. If you must reach it over a network, start the daemon with Basic
Auth (see the simulator's own documentation) and set the two variables below.

## Run the suite

```bash
ocpp-test run --simulator ocpp-cp-simulator \
  --csms-url ws://host.docker.internal:8080/ocpp \
  --cp-id TEST-001 --ocpp 1.6
```

The `--csms-url` is read **from the daemon's point of view**. The daemon opens the connection,
so a CSMS on your laptop is `localhost` for a daemon running directly on the laptop, but
`host.docker.internal` (or the host's address, or a shared Docker network name) for a daemon
inside a container.

## Settings

| Variable | Meaning | Default |
| --- | --- | --- |
| `OCPP_CP_SIMULATOR_URL` | Where the daemon listens. | `http://127.0.0.1:9700` |
| `OCPP_CP_SIMULATOR_USER` | Basic Auth user, only if the daemon requires one. | unset |
| `OCPP_CP_SIMULATOR_PASSWORD` | Basic Auth password, same condition. | unset |

The password is read from the environment only, sent in a request header and never printed.

## What has been run

The adapter ran all 35 OCPP 1.6 scenarios against SteVe 3.15.0 with the daemon image
`ghcr.io/shiv3/ocpp-cp-simulator:latest` (it reports version `acbecfa-dev`): 35 passed in 33
seconds, with the daemon and SteVe on one Docker network. The OCPP 2.0.1 scenarios have not been
run through this adapter yet.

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

- The daemon registers itself on its own when it connects: it sends its own BootNotification
  and StatusNotification before the first step of a scenario. A scenario's own boot step is a
  second registration, which central systems accept.
- The daemon seeds every new station with a scenario of its own that plugs a car in and waits
  for a remote start. The adapter removes it before the station connects, so only the
  suite's traffic and the daemon's own registration reach your CSMS. A daemon that does not
  know that scenario is fine; the adapter ignores the refusal.
- The frame log comes from the daemon's in-process log. Its timestamps are the daemon's clock, not
  the wire's, so a daemon on another machine needs a clock that agrees with yours for a scenario's
  time limits to mean what they say, and the log window is the newest 1000 entries. A window that scrolled past is marked
  with a `gap` entry in the frame log. The suite does not act on it, so a scenario that needs a
  frame the window lost fails on that frame.
- Security profile 3 (a client certificate) is not supported by this adapter. Profiles 0, 1 and
  2 work, with the station id as the Basic Auth user.
