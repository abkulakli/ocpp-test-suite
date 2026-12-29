# ocpp-test-suite

Run YAML test scenarios against your OCPP 1.6, 2.0.1 or 2.1 central system (CSMS), from a terminal or from CI.

The suite does not simulate a charge point itself. It tells a simulator what to do (connect, send this message, answer that call) and reads back every frame the simulator saw, in both directions. Every check, schema validation included, runs on that frame log, so a verdict reads the same whichever simulator produced it.

The suite works with any simulator that has an adapter. An adapter is a small Python class, and [the guide](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/writing-an-adapter.md) shows how to write one. Two adapters ship with the suite today: one for ocpp-cp-simulator, which runs on your own machine, and one for SimItNow, which is hosted. The [Quickstart](#quickstart) shows both.

Today there are 92 scenarios for OCPP 1.6, 218 for OCPP 2.0.1 and 261 for OCPP 2.1. All three versions cover registration, heartbeat, status notifications (including every connector state and a fault), authorization, valid and invalid transactions, meter values, remote start and stop, reset, unlock, availability, reservations, configuration (1.6) and variables (2.0.1 and 2.1), data transfer in both directions, diagnostics and firmware status, trigger message, and protocol-level cases: an unknown action, an unknown message type, an unsolicited answer, a malformed frame, and a reconnect. OCPP 1.6 also covers sessions where the cable or the token comes first, a token with no cable after it, a cable pulled on the vehicle side, a StartTransaction for a blocked token with no Authorize before it, expired and blocked tokens, a connector lock failure, a stop after a power loss, and transactions started or completed offline. For 1.6 it also covers remote starts with the cable in, coming later or never coming, an unlock during a transaction, a reservation that its driver uses, a successful and a failed diagnostics upload, a reboot after a reset, and a station that answers a CSMS request with a refusal (remote start and stop, unlock, configuration, local list, reservation). OCPP 1.6 further covers reading all settings or a named one, unlocking a connector the station does not have, full and differential local list updates (a full one also answered with not supported or failed), a firmware update that installs, fails to download or fails to install, and trigger message for five kinds of message, with one refused. For 1.6 reservations it also covers one that expires, one for connector 0, one that is cancelled or whose cancellation the station refuses, and one used by another member of a parent id group. For 1.6 smart charging it covers setting a default profile, a profile for a running transaction and a profile sent with a remote start, and clearing a default profile. From the 1.6 security extension it covers installing a manufacturer root and a central system root (one also refused by the station), deleting a certificate the station reported, uploading the security log, and a signed firmware update that installs or fails on its signature. The simulator does no cryptography, so these scenarios check the messages and no signature. For 2.0.1 it also covers the ways a transaction can start (token with no cable or before it, signed meter data, power path, energy, parking bay) and stop (local stop, unplug at either end, refused token, suspended or departed vehicle, connection timeout), an unplug the transaction survives, and sequence numbers that start over. 2.0.1 further covers expired and blocked tokens, a blocked token that is first seen on the start of a transaction, a second token of the same group stopping a transaction, a master pass stopping one transaction or two, clock-aligned and sampled meter values (also signed ones, whose signature the CSMS is not asked to verify), a connector lock failure and requests that carry unknown customData. For 2.0.1 it further covers remote starts where the station authorizes the token first, where the cable comes later or never comes, a reset that waits for the running transaction, an EVSE taken out of service while it is charging, a status report asked for one connector in use, a log upload that a second request replaces, and a station that refuses ClearCache, GetLog or TriggerMessage. 2.0.1 also covers reading and changing several variables in one request, configuration, full and summary reports sent in parts, a reset of one EVSE (idle, waiting for its transaction, or at once), a network profile the station stores or fails to store, and an upload of the security log. It also covers trigger messages for meter values, transaction events, the log upload state and the firmware state, taking a connector or the whole station out of service and back (also while charging), and asking for the status of one transaction or of all waiting messages, including after an outage. For 2.0.1 it also covers firmware updates. With a signed update: one that installs at once or at a later time, a revoked or invalid signing certificate, a bad signature, a failed verification or installation, a second request that replaces the running update or is rejected, and an update that waits for a transaction. A download put off to a later time and a failed download are checked without asking for a certificate or a signature. For a local controller it covers publishing a firmware file (published, a wrong checksum, a failed publication or download) and unpublishing it (also refused). For 2.0.1 it also covers certificates (installing a CSMS, manufacturer, V2G or mobility operator root, one also failing, listing one type (the V2G chain too), two types or all of them, also when the station has none, and deleting a certificate the station reported, also without success) and customer data (asking for a report, clearing with and without a report, naming the customer by token, by identifier or by certificate, and a station that refuses). The certificate and customer scenarios check the messages; no certificate is verified. A contract certificate that nobody can verify must be refused (for a CSMS with the `contract_tokens` feature). For 2.0.1 it also covers the local list (a full list, an entry added or changed, one removed, the list emptied, a group whose second token stops a transaction, and a blocked token) and reservations (for one EVSE, any EVSE or a connector type, used by its driver or another member of the group, expired, cancelled, removed by a fault, or refused by the station). For 2.0.1 it also covers setting charging profiles (a default limit for one EVSE or for every EVSE, a maximum for the whole station, a repeating limit, a limit for a running transaction that the station may also refuse, a profile sent again under its id, and clearing profiles by id or by purpose and stack level, also when there is none). It also covers reading profiles back (by purpose, stack level, id or limit source), a remote start that carries a profile and asking for the composite schedule of an EVSE or of the whole station. A CSMS with the `external_limits` feature is also checked on a limit that an energy management system sets and lifts, with and without a transaction, and on reading it back. A CSMS with the `ev_schedules` feature is checked on the schedule it sends for a vehicle's charging needs, on a vehicle schedule above that limit and on renegotiation started by the vehicle or by the CSMS. For 2.0.1 it also covers monitoring reports (every monitor, by kind, by variable or both) and a custom report picked by component criteria and variables. It covers setting a monitoring base, one monitor or several (one of which the station rejects) and a monitoring level (also refused), and a removal of a monitor that the station rejects or answers with an error. It covers monitoring events too: periodic reports of a monitor the CSMS set, a change reported without a value and an alert that is cleared after a reboot. For 2.0.1 it also covers display messages: setting one (for a station state, for a running transaction, with a start and an end, again under its id, and refused by the station), listing all of them or picking them by id, priority or state, also when nothing matches, and removing one. It covers the running cost that the CSMS sends during a transaction and, for a CSMS with the `total_cost` feature, the total cost at its end. 218 of the 261 OCPP 2.1 scenarios are the 2.0.1 ones under `v21.` ids, so what is said here for 2.0.1 holds for 2.1 too. They check behavior 2.1 shares with 2.0.1, against the 2.1 message schemas. 210 of them are the same file as in 2.0.1; eight have a file of their own where 2.1 differs (the four monitoring reports, the two network profiles, the list of every certificate type and the refused display message, which has one refusal more). The other 43 check what is new in 2.1: a network profile written as device model variables, a reset after which the transaction goes on, limits on a transaction and a transaction resumed after an interruption, a custom trigger, the data collector log, tariffs (setting, refusing and clearing a default tariff, changing the tariff of a running transaction, also refused, and the cost the station works out), ad hoc payment (VAT number, settlement, cancellation, failed settlement, cost from the CSMS and a web payment), a prepaid token without credit, smart charging (a profile with an offline duration, a limit at a state of charge or a randomized delay, and priority charging), monitoring (a monitor against a target value and periodic event streams), a display message in more than one language, installing an OEM root certificate, bidirectional power transfer (the control modes a CSMS can ask for, updates of a running setpoint and a grid operator signal), DER control (a grid control set, read back and cleared, and the station's reports of one) and battery swapping (a swap the CSMS asks for, refused or completed). On CitrineOS 2.1.0, 16 of the 43 pass, 1 is a deviation and 26 are not drivable ([results and reasons](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/e2e-phase1.md)). `transactions.limits`, `transactions.resumed` and `tariff.cost_details` need nothing from the profile, so they start for every OCPP 2.1 user with the next release. `ocpp-test list --ocpp 1.6` shows the OCPP 1.6 scenarios; use `--ocpp 2.0.1` or `--ocpp 2.1` for the others.

