# Examples: running the suite against your own central system

This folder shows how to run the suite against a central system on your own machine. It uses two open-source ones as examples: SteVe for OCPP 1.6J and CitrineOS for OCPP 2.0.1 and 2.1. They show that the suite works with any central system, so the same steps apply to yours. They are not a conformance gate. SimItNow, the simulator the shipped adapter drives, runs in the cloud, so each run needs a tunnel from a public address to the local central system. The steps below are one run per central system.

Nothing here opens a tunnel or starts a container by itself. A tunnel exposes a local central system to the internet, so you start it only for the run and stop it right after.

The results of the run with these two examples are in [docs/e2e-phase1.md](../docs/e2e-phase1.md). A scenario that fails because of the central system's own behavior can be noted in [known_deviations.yaml](known_deviations.yaml).

## What is here

| Path | What it is |
| --- | --- |
| `steve/docker-compose.yml`, `steve/Dockerfile` | SteVe 3.15.0 (upstream commit `d0c41872bdbbd9d8d6c46f13f5ae66387371996d`) with MariaDB 10.11.16, images pinned by digest. |
| `steve/seed.sh` | Registers the test charge point, the identifier tokens and the charging profiles in SteVe. |
| `citrineos/docker-compose.yml` | CitrineOS 2.1.0 (image `ghcr.io/citrineos/citrineos-server:v2.1.0`), RabbitMQ and PostGIS, pinned by digest. |
| `citrineos/seed.sh` | Adds the identifier tokens (valid, expired, blocked, sibling, master, and the prepaid token without credit of 2.1) and EVSE 1 and 2 to the CitrineOS database. |
| `citrineos/count_messages.sh` | Counts the frames CitrineOS stored for a charge point id. |
| `profiles/steve.yaml`, `profiles/citrineos.yaml`, `profiles/citrineos-21.yaml` | One profile per central system and OCPP version: tokens, station identity and hooks. The 2.1 profile sets `CITRINEOS_OCPP=2.1` on every hook, so the hooks call CitrineOS's 2.1 routes. |
| `hooks/steve.sh`, `hooks/citrineos.sh` | The trigger hooks. Each one calls the central system's own REST API. |
| `check_handshake.sh` | Checks that a WebSocket endpoint completes the OCPP handshake. |
| `known_deviations.yaml` | Scenarios that fail because of the central system, with a reason and, when one exists, an issue link. |

| Central system | OCPP | Host port | What is on it |
| --- | --- | --- | --- |
| SteVe | 1.6J | `127.0.0.1:18180` | Web page, REST API and the WebSocket, all on one port. |
| CitrineOS | 2.0.1 and 2.1 | `127.0.0.1:18081` | The OCPP WebSocket (security profile 0). This is the port to tunnel. |
| CitrineOS | 2.0.1 and 2.1 | `127.0.0.1:18080` | REST API. **Never tunnel this port.** It runs without authentication. |

Both ports are bound to the loopback address, so only the tunnel makes a central system reachable from outside.

## Before you start

- Docker with the `compose` plugin, `curl`, `python3` and `openssl`.
- `ocpp-test` installed (`pip install ocpp-test-suite`, or `pip install -e .` in a checkout).
- `ngrok` with an account token set up, or `cloudflared`. Either one works.
- The simulator API key. The key owner exports it in the shell: `export SIMITNOW_API_KEY=...`. Do not write it into a file, a profile or a shell history you share.
- Run every command from the repository root. The profiles call the hooks by relative path.
- Ports `18080`, `18081` and `18180` free on your machine (`ss -ltn`).

The first start downloads the images. After that, SteVe takes about two minutes to be ready, because it builds itself inside the container, and CitrineOS about one minute.

## Run: SteVe, OCPP 1.6

1. Choose a password for SteVe's web page and REST API. The tunnel will reach both, so make it a long one, and keep it in this shell only:

   ```bash
   export STEVE_PASSWORD="$(openssl rand -hex 16)"
   ```

2. Start SteVe and wait until it reports healthy:

   ```bash
   docker compose -f nightly/steve/docker-compose.yml up -d --build
   until [ "$(docker inspect -f '{{.State.Health.Status}}' ots-steve-steve-1)" = healthy ]; do sleep 5; done
   ```

