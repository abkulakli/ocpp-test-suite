# A `--tunnel` option for local CSMS testing

## Intent

The default simulator runs in the cloud, so a CSMS on `localhost` or a private address is out of its
reach. Today a user fixes that by hand: start a tunnel, copy its address, change `ws://` to `wss://`,
paste it into `--csms-url`, remember to stop the tunnel (`docs/tunnel.md`). That is the first wall a
developer hits on a laptop, before seeing any result. This adds one flag that does those steps.

## Goals

- `ocpp-test run --tunnel --csms-url ws://localhost:9000/ocpp --cp-id TEST01 --ocpp 1.6` runs the suite
  against a CSMS on the user's machine with no manual tunnel steps.
- The run reads the same as a run against a public CSMS: same scenarios, results and exit codes.
- The tunnel always closes when the run ends, fails or is interrupted.

## Non-goals

- No bundled tunnel client, no downloading of one, no account handling. The suite starts a tunnel program
  the user has already installed.
- No hosted relay of our own.
- No support in the Docker image or the GitHub Action in this version (see Constraints).
- No tunnel for `wss://` local targets (TLS to a local CSMS), no tunnel for non-local targets.
- No profile-file or environment setting for it. One flag only.

## Anti-goals

- A tunnel left running after the command exits.
- The user not knowing their CSMS is reachable from the internet while the run lasts.
- Any OCPP connection opened by the suite: the helper only starts a program, like a trigger hook does.
- A failure that looks like a CSMS problem when the tunnel is the cause.

## Constraints

- Repo rules in `CLAUDE.md` hold: test-first, 80% branch coverage, English, Python >= 3.11, public repo,
  no endorsement wording about any tool. Tunnel programs are named as examples, as `docs/tunnel.md` does.
- Run-time exposure: the CSMS is public through a random address until the command ends. The command
  prints one line with that address and a reminder that it closes at the end.
- A CSMS inside the Docker image or the Action's container is not on the container's `localhost`, so a
  tunnel started there would point at the wrong machine. That is why those two are out of scope; the guide
  keeps telling them to start a tunnel as a separate step.
- Exit code 2 (setup error) covers every tunnel problem, with a one-line message and no traceback.

## Approaches

1. **Docs only (today).** Nothing to maintain, but the wall stays. Not chosen.
2. **Wrap `cloudflared` quick tunnels (chosen).** One command, no account or token, the public address is
   printed on the program's output. Cost: depends on a third-party free service with no uptime promise.
3. **Wrap `ngrok`.** Same idea, but it needs an account and an auth token before first use, which is the
   friction we are removing. Possible later behind the same flag value.
4. **A relay hosted by us.** Best experience and the strongest tie to the default simulator, but it means
   running and securing public infrastructure. Not now.

## Design

- Module `src/ocpp_test_suite/tunnel.py`; the CLI gets `--tunnel` (flag) on `run`. Flag value support:
  `cloudflared` only in this version, so the flag is a plain switch and `--tunnel cloudflared` is not needed.
- Flow in `run`: validate, then start the tunnel, then rewrite the URL, then run the suite, then stop the
  tunnel in a `finally` block that also runs on Ctrl-C.
- Validation before anything starts: `--csms-url` must be `ws://` with a loopback or private host, using the
  same "local host" rule the default adapter already uses. A public URL gives "no tunnel needed"; `wss://` to
  a local host gives a message that says the tunnel supports plain `ws://` targets only.
- Start: run `cloudflared tunnel --url http://<host>:<port>` in its own session (as `_hooks.py` does), read its
  output until the public `https://...` address appears (30 s limit), then build the URL for the suite:
  scheme `wss://`, host from the tunnel, path and query from the user's URL.
- Stop: kill the process group, as `_hooks._kill` does. If the program exits during the run, print one warning
  line at the end.
- Reports show the URL the user typed, not the random tunnel address. The adapter and the frame log use the
  tunnel address.
- Errors (all exit 2, one line): program not found (name the program and point to `docs/tunnel.md`); no address
  within the time limit (include the last lines of its output); a closed target port is not checked by the helper;
  the simulator's own connect error reports it.
- The default adapter's "points at this machine" message gains the words "or run with --tunnel".
- Docs: `docs/tunnel.md` leads with `--tunnel`, keeps the manual steps as the fallback and as the answer for
  Docker and the Action; `README.md` line about local CSMS mentions the flag.
- Tests: a fake tunnel program (a small script put first on `PATH`) prints an address then waits, so the unit
  tests need no network; cover the URL rewrite, the start and stop order, the stop on failure and interrupt,
  each error message, and that no process is left behind.

## Spike first (throwaway, an hour)

With a real `cloudflared` and the `nightly/` SteVe rig: confirm a WebSocket upgrade passes with the OCPP
subprotocol and a Basic auth password; check whether a CSMS that looks at the `Host` header still accepts the
connection (if not, pass `--http-host-header`); confirm what the program prints and where the address
appears. A failed assumption comes back to the project owner before building on it.

## Left to the builder

Exact wording of messages, the output-reading loop, the `PATH` lookup, how the shared "local host" rule is
shared between the adapter and the tunnel module, and the fake-program test fixture.