## Quickstart

You need three things:

1. A simulator. Two work out of the box (table below). For any other, see [Using another simulator](#using-another-simulator).
2. A CSMS your simulator can reach (see [below](#reaching-your-csms)).
3. A charge point id the CSMS will accept, for example `TEST01`.

| Simulator | Where it runs | What it needs | Option |
| --- | --- | --- | --- |
| [ocpp-cp-simulator](https://github.com/shiv3/ocpp-cp-simulator) | Your machine or network | Docker, for its daemon. No account. | `--simulator ocpp-cp-simulator` |
| [SimItNow](https://www.simitnow.com) | Hosted | An account and an API key in `SIMITNOW_API_KEY` | `--simulator simitnow` |

Name the simulator in every command, as the examples do. Without the option, `ocpp-test` picks `simitnow`. The API key is read from the environment only, never from a file or a flag.

Then pick one of three routes. Each shows both simulators.

### pip

It needs Python 3.10 or newer (`python3 --version` shows yours). Install it into its own environment so it never touches your system Python:

```bash
pipx install ocpp-test-suite
# or, with uv:
uv tool install ocpp-test-suite
```

Neither tool installed? On Debian and Ubuntu, `sudo apt install pipx` gets you pipx. For uv, follow the [uv install guide](https://docs.astral.sh/uv/).

If your shell cannot find `ocpp-test` afterwards, run `pipx ensurepath` (or `uv tool update-shell` for uv) and open a new terminal.

Then run it. With ocpp-cp-simulator, start its daemon first; this example tests a CSMS on port 8080 of the same machine:

```bash
docker run -d --name ocpp-cp-sim --add-host host.docker.internal:host-gateway \
  -p 127.0.0.1:9700:9700 ghcr.io/shiv3/ocpp-cp-simulator:latest
ocpp-test run --simulator ocpp-cp-simulator --csms-url ws://host.docker.internal:8080/ocpp --cp-id TEST01 --ocpp 1.6
```

With SimItNow:

```bash
export SIMITNOW_API_KEY=...
ocpp-test run --simulator simitnow --csms-url wss://csms.example.com/ocpp --cp-id TEST01 --ocpp 1.6
```

Two install errors have a quick fix:

- `externally-managed-environment`: your distribution reserves its Python for its own tools, as recent Debian and Ubuntu do. Use `pipx` or `uv tool` as above, or install into a virtual environment: `python3 -m venv .venv && .venv/bin/pip install ocpp-test-suite`, then run `.venv/bin/ocpp-test`.
- `No matching distribution found`: your Python is older than 3.10. Let uv download a newer one for the tool: `uv tool install --python 3.12 ocpp-test-suite`.

Use `--ocpp 2.0.1` for OCPP 2.0.1 and `--ocpp 2.1` for OCPP 2.1. Give the URL of your CSMS endpoint without the charge point id; the station adds its own id when it connects.

The command line runs on Linux and macOS. Profile hooks run through `sh -c` and need a POSIX system, so on Windows use the Docker image or the GitHub Action.

### Docker

With ocpp-cp-simulator, put the daemon, the suite and your CSMS on one Docker network. Here the CSMS container is called `my-csms`:

```bash
docker network create ocpp
docker network connect ocpp my-csms
docker run -d --name ocpp-cp-sim --network ocpp ghcr.io/shiv3/ocpp-cp-simulator:latest
docker run --rm --network ocpp --user "$(id -u):$(id -g)" \
  -e OCPP_CP_SIMULATOR_URL=http://ocpp-cp-sim:9700 -v "$PWD:/work" \
  ghcr.io/abkulakli/ocpp-test-suite:1 \
  run --simulator ocpp-cp-simulator --csms-url ws://my-csms:8080/ocpp --cp-id TEST01 --ocpp 1.6 --junit junit.xml
```

With SimItNow:

```bash
docker run --rm --user "$(id -u):$(id -g)" -e SIMITNOW_API_KEY -v "$PWD:/work" \
  ghcr.io/abkulakli/ocpp-test-suite:1 \
  run --simulator simitnow --csms-url wss://csms.example.com/ocpp --cp-id TEST01 --ocpp 1.6 --junit junit.xml
```

The container works in `/work`, so a profile file and the reports live in your current directory. Passing `--user` lets the container write there.

### GitHub Action

With ocpp-cp-simulator, run the daemon as a service container of the job:

```yaml
jobs:
  ocpp:
    runs-on: ubuntu-latest
    services:
      ocpp-cp-sim:
        image: ghcr.io/shiv3/ocpp-cp-simulator:latest
    steps:
      - uses: abkulakli/ocpp-test-suite@v1
        with:
          simulator: ocpp-cp-simulator
          csms-url: wss://csms.example.com/ocpp
          cp-id: TEST01
          ocpp: "1.6"
        env:
          OCPP_CP_SIMULATOR_URL: http://ocpp-cp-sim:9700
```

With SimItNow:

```yaml
jobs:
  ocpp:
    runs-on: ubuntu-latest
    steps:
      - uses: abkulakli/ocpp-test-suite@v1
        with:
          simulator: simitnow
          csms-url: wss://csms.example.com/ocpp
          cp-id: TEST01
          ocpp: "1.6"
        env:
          SIMITNOW_API_KEY: ${{ secrets.SIMITNOW_API_KEY }}
```

To use a `profile:` input, add an `actions/checkout` step first so the file is in the workspace. The action writes `ocpp-test-results/junit.xml` and `ocpp-test-results/report.html`. [examples/github-workflow.yml](https://github.com/abkulakli/ocpp-test-suite/blob/main/examples/github-workflow.yml) is a complete workflow that runs all three OCPP versions and uploads the reports. It is written for SimItNow; for ocpp-cp-simulator, add the service, the `simulator` input and the `env` value shown above. Inputs: `csms-url`, `cp-id`, `ocpp`, `simulator`, `profile`, `select`, `tag`, `lenient`, `security-profile`, `junit` and `html`. Secrets are environment variables, never inputs. The Action runs as root, so the report files it writes belong to root; a later cleanup or cache step may need `sudo` to touch them.

OCPP 1.6, 2.0.1 and 2.1 share the token names, so keep [separate profiles](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/profile.md#identifier-tokens) if any of them answer a token differently. Some hook names are shared as well, and 1.6 sends other requests for them than 2.0.1 and 2.1. If one profile serves several versions, an update of the suite can start 2.0.1 and 2.1 scenarios that were skipped before. They fail, and turn a build red, when a hook sends another version's request. [Hook names](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/profile.md#hook-names) lists the shared names. An upgrade can also turn a build red through changed scenarios: run as 2.1, the smart charging scenarios that expect plain charging now fail when the first period has another `operationMode`. `@v1` and the `:1` image move with every release; pin a version such as `@v0.9.0` if a new scenario must not turn your build red. 0.9.0, the last release, raised OCPP 2.1 from 35 to 218 scenarios; the 43 that check what is new in 2.1 are on `main` and not in a release yet. Coming from an older version, far more of them run with the profile you already have, and a file of your own with the id of a new packaged scenario (`v21.<group>.<name>`) stops the run with a duplicate id error until you rename or delete it.

Without a profile file, scenarios that need an identifier token, a way to start a CSMS action or an optional feature switched on are skipped, and the rest run. Add a [profile](#profile-and-hooks) with the tokens, hooks and features you need to run more of them.

## Reaching your CSMS

The simulator opens the connection to your CSMS, so the CSMS has to be reachable from wherever the simulator runs. ocpp-cp-simulator runs on your own machine or network, so your CSMS can be on `localhost` or a private address; [docs/local-simulator.md](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/local-simulator.md) says which address to give. SimItNow runs in the cloud, so your CSMS has to be reachable from the internet, and a run against a local address stops with a setup error that says so.

To test a local CSMS with a hosted simulator, let the suite open a temporary tunnel. With `cloudflared` installed, add `--tunnel` and give the local address of your CSMS:

```bash
ocpp-test run --simulator simitnow --tunnel --csms-url ws://localhost:9000/ocpp --cp-id TEST01 --ocpp 1.6
```

The tunnel makes your CSMS reachable from the internet until the command ends. [docs/tunnel.md](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/tunnel.md) has the details, and the manual steps for Docker, the GitHub Action and `wss://` addresses.

## Results and exit codes

Every scenario ends in one of four states:

| State | Meaning |
| --- | --- |
| PASS | Every check held. |
| FAIL | A check failed. The report shows the reason, the requirement ids and the last frames. |
| WARN | Something worth a look that does not break the scenario, such as a CSMS that closes the socket on a malformed frame. With `--lenient`, schema violations are warnings too. |
| SKIP | The scenario needs something that is not there: a profile key, a trigger hook, or a capability the simulator lacks. The reason says which. |

| Exit code | Meaning |
| --- | --- |
| 0 | No scenario failed. |
| 1 | At least one scenario failed. |
| 2 | The run could not be completed: no API key, a CSMS the simulator cannot reach, a station the CSMS did not accept, a bad profile or scenario file, no scenarios matched, or the simulator's usage quota ran out. The report keeps the results gathered so far. Only a quota stop also lists the scenarios that did not run, as skipped. |

`--junit FILE` writes a JUnit XML report for CI systems. `--html FILE` writes a single self-contained HTML page. Secrets such as the API key and the Basic auth password never appear in any output.

Narrow a run with `--select TEXT` (scenario ids that contain the text) and `--tag TAG` (scenarios with every tag given). Both can be repeated.

## Profile and hooks

A profile file describes your station and your CSMS: the station identity, a valid and an invalid identifier token, connector and EVSE ids, the optional parts of OCPP 2.0.1 and 2.1 your CSMS implements (`features`), timeouts, and the commands that make your CSMS start its own actions. Pass it with `--profile ocpp-test.yaml`.

```yaml
id_tokens:
  valid: TOKEN-THAT-WORKS
  invalid: TOKEN-THE-CSMS-REFUSES
hooks:
  remote_start: curl -fsS -X POST "https://csms.example.com/admin/start?cp=$OCPP_CP_ID&token=$OCPP_ID_TOKEN"
```

Some checks need the CSMS to call the station: a remote start, a reset, a variable read. The suite cannot make your CSMS do that, so a hook does it. A hook is a shell command you write, often a `curl` against your CSMS admin API. A scenario whose hook is missing is skipped.

[docs/profile.md](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/profile.md) lists every key, every hook name and the exact rules hooks follow. [examples/ocpp-test.yaml](https://github.com/abkulakli/ocpp-test-suite/blob/main/examples/ocpp-test.yaml) is a profile to copy.

## Writing scenarios

A scenario is one YAML file: an id, the requirement ids it checks, and a list of steps. Add your own with `--scenarios-dir`.

```yaml
id: v16.core.heartbeat_is_fast
title: Heartbeat is answered within a second
ocpp: "1.6"
spec_refs: ["1.6:4.6"]
summary: The central system answers a Heartbeat within one second.
steps:
  - include: _fragments/boot.yaml
  - send: Heartbeat
    expect:
      within: 1s
```

[docs/writing-scenarios.md](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/writing-scenarios.md) covers every step type, matching, templating and captures.

## Using another simulator

The two simulators in the [Quickstart](#quickstart) table have an adapter in the package. [docs/local-simulator.md](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/local-simulator.md) has the settings of ocpp-cp-simulator and what to expect from it.

For any other simulator, write an adapter. An adapter is a Python class with a handful of async methods: open a station, send a message, report the frame log. It is registered under the `ocpp_test_suite.adapters` entry-point group, and `--simulator <name>` selects it. Scenarios that need something an adapter cannot do are skipped, not failed. [docs/writing-an-adapter.md](https://github.com/abkulakli/ocpp-test-suite/blob/main/docs/writing-an-adapter.md) has the full contract.

## Coverage

<!-- coverage:start -->
A requirement counts as covered only when a scenario checks the CSMS's behavior for it. A packaged scenario cites exactly the requirements it checks, so a requirement that binds only the charging station is never cited. Requirements marked not wire-testable are counted apart and left out of the totals. In the OCPP 2.0.1 and 2.1 tables a use case and each of its functional requirements are separate rows, so the totals count both. A row listed below a total is not part of it.

#### OCPP 1.6

| Block | Covered | Total | Percent | Not wire-testable |
| --- | ---: | ---: | ---: | ---: |
| Operations (CP→CS) | 11 | 11 | 100% | 0 |
| Operations (CS→CP) | 22 | 23 | 96% | 0 |
| OCPP-J | 3 | 26 | 12% | 0 |
| Security extension | 10 | 33 | 30% | 0 |
| Other | 2 | 2 | 100% | 0 |
| **Total** | 48 | 95 | 51% | 0 |
| Data types (cited sections only) (not in the total) | 4 | 4 | 100% | 0 |

#### OCPP 2.0.1

| Block | Covered | Total | Percent | Not wire-testable |
| --- | ---: | ---: | ---: | ---: |
| A Security | 2 | 168 | 1% | 0 |
| B Provisioning | 9 | 147 | 6% | 0 |
| C Authorization | 14 | 136 | 10% | 0 |
| D Local Authorization List Management | 3 | 21 | 14% | 0 |
| E Transactions | 15 | 176 | 9% | 0 |
| F Remote Control | 12 | 98 | 12% | 0 |
| G Availability | 7 | 43 | 16% | 0 |
| H Reservation | 4 | 41 | 10% | 0 |
| I Tariff and Cost | 4 | 25 | 16% | 0 |
| J Meter Values | 3 | 44 | 7% | 0 |
| K Smart Charging | 32 | 188 | 17% | 0 |
| L Firmware Management | 4 | 70 | 6% | 0 |
| M ISO 15118 Certificate Management | 4 | 43 | 9% | 0 |
| N Diagnostics | 15 | 126 | 12% | 0 |
| O Display Message | 7 | 60 | 12% | 0 |
| P Data Transfer | 2 | 17 | 12% | 0 |
| Generic requirements | 1 | 5 | 20% | 0 |
| OCPP-J | 6 | 39 | 15% | 0 |
| **Total** | 144 | 1447 | 10% | 0 |

#### OCPP 2.1

| Block | Covered | Total | Percent | Not wire-testable |
| --- | ---: | ---: | ---: | ---: |
| A Security | 2 | 178 | 1% | 0 |
| B Provisioning | 11 | 189 | 6% | 0 |
| C Authorization | 21 | 210 | 10% | 0 |
| D Local Authorization List Management | 3 | 21 | 14% | 0 |
| E Transactions | 17 | 212 | 8% | 0 |
| F Remote Control | 13 | 106 | 12% | 0 |
| G Availability | 7 | 42 | 17% | 0 |
| H Reservation | 4 | 42 | 10% | 0 |
| I Tariff and Cost | 8 | 127 | 6% | 0 |
| J Meter Values | 3 | 46 | 7% | 0 |
| K Smart Charging | 45 | 346 | 13% | 0 |
| L Firmware Management | 4 | 70 | 6% | 0 |
| M ISO 15118 Certificate Management | 4 | 62 | 6% | 0 |
| N Diagnostics | 20 | 171 | 12% | 0 |
| O Display Message | 7 | 65 | 11% | 0 |
| P Data Transfer | 2 | 17 | 12% | 0 |
| Q Bidirectional Power Transfer | 16 | 88 | 18% | 0 |
| R DER Control | 4 | 64 | 6% | 0 |
| S Battery Swapping | 2 | 30 | 7% | 0 |
| Generic requirements | 1 | 7 | 14% | 0 |
| OCPP-J | 6 | 42 | 14% | 0 |
| **Total** | 200 | 2135 | 9% | 0 |
<!-- coverage:end -->

The tables are generated by `ocpp-test coverage --write` from the matrices in `coverage/`.

## Disclaimer

ocpp-test-suite is an independent project. It is not affiliated with or endorsed by the Open Charge Alliance. OCPP is a trademark of the Open Charge Alliance. Passing these checks is not certification of any kind.

## Contributing

See [CONTRIBUTING.md](https://github.com/abkulakli/ocpp-test-suite/blob/main/CONTRIBUTING.md).

## License

Apache License 2.0. See [LICENSE](https://github.com/abkulakli/ocpp-test-suite/blob/main/LICENSE) and [NOTICE](https://github.com/abkulakli/ocpp-test-suite/blob/main/NOTICE).