3. Register the charge point `OTSTEVE01` and the tokens `OTS-VALID-01`, `OTS-EXPIRED-01` and `OTS-BLOCKED-01`:

   ```bash
   nightly/steve/seed.sh
   ```

4. Check the handshake on the local port. It should print `status=101 subprotocol=ocpp1.6` and exit 0:

   ```bash
   nightly/check_handshake.sh ws://127.0.0.1:18180/steve/websocket/CentralSystemService/OTSTEVE01 ocpp1.6
   ```

5. Open the tunnel (next section) and note its public host name. Check the handshake again through it. `PUBLIC_HOST` is the host name only, without a scheme:

   ```bash
   nightly/check_handshake.sh wss://PUBLIC_HOST/steve/websocket/CentralSystemService/OTSTEVE01 ocpp1.6
   ```

6. Run the suite. `STEVE_PASSWORD` must still be exported, because the hooks read it:

   ```bash
   ocpp-test run \
     --csms-url wss://PUBLIC_HOST/steve/websocket/CentralSystemService \
     --cp-id OTSTEVE01 --ocpp 1.6 \
     --profile nightly/profiles/steve.yaml \
     --junit reports/steve.xml --html reports/steve.html
   ```

## Run: CitrineOS, OCPP 2.0.1

The CitrineOS profile turns on every name of `features` (docs/profile.md). CitrineOS passes some certificate messages on to outside test services. The rig has to stay on this machine, so the compose file points those host names at `127.0.0.1` with `extra_hosts`. A container that already runs keeps its old hosts until `docker compose ... up -d` recreates it.

1. Start CitrineOS and wait until it reports healthy:

   ```bash
   docker compose -f nightly/citrineos/docker-compose.yml up -d
   until [ "$(docker inspect -f '{{.State.Health.Status}}' ots-citrineos-citrine-1)" = healthy ]; do sleep 5; done
   ```

2. Add the tokens: `A1B2C3D4` (valid) and `A1B2C3D5` (sibling), which share the group id `C0DE0001`, `A1B2C3D6` (master) in its own group `C0DE0002`, `DEADBEE1` (expired) and `B10CBEEF` (blocked). CitrineOS creates the charge point itself the first time it connects:

   ```bash
   nightly/citrineos/seed.sh
   ```

3. Check the handshake on the local port. Use a throwaway id, not the one the run will use. CitrineOS records the OCPP version of the first connection of an id. The command should print `status=101 subprotocol=ocpp2.0.1` and exit 0:

   ```bash
   nightly/check_handshake.sh ws://127.0.0.1:18081/HANDSHAKE-LOCAL ocpp2.0.1
   ```

4. Open the tunnel on port `18081` (next section) and check through it with another throwaway id:

   ```bash
   nightly/check_handshake.sh wss://PUBLIC_HOST/HANDSHAKE-TUNNEL ocpp2.0.1
   ```

