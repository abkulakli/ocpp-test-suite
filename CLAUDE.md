# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What This Repo Is

`ocpp-test-suite` is an open-source Python CLI (`ocpp-test`) that runs YAML OCPP test
scenarios. The suite does not simulate a charge point itself: it drives an external
simulator through adapters. SimItNow is the default simulator adapter; other simulators can
be plugged in through the `ocpp_test_suite.adapters` entry-point group.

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
- **SimItNow is only the default adapter.** Docs may tell users to sign up and set
  `SIMITNOW_API_KEY`. Beyond that it appears in the adapter itself, one footer line in the
  terminal and HTML reports, and one marketing section in the README. It never appears in
  JUnit XML output.
- **Nothing private in committed files.** No code, hostnames or data from any private
  repository, and no business plans, quotas, prices or internal paths.
- **Everything is written in English:** code, comments, docs, commit messages and scenario
  descriptions.
- **Public repo.** Do not commit secrets, credentials, private URLs or customer data.
- **Python >= 3.11**, src layout (`src/ocpp_test_suite/`), Apache-2.0 license.
- **Test-first.** Write a failing test, watch it fail, then implement. CI requires 80%
  branch-aware coverage.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"   # set up
.venv/bin/pytest -v                                           # tests
.venv/bin/pytest --cov=ocpp_test_suite --cov-branch --cov-fail-under=80
.venv/bin/ruff check .                                        # lint
.venv/bin/ocpp-test --version                                 # prints "ocpp-test 0.1.0"
```

## Layout

```
src/ocpp_test_suite/
  __init__.py     version
  cli.py          click entry point (ocpp-test)
  coverage.py     requirements matrix and the coverage command
tests/            pytest suite
coverage/         requirements matrices (v16.yaml, v201.yaml); tools/extract_req_ids.py lists ids
tools/            maintainer scripts: extract_req_ids.py, sync_schemas.py (copies the ocpp schemas, checks
                  NOTICE), mcdc_pin.py (the pin harness behind docs/mcdc-phase1.md)
docs/              user guides (profile, writing scenarios, writing an adapter, tunnel); mcdc-phase1.md and
                   reviews-phase1.md hold the MC/DC table and the review results
examples/          a profile and a GitHub workflow to copy
nightly/           the end-to-end rig: compose files for SteVe and CitrineOS, profiles, hooks, runbook (README.md);
                   results go into docs/e2e-phase1.md
action.yml         Docker GitHub Action; docker/action-entrypoint.sh maps its inputs to flags
Dockerfile         stages: base, action (root, for the Action), cli (non-root, default)
.github/workflows/ci.yml, release.yml
```
