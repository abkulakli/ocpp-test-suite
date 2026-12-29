# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What This Repo Is

`ocpp-test-suite` is an open-source Python CLI (`ocpp-test`) that runs YAML OCPP test
scenarios. The suite does not simulate a charge point itself: it drives an external
simulator through adapters. SimItNow is the adapter `ocpp-test` uses unless told otherwise and ocpp-cp-simulator is the local one; other
simulators can be plugged in through the `ocpp_test_suite.adapters` entry-point group.

## Global Constraints

- **No simulator in the suite.** The package holds no charge-point or central-system
  simulation code. Simulator behavior lives behind the adapter interface.
- **Never quote OCA spec text.** The OCPP specifications belong to the Open Charge Alliance.
  Scenarios, docs and comments refer to requirements by ID or section number and describe
  the behavior in our own words. The JSON schemas shipped in the package are attributed in
  `NOTICE`.
- **No endorsement claims.** Never use the words "certified", "compliant", "compliance" or
  "official" about this tool, in code, docs, reports or scenario text. The only exception is
  the disclaimer in the README, which states that the tool is not certified by anyone.
- **No OCPP connections from the suite.** No module opens a WebSocket (or any other OCPP
  connection) to a central system. All OCPP traffic goes through an adapter.
- **The suite is simulator-neutral; two adapters ship today (SimItNow, hosted; ocpp-cp-simulator, local).** The
  README presents the suite as working with any simulator that has an adapter. The
  two that ship an adapter are equals: each is named once in the intro and has one row in the
  Quickstart table, and every Quickstart route has one example per simulator, each with an
  explicit `--simulator`. Outside the Quickstart and "Reaching your CSMS" the README does not
  name SimItNow. No prose file calls it "the default simulator" or carries a tracked (`utm_`) link,
  and the README has no marketing section; `tests/test_distribution.py` pins this (only
  `docs/reviews-phase1.md` is exempt, because it quotes an old link as a record). Elsewhere SimItNow appears only as the shipped adapter
  (its code, the entry point, the CLI and Action default) and as `SIMITNOW_API_KEY` in setup
  examples. SimItNow is a hosted service: no public file says or implies that it runs locally, also when a
  test run of ours did so. Reports carry no promotional line: the terminal and HTML reports name a simulator only
  as the adapter that ran or in that adapter's own messages, and JUnit XML never names SimItNow.
- **Nothing private in committed files.** No code, hostnames or data from any private
  repository, and no business plans, quotas, prices or internal paths.
- **Everything is written in English:** code, comments, docs, commit messages and scenario
  descriptions.
- **Public repo.** Do not commit secrets, credentials, private URLs or customer data.
- **Python >= 3.10** (the oldest long-term-support system Python; `tests/test_install_guidance.py` pins the floor, the classifiers and the CI matrix to each other, so change them together), src layout (`src/ocpp_test_suite/`), Apache-2.0 license.
- **Check what the oldest supported Python does, not only the newest.** Run the whole suite on 3.10
  before claiming support (`uv venv --python 3.10`). Two differences bit before 3.11:
  `asyncio.wait_for` raises `asyncio.TimeoutError`, a different class from the built-in
  `TimeoutError` (catch `asyncio.TimeoutError`), and `datetime.fromisoformat` rejects a trailing
  `Z` and fractions that are not 3 or 6 digits (`_iso.py` `unix_seconds` reads the
  standard library first and a loose reader second). `tomllib` and `datetime.UTC` do not exist on
  3.10 either.
- **Every update updates the README in the same PR.** A change to scenarios, adapters, commands,
  options, Action inputs, requirements or install steps is not done until the README says the same
  thing. If the README needs no change, say so in the PR description.
- **The README describes `main`, PyPI serves the last release.** Whatever was added since the last
  tag is missing for a user who installs from PyPI, runs the `:1` image or uses `@v1`, so a
  user-visible change needs a release before the README is true for them. Before editing install or
  quickstart text, install the published package into a clean environment
  (`uv venv v && uv pip install -p v ocpp-test-suite`) and run the commands as written.
- **A new scenario comes with its proof and its place in every list.** Add the YAML, and its id to
  the id and hook lists in `tests/test_packaged_scenarios.py` (`tests/test_packaged_scenarios_v21.py`
  for one that only 2.1 has) and the counts in
  `tests/acceptance/common.py`. A wire scenario gets a row in `tests/test_new_scenarios_against_broken_csms.py`
  that runs it against a CSMS broken on purpose and expects fail or warn (a scenario that cannot go
  red proves nothing). A hook scenario gets the hook in `nightly/hooks/`, the profile, `docs/profile.md`
  and `examples/ocpp-test.yaml`, and the full nightly run on both rigs is repeated into
  `docs/e2e-phase1.md`. One exception: what the OCPP 2.1
  CitrineOS profile cannot serve is listed with its reason in `CITRINEOS_LACKS` of
  `tests/test_nightly.py`, which fails when an entry is no longer needed. A step id like
  `heartbeat` in a `select` also matches `*.heartbeat_*` siblings, so tests select with
  `.heartbeat`.
- **Test-first.** Write a failing test, watch it fail, then implement. CI requires 80%
  branch-aware coverage.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"   # set up
.venv/bin/pytest -v                                           # tests
.venv/bin/pytest -n 16 --dist worksteal --cov=ocpp_test_suite --cov-branch --cov-fail-under=80   # as CI
.venv/bin/ruff check .                                        # lint
.venv/bin/ocpp-test --version                                 # prints "ocpp-test 0.10.0"
```

## Layout

```
src/ocpp_test_suite/
  adapters/       simitnow.py (hosted, REST) and cp_simulator.py (local daemon, JSON-RPC over POST /mcp);
                  both retry a refused connect for a station id they closed a moment ago
  __init__.py     version
  cli.py          click entry point (ocpp-test)
  coverage.py     requirements matrix and the coverage command
tests/            pytest suite
coverage/         requirements matrices (v16.yaml, v201.yaml, v21.yaml); tools/extract_req_ids.py lists ids
tools/            maintainer scripts: extract_req_ids.py, sync_schemas.py (copies the ocpp schemas of 1.6, 2.0.1 and 2.1, checks
                  NOTICE), mcdc_pin.py (the pin harness behind docs/mcdc-phase1.md), clean_install_check.sh
                  (builds the wheel, installs it into an empty venv, runs the first README commands; CI job
                  clean-install)
docs/              user guides (profile, writing scenarios, writing an adapter, tunnel, local simulator); mcdc-phase1.md and
                   reviews-phase1.md hold the MC/DC table and the review results
examples/          a profile and a GitHub workflow to copy
nightly/           the end-to-end rig: compose files for SteVe and CitrineOS, profiles, hooks, runbook (README.md);
                   results go into docs/e2e-phase1.md
action.yml         Docker GitHub Action; docker/action-entrypoint.sh maps its inputs to flags
Dockerfile         stages: base, action (root, for the Action), cli (non-root, default)
.github/workflows/ci.yml, release.yml
```