5. Run the suite. `v201.smart_charging.csms_renegotiates_needs` is a known deviation of CitrineOS that leaves its transaction open, and every later scenario with the same token then fails with `ConcurrentTx`, so it runs last. `--select` cannot exclude and matches any part of an id, so both `csms_renegotiates` scenarios are left out of the first command: `--select v201.smart_charging.csms_renegotiates` would also run `csms_renegotiates_needs`.

   ```bash
   selection=()
   for id in $(ocpp-test list --ocpp 2.0.1 | awk '/^v201\./ && $1 !~ /csms_renegotiates/ {print $1}'); do
     selection+=(--select "$id")
   done
   ocpp-test run \
     --csms-url wss://PUBLIC_HOST \
     --cp-id OTSCIT201 --ocpp 2.0.1 \
     --profile nightly/profiles/citrineos.yaml \
     --junit reports/citrineos.xml --html reports/citrineos.html \
     "${selection[@]}"
   ocpp-test run \
     --csms-url wss://PUBLIC_HOST \
     --cp-id OTSCIT201 --ocpp 2.0.1 \
     --profile nightly/profiles/citrineos.yaml \
     --junit reports/citrineos-last.xml --html reports/citrineos-last.html \
     --select v201.smart_charging.csms_renegotiates
   ```

   The second command runs `csms_renegotiates` and then `csms_renegotiates_needs`. The transaction left open blocks its token until you close it in CitrineOS or delete the data with `down -v` ([Stopping everything](#stopping-everything)).

   The station adds its own id to the URL, so CitrineOS sees `/OTSCIT201`. If the simulator does not accept a URL without a path, use `wss://PUBLIC_HOST/` and note the finding.

To shorten a run, split it with `--select` into parts that run at the same time:

- Give each part its own charge point id and its own `valid`, `sibling` and `master` tokens. CitrineOS allows one open transaction per token and answers `ConcurrentTx` to a second one, so parts that share a token fail each other.
- Keep `csms_renegotiates_needs` out of the parts and run it last, as in step 5, or give it a `valid` token of its own.
- Run only one part at a time through one `ocpp-cp-simulator` daemon. Two parts at once stopped with a refused reconnect that the adapter's retry did not outlast.

## Run: CitrineOS, OCPP 2.1

CitrineOS serves OCPP 2.1 on the same two ports, so steps 1 and 2 of the OCPP 2.0.1 run above apply unchanged. CitrineOS records the OCPP version of the first connection of a charge point id, so use another id for 2.1 than for 2.0.1.

The 2.1 run starts 261 scenarios: the 218 of the 2.0.1 run, with the same tokens, EVSEs, features and hooks, and 43 for what is new in 2.1. CitrineOS does not serve all of those: the profile leaves out the hooks `reset_and_resume`, `trigger_custom`, `get_data_collector_log`, `clear_tariffs`, `change_transaction_tariff`, `notify_web_payment`, `use_priority_charging`, `get_periodic_event_streams`, `install_oem_root`, `set_variable_monitoring_target_delta`, `set_priority_profile`, `set_v2x_central_push`, `set_v2x_central_frequency`, `set_v2x_idle`, `set_v2x_frequency`, `update_dynamic_schedule`, `afrr_signal`, `set_der_control`, `get_der_control`, `clear_der_control` and `request_battery_swap` and the features `payment_terminal`, `der_control` and `battery_swap`, so the scenarios that need them are skipped. `tests/test_nightly.py` lists each gap with its reason. `seed.sh` adds the token `no_credit`. What the 2.0.1 run above says about seeding the tokens, about running it in parts and about running `csms_renegotiates_needs` last holds here as well.

1. Check the handshake with a throwaway id. The command should print `status=101 subprotocol=ocpp2.1`:

   ```bash
   nightly/check_handshake.sh ws://127.0.0.1:18081/HANDSHAKE-21-LOCAL ocpp2.1
   ```

2. Run the suite with the 2.1 profile. The example uses the `ocpp-cp-simulator` adapter on the same Docker network as CitrineOS, so no tunnel is needed. Start the daemon on that network, then point the adapter at it:

   ```bash
   docker run -d --name ocpp21-sim --network ots-citrineos_default -p 127.0.0.1:9711:9700 \
     ghcr.io/shiv3/ocpp-cp-simulator:latest
   export OCPP_CP_SIMULATOR_URL=http://127.0.0.1:9711
   ocpp-test run --simulator ocpp-cp-simulator \
     --csms-url ws://citrine:8081 \
     --cp-id OTSCIT21 --ocpp 2.1 \
     --profile nightly/profiles/citrineos-21.yaml \
     --junit reports/citrineos-21.xml --html reports/citrineos-21.html
   docker rm -f ocpp21-sim
   ```

   With the hosted adapter, tunnel port `18081` as in the 2.0.1 run and use `--csms-url wss://PUBLIC_HOST`.

## Opening a tunnel

Start the tunnel only when the central system is up and the handshake works locally, and only for the run. The tunnel is a separate terminal; leave it running until the run ends.

**ngrok** (installed at `/usr/local/bin/ngrok`):

```bash
ngrok http 127.0.0.1:18180      # SteVe
ngrok http 127.0.0.1:18081      # CitrineOS
```

ngrok prints a public address such as `https://abc123.example.ngrok-free.app`. The host name is `PUBLIC_HOST`. If you lose the line, ask the local ngrok interface:

```bash
curl -s http://127.0.0.1:4040/api/tunnels | python3 -c 'import json,sys; print(json.load(sys.stdin)["tunnels"][0]["public_url"])'
```

**cloudflared** quick tunnel, as an alternative that needs no account:

```bash
cloudflared tunnel --url http://127.0.0.1:18180      # SteVe
cloudflared tunnel --url http://127.0.0.1:18081      # CitrineOS
```

It prints an address ending in `.trycloudflare.com`. That host name is `PUBLIC_HOST`.

Both tunnels pass WebSocket upgrades and the `ocpp1.6`, `ocpp2.0.1` and `ocpp2.1` subprotocol headers. A new run usually means a new address, so repeat the handshake check each time. For the general rules (exposure, TLS, subprotocol), see [docs/tunnel.md](../docs/tunnel.md).

What the tunnel exposes:

- SteVe: the whole web server, including the admin page and the REST API. The password from step 1 is the only protection.
- CitrineOS: only the OCPP WebSocket. It accepts any station id on that port, because that is how its test setup works. Anyone who finds the address can connect and create a station row. The database holds nothing but this test data.

## Reading the result

Every scenario ends in `PASS`, `FAIL`, `WARN` or `SKIP`. The exit code is 0 when nothing failed, 1 when a scenario failed and 2 when the run could not complete. The `--junit` file and the `--html` page keep the details.

For each scenario you can note one of three outcomes, as [docs/e2e-phase1.md](../docs/e2e-phase1.md) does:

- `pass`;
- a deviation: the central system behaves differently from what the scenario accepts. Add an entry to [known_deviations.yaml](known_deviations.yaml) with the reason, and an issue link if you open one;
- not drivable on this central system, with the reason.

## Reading the message count of a full run

The suite's reports list frames only for failed scenarios, so a report is not a count. Use these:

1. **The simulator account.** Read the account's message counter before the run and again after it. The difference is the cost of the run. The counter is the figure the simulator's quota error reports as `message_count`. Do this for each OCPP version, with nothing else using the key at the same time.
2. **CitrineOS, as a cross-check.** CitrineOS stores every frame it receives and sends. Start from an empty database (`down -v`, then `up`, then `seed.sh`), run the suite once, then:

   ```bash
   nightly/citrineos/count_messages.sh OTSCIT201
   ```

   The last line, `total|N`, is the number of frames in both directions. It will differ a little from the account counter, for example by connection events and by how each side counts a CallError.
3. **SteVe** keeps no per-frame record at its default log level. Use the account counter alone.

If you keep a results page, put the numbers there.

## Stopping everything

1. Stop the tunnel: press Ctrl-C in its terminal. Check that it is gone with `pgrep -a ngrok` or `pgrep -a cloudflared`; both should print nothing.
2. Stop the central system and delete its data, so the next run starts clean:

   ```bash
   docker compose -f nightly/steve/docker-compose.yml down -v
   docker compose -f nightly/citrineos/docker-compose.yml down -v
   ```

   `down -v` also deletes SteVe's Maven cache volume, which makes the next SteVe start slower. Use `down` instead to keep it.
3. Check that no container of the rig is left: `docker ps --format '{{.Names}}' | grep '^ots-'` prints nothing.
4. Remove `STEVE_PASSWORD` and `SIMITNOW_API_KEY` from your shell (`unset STEVE_PASSWORD SIMITNOW_API_KEY`).

## When something goes wrong

| What you see | What it means |
| --- | --- |
| `check_handshake.sh` prints `status=404` | SteVe does not know the charge point id. Run `nightly/steve/seed.sh`. |
| `check_handshake.sh` prints `status=401` on CitrineOS | CitrineOS still holds an earlier connection of the same id. Wait a few seconds and retry. Both shipped adapters retry a refusal of this kind between two scenarios, within their settle timeout; if a run still stops with it, the central system needs longer: note it with your results. |
| Registration is never answered on a tunnel | Check the tunnel's own log first, then the handshake through it. |
| A SteVe hook exits 1 with `No stations are eligible` | The station is not connected at that moment. |
| A CitrineOS hook exits 1 with `No connection found` | The same. |
| A hook exits 1 with `HTTP 401` | `STEVE_PASSWORD` in this shell is not the one SteVe was started with. Stop SteVe with `down -v` and start it again with the password you want. |
| `remote_stop` or `request_stop` fails in a later run | A transaction from an earlier run is still open. `down -v` clears it. |
