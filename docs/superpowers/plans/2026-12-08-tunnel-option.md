# `--tunnel` Option Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ocpp-test run --tunnel` starts a `cloudflared` quick tunnel to a CSMS on the user's machine, runs the suite against the public address, and always stops the tunnel.

**Architecture:** A new module `src/ocpp_test_suite/tunnel.py` holds URL validation and rewriting and a context manager that runs the tunnel program in its own session (like `_hooks.py`). A small shared module `_hosts.py` carries the "local host" rule that the SimItNow adapter already has. `cli.py` validates everything first, starts the tunnel last, and wraps the run in the context manager.

**Tech Stack:** Python 3.11 standard library (`subprocess`, `tempfile`, `signal`, `re`, `urllib.parse`), click, pytest, ruff. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-07-tunnel-option-design.md`

## Global Constraints

- Follow `CLAUDE.md`: test-first (failing test, watch it fail, then implement), 80% branch coverage, English everywhere, Python >= 3.11, public repo, no endorsement wording about any tool; tunnel programs are named as examples only.
- No OCPP connection and no WebSocket is opened by the suite. The helper only starts a program.
- Supported target: `ws://` with a loopback or private host. A public URL gives "no tunnel needed"; `wss://` to a local host gives a message that only plain `ws://` targets are supported.
- Only `cloudflared` in this version. `--tunnel` is a plain switch. No profile-file or environment setting.
- Every tunnel problem is a `SetupError` (exit code 2), one line, no traceback.
- Reports (terminal, JUnit, HTML) show the URL the user typed, never the random tunnel address.
- No tunnel support in the Docker image or the GitHub Action: `action.yml` and `docker/action-entrypoint.sh` stay unchanged.
- The tunnel is the last thing started: scenario selection, profile and report paths are validated first, so a doomed run never opens a public address.

## Review Focus

1. The process is killed on SIGTERM and on terminal close, not only on Ctrl-C or a normal exit (it runs in its own session, so a dying parent would leave it running). Pinned in Task 4.
2. The program prints no address, prints it late, or exits at once: expected an error with the last lines of its output within the time limit, and no process left. Pinned in Task 4.
3. Target URL shapes: IPv6 (`ws://[::1]:9000/ocpp`), no port, no path, a query string, and user info (`ws://user:pw@localhost:9000`): expected a correct target and public URL for the first four, and a one-line rejection for user info that tells the user to use `--password`. Pinned in Task 3.
4. A run that would fail anyway (no scenario matches, bad profile, unwritable report path, unknown simulator) must not start a tunnel. Pinned in Task 5.
5. The tunnel address must not leak into the report header or the JUnit properties. Pinned in Task 5.

---

### Task 1: Spike with a real `cloudflared` and record findings

Throwaway. Answers what the design leaves open. Needs `cloudflared` installed and the `nightly/` SteVe rig (see `nightly/README.md`).

**Files:**
- Modify: `docs/superpowers/specs/2026-12-07-tunnel-option-design.md` (append a `## Findings` section)

**Interfaces:**
- Produces: a `## Findings` section of at most 20 lines with: (a) the exact line `cloudflared` prints with the address and the stream it uses (stdout or stderr), and the regex that matches it; (b) whether a WebSocket upgrade passes the `Sec-WebSocket-Protocol` header and a Basic auth password unchanged; (c) whether SteVe accepts the connection with the public `Host` value, and if not, whether `--http-host-header` fixes it (this decides the constant `EXTRA_ARGS` in Task 4); (d) the exit behaviour when the target port is closed.

- [ ] **Step 1:** Start the SteVe rig and run `cloudflared tunnel --url http://localhost:<steve-port>` by hand. Expected: an `https://<random>.trycloudflare.com` address appears in the output.
- [ ] **Step 2:** From a second terminal connect through the address with a WebSocket client that sends `Sec-WebSocket-Protocol: ocpp1.6` and Basic auth (any client; keep it outside the repo). Expected: SteVe answers the boot of a known charge point id; if it refuses, retry with `--http-host-header localhost:<steve-port>` and record which worked.
- [ ] **Step 3:** Stop the program, run it again against a closed port, note what it prints and its exit code.
- [ ] **Step 4:** Write the `## Findings` section. Commit: `git add docs/superpowers/specs/2026-12-07-tunnel-option-design.md && git commit -m "docs: tunnel spike findings"`. If (b) fails (subprotocol or auth not passed), stop and bring it back to the project owner before Task 2.

---

### Task 2: Share the "local host" rule

**Files:**
- Create: `src/ocpp_test_suite/_hosts.py`, `tests/test_hosts.py`
- Modify: `src/ocpp_test_suite/adapters/simitnow.py` (use the shared rule; message gains `--tunnel`), `tests/test_adapter_simitnow.py` (one assertion)

