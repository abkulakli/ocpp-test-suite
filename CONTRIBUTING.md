# Contributing

This file covers setup, what a change needs and the rules the project keeps.

## Set up

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Python 3.10 or newer.

## Checks

```bash
.venv/bin/ruff check .
.venv/bin/ocpp-test coverage --check
.venv/bin/pytest -n 16 --dist worksteal --cov=ocpp_test_suite --cov-branch --cov-fail-under=80
```

CI runs the same three on Python 3.10 to 3.14. The tests spend most of their time waiting, so they run in 16 processes (`pytest-xdist`), also on a machine with fewer cores. The tests use a fake adapter (`tests/fake_adapter.py`), so they need no network and no API key.

Write the test first: a failing test, then the change that makes it pass.

## Adding or changing a scenario

- Scenario files are in `src/ocpp_test_suite/scenarios/<v16|v201|v21>/<group>/`. [docs/writing-scenarios.md](docs/writing-scenarios.md) describes the format. A scenario that 2.0.1 and 2.1 share goes into `v201/` and says `also: ["2.1"]`; it is not copied. A file goes into `v21/` only when 2.1 differs from 2.0.1 or the scenario is for 2.1 only.
- Say in the pull request which documents you wrote the scenario from. No text or code may come from another test suite or a published test case document.
- Cite requirements in `spec_refs` by id or section number. Do not paste text from the OCPP specifications; they belong to the Open Charge Alliance. Describe the behaviour in your own words.
- Add every requirement the scenario covers to the matrix in `coverage/` (`v16.yaml`, `v201.yaml` or `v21.yaml`), then refresh the README table with `ocpp-test coverage --write`. `ocpp-test coverage --check` fails on an unknown id and on a stale table.
- A check that depends on something only your CSMS can do (starting a remote action, for instance) goes through a trigger hook and a `requires` entry, so it is skipped, not failed, where the hook is missing.
- Every packaged scenario must pass against a correct CSMS and fail for the right reason against a broken one. Add a fake-adapter test for each case.

## Adding an adapter

Adapters for other simulators are welcome. They live in their own package and register through the `ocpp_test_suite.adapters` entry point; see [docs/writing-an-adapter.md](docs/writing-an-adapter.md). If you want one listed or shipped here, open an issue first.

## Rules the project keeps

- No simulator in this package. The suite drives a simulator through an adapter. It holds no charge point or CSMS simulation code and opens no OCPP connection itself.
- No specification text. Refer to requirements by id.
- No endorsement claims. Do not describe the suite with words that suggest approval by a standards body. The README disclaimer says what the project is and is not.
- Nothing private. No secrets, internal hostnames or customer data in code, tests or docs.
- English only for code, comments, docs and commit messages.

## Pull requests

Keep a change focused. Say what it does and how you checked it. A pull request that changes behaviour comes with the tests that show it.

## Releases

Maintainers release in two steps: merge a pull request that raises `__version__` in `src/ocpp_test_suite/__init__.py`, updates the version asserted in `tests/test_cli_version.py` and the `--version` example in `CLAUDE.md`, then pull `main` and push a tag such as `v0.2.0` on the merge commit. The tag must match the version in `src/ocpp_test_suite/__init__.py`. The release workflow runs the checks, publishes to PyPI, pushes the container images to GHCR and moves the `v1` tag. The `1-action` image is what `action.yml` runs; it is the same package built to run as root, because GitHub runs container actions as root.
