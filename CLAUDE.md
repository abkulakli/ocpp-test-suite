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
tests/            pytest suite
.github/workflows/ci.yml
```