**Interfaces:**
- Produces in `_hosts.py`: `is_local_host(host: str) -> bool` (the body of today's `_is_local_host`) and `is_local_url(url: str) -> bool` (`False` for an unparsable URL or one with no host; otherwise `is_local_host` of its hostname).
- `check_reachable_url(url: str) -> str | None` keeps its signature and behaviour; its message now ends with `... or run with --tunnel (see docs/tunnel.md in the ocpp-test-suite repository).`

- [ ] **Step 1: Write the failing tests** in `tests/test_hosts.py`: parametrize `is_local_url` over every URL the existing `test_private_urls_flagged` cases list (expect `True`), over `test_public_urls_pass` cases (expect `False`), and over `["", "not a url", "ws://[::1/ocpp"]` (expect `False`). In `tests/test_adapter_simitnow.py::test_private_urls_flagged` add `assert "--tunnel" in message`.
- [ ] **Step 2: Run to confirm they fail:** `.venv/bin/pytest tests/test_hosts.py tests/test_adapter_simitnow.py -k "hosts or private_urls" -v`. Expected: FAIL (`No module named ocpp_test_suite._hosts`, missing `--tunnel`).
- [ ] **Step 3: Implement.** Move `_is_local_host` and `_LOCAL_SUFFIXES` into `_hosts.py` as the public names above; `simitnow.check_reachable_url` calls `is_local_url`-style logic through the shared module and appends the `--tunnel` words. No behaviour change otherwise.
- [ ] **Step 4: Run:** `.venv/bin/pytest tests/test_hosts.py tests/test_adapter_simitnow.py -q`. Expected: PASS.
- [ ] **Step 5: Commit:** `git add src tests && git commit -m "refactor: share the local host rule; point the unreachable-URL message at --tunnel"`

---

### Task 3: Target and public URL

**Files:**
- Create: `src/ocpp_test_suite/tunnel.py`, `tests/test_tunnel.py`

**Interfaces:**
- Consumes: Task 2 `is_local_url`; `SetupError` from `ocpp_test_suite.adapters`.
- Produces: `local_target(csms_url: str) -> str` returning the `http://host:port` the tunnel program should forward to (IPv6 hosts keep their brackets; a missing port gives no port, which the program reads as 80); `public_url(address: str, csms_url: str) -> str` returning `wss://<host of address><path and query of csms_url>`. Both raise `SetupError` with one-line messages.

- [ ] **Step 1: Write the failing tests** in `tests/test_tunnel.py`:
  - `test_local_target_for_common_shapes`: `ws://localhost:9000/ocpp` gives `http://localhost:9000`; `ws://[::1]:9000/ocpp` gives `http://[::1]:9000`; `ws://192.168.1.5/ocpp` gives `http://192.168.1.5`; `ws://localhost:9000` (no path) gives `http://localhost:9000`.
  - `test_public_url_keeps_path_and_query`: `public_url("https://quiet-demo-1234.trycloudflare.com", "ws://localhost:9000/steve/websocket?x=1")` equals `wss://quiet-demo-1234.trycloudflare.com/steve/websocket?x=1`; with no path it equals `wss://quiet-demo-1234.trycloudflare.com`.
  - `test_public_target_is_refused`: `ws://csms.example.test/ocpp` raises `SetupError` whose message contains `no tunnel needed`.
  - `test_tls_target_is_refused`: `wss://localhost:9443/ocpp` raises `SetupError` mentioning `ws://`.
  - `test_user_info_is_refused`: `ws://user:pw@localhost:9000/ocpp` raises `SetupError` containing `--password`; the message must not contain `pw`.
  - `test_unparsable_or_wrong_scheme_is_refused`: `http://localhost:9000`, `localhost:9000` and `""` raise `SetupError`.
- [ ] **Step 2: Run to confirm they fail:** `.venv/bin/pytest tests/test_tunnel.py -v`. Expected: FAIL (`No module named ocpp_test_suite.tunnel`).
- [ ] **Step 3: Implement both functions** in `tunnel.py` with `urllib.parse.urlsplit`.
- [ ] **Step 4: Run:** `.venv/bin/pytest tests/test_tunnel.py -v`. Expected: PASS.
- [ ] **Step 5: Commit:** `git add src tests && git commit -m "feat: tunnel target and public URL rules"`

---

### Task 4: Run and stop the tunnel program

**Files:** Modify `src/ocpp_test_suite/tunnel.py`, `tests/test_tunnel.py`; create `tests/fake_tunnel.py` (a fixture, not a test)

**Interfaces:**
- Consumes: Task 3 `local_target`, `public_url`; the Task 1 findings (address regex, stream, `EXTRA_ARGS`).
- Produces: constants `TUNNEL_PROGRAM = "cloudflared"`, `START_TIMEOUT = 30.0`, `EXTRA_ARGS: tuple[str, ...]` (empty unless Task 1 (c) says otherwise); frozen dataclass `Tunnel` with `url: str` and method `exited_early(self) -> bool`; `open_tunnel(csms_url: str, *, program: str = TUNNEL_PROGRAM, timeout: float = START_TIMEOUT) -> contextlib.AbstractContextManager[Tunnel]`.
- `tests/fake_tunnel.py` offers a pytest fixture `fake_tunnel(tmp_path, monkeypatch)` returning a function `install(mode: str) -> Path`. It writes an executable script named `cloudflared` into a directory it prepends to `PATH`. The script records its pid in `<tmp>/tunnel.pid`. Modes: `normal` (prints a line with `https://quiet-demo-1234.trycloudflare.com` in the stream the findings name, then sleeps), `silent` (prints nothing, sleeps), `late` (prints the address after 1 s), `exits` (prints `error: bind failed` and exits 1). Add a helper `process_alive(pid: int) -> bool`.

- [ ] **Step 1: Write the failing tests** in `tests/test_tunnel.py`:
  - `test_open_tunnel_yields_public_url_and_stops_the_program`: inside the `with`, `tunnel.url == "wss://quiet-demo-1234.trycloudflare.com/ocpp"`; the recorded pid is alive; after the block it is gone.
  - `test_program_is_stopped_when_the_body_raises`: raise inside the block; the pid is gone afterwards.
  - `test_program_is_stopped_on_sigterm`: run a small subprocess (`python -c`) that enters `open_tunnel` and then waits; send it `SIGTERM`; assert it exits and the fake program's pid is gone within 5 s (Review Focus 1).
  - `test_missing_program_names_it_and_the_guide`: `program="no-such-tunnel-xyz"` raises `SetupError` containing the program name and `docs/tunnel.md`.
  - `test_no_address_in_time_reports_the_last_output`: mode `silent`, `timeout=0.5`: `SetupError` that says no address appeared within the time and the process is gone (Review Focus 2).
  - `test_program_that_exits_at_once_reports_its_output`: mode `exits`: `SetupError` containing `bind failed`.
  - `test_late_address_is_accepted_within_the_limit`: mode `late`, `timeout=5`: succeeds.
  - `test_exited_early_is_true_after_the_program_dies_mid_run`: kill the recorded pid inside the block; `tunnel.exited_early()` is `True`.
- [ ] **Step 2: Run to confirm they fail:** `.venv/bin/pytest tests/test_tunnel.py -k "open_tunnel or program or address or exited or sigterm" -v`. Expected: FAIL.
- [ ] **Step 3: Implement `open_tunnel`.** Start the program with `subprocess.Popen` in a new session, stdout and stdin to `DEVNULL` (or the stream the findings name) and the address stream to a temporary file that is polled every 0.1 s, like `_hooks.run_hook`. Kill the process group with `SIGKILL` in `finally`. For SIGTERM: while inside the block, install a handler that raises `SystemExit(143)`, and restore the previous handler on exit (only when running in the main thread).
- [ ] **Step 4: Run:** `.venv/bin/pytest tests/test_tunnel.py -q`. Expected: PASS.
- [ ] **Step 5: Commit:** `git add src tests && git commit -m "feat: start and stop the tunnel program safely"`

---

### Task 5: Wire `--tunnel` into `run`

**Files:** Modify `src/ocpp_test_suite/cli.py`, `tests/test_cli_run.py`

**Interfaces:**
- Consumes: Task 4 `open_tunnel`, `Tunnel`; the existing `run_command` flow (`load_profile`, `collect_scenarios`, `_prepare_report_paths`, `StationSpec`, `runner.run_suite`).
- Produces: option `--tunnel` (flag, help: "Open a temporary public tunnel to a CSMS on this machine for the run.") on `run`. With it, `StationSpec.csms_url` is the tunnel's public URL while `RunMeta.csms_url` stays the URL the user typed.
- Terminal lines (to stderr, so the report on stdout is unchanged): before the run `Tunnel open: <host of the public URL> -> <local target>. Your CSMS is reachable from the internet until this command ends.`; after the run, only if `exited_early()`, `Warning: the tunnel program stopped during the run; later failures may come from that.`

- [ ] **Step 1: Write the failing tests** in `tests/test_cli_run.py`, using the existing `mine`/`packaged`-style fixtures for scenarios and the `fake_tunnel` fixture:
  - `test_tunnel_runs_against_the_public_url`: with `--tunnel` and `--csms-url ws://localhost:9000/ocpp`, the `StationSpec` the fake adapter received has `csms_url == "wss://quiet-demo-1234.trycloudflare.com/ocpp"`; exit code is 0; the fake program is gone afterwards.
  - `test_report_shows_the_typed_url_not_the_tunnel_address`: the terminal header contains `ws://localhost:9000/ocpp`; neither the terminal output nor the JUnit properties contain `trycloudflare` (Review Focus 5).
  - `test_notice_goes_to_stderr_with_the_exposure_reminder`: read `result.stdout` and `result.stderr` of the click result (use whichever of `CliRunner(mix_stderr=False)` or the default separate streams the installed click version supports); the notice contains `reachable from the internet` and is not in stdout.
  - `test_tunnel_with_a_public_url_exits_2_without_starting_anything`: `--csms-url wss://csms.example.test/ocpp` gives exit 2, output containing `no tunnel needed`, and no recorded pid.
  - `test_doomed_runs_do_not_start_a_tunnel`: parametrize over no matching scenario (`--select nosuchthing`), a profile that does not load, a report path that cannot be created, and an unknown simulator; each exits 2 and leaves no pid file (Review Focus 4).
  - `test_tunnel_failure_is_a_setup_error`: mode `silent` with a short timeout (monkeypatch `tunnel.START_TIMEOUT`) gives exit 2 and a one-line message, no traceback.
  - `test_run_without_the_flag_is_unchanged`: the existing tests keep passing; add one asserting no program is started and `StationSpec.csms_url` equals the typed URL.
- [ ] **Step 2: Run to confirm they fail:** `.venv/bin/pytest tests/test_cli_run.py -k tunnel -v`. Expected: FAIL (`No such option: --tunnel`).
- [ ] **Step 3: Implement.** In `run_command`, after `_prepare_report_paths(...)`, call `tunnel.local_target(csms_url)` when the flag is set (validation only), then build the `ExitStack`, enter `open_tunnel`, build the `StationSpec` with the tunnel URL, run the suite inside the stack, print the post-run warning if needed. Keep the order: profile, adapter, scenarios, report paths, validation, tunnel.
- [ ] **Step 4: Run the whole file and the neighbours:** `.venv/bin/pytest tests/test_cli_run.py tests/test_tunnel.py tests/test_docs_match_code.py -q`. Expected: PASS.
- [ ] **Step 5: Commit:** `git add src tests && git commit -m "feat: ocpp-test run --tunnel"`

---

### Task 6: Docs and the full check

**Files:** Modify `docs/tunnel.md`, `README.md`, `tests/test_distribution.py` (only if a docs check needs the new wording)

**Interfaces:** Consumes the finished flag.

- [ ] **Step 1: Write the failing docs test** in `tests/test_docs_match_code.py`: `test_the_tunnel_guide_leads_with_the_flag`: `docs/tunnel.md` contains `ocpp-test run --tunnel` before the words `Using a tunnel by hand`, and says that the Docker image and the GitHub Action need the manual steps. Run it and expect FAIL.
- [ ] **Step 2: Edit `docs/tunnel.md`.** New first section "The short way": install a tunnel program (cloudflared named as an example), run `ocpp-test run --tunnel --csms-url ws://localhost:9000/ocpp --cp-id TEST01 --ocpp 1.6`, what it prints, that the CSMS is public until the command ends, limits (plain `ws://` targets, pip install only, free tunnel services have no uptime promise). Keep the existing manual steps under "Using a tunnel by hand" for Docker, the Action and `wss://` targets. Keep the sentence about hooks and "inside the container" that `tests/test_distribution.py` checks.
- [ ] **Step 3: Edit `README.md`.** In the paragraph about local development (the one that links `docs/tunnel.md`), add the flag and one example command. The example must parse: `tests/test_docs_match_code.py::test_every_ocpp_test_command_in_the_readme_parses` runs every `ocpp-test` command in the README.
- [ ] **Step 4: Run everything:** `.venv/bin/pytest --cov=ocpp_test_suite --cov-branch --cov-fail-under=80 -q` and `.venv/bin/ruff check .`. Expected: all pass, coverage >= 80%.
- [ ] **Step 5: Commit:** `git add docs README.md tests && git commit -m "docs: lead the tunnel guide with --tunnel"`

---

### Task 7: One real run

**Files:** none (a check, not a change)

- [ ] **Step 1:** With `cloudflared` installed, SteVe running (`nightly/README.md`) and `SIMITNOW_API_KEY` set by the project owner, run `.venv/bin/ocpp-test run --tunnel --csms-url ws://localhost:<steve-port>/steve/websocket/CentralSystemService --cp-id <known id> --ocpp 1.6 --select heartbeat`. Expected: the notice line, a `pass` for the heartbeat scenario, exit code 0, and `pgrep cloudflared` shows nothing afterwards.
- [ ] **Step 2:** Press Ctrl-C in a second run during the scenario. Expected: exit, no `cloudflared` left.
- [ ] **Step 3:** If `SIMITNOW_API_KEY` is not available in the session, stop and ask the project owner to run Step 1 and paste the output. Report the result as it is. Do not push, tag or open a pull request: those need the project owner's explicit yes.
