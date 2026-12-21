#!/bin/sh
# Simulate a clean install from the README: build the wheel, install it into a fresh virtual
# environment that has nothing else in it, and run the first commands a new user runs.
#
#   tools/clean_install_check.sh [wheel]
#
# With no argument the wheel is built from this checkout (needs `uv` or the `build` package).
# Building the wheel and installing it need the network for packaging tools. The runs it makes
# never reach a simulator or a CSMS: they stop at setup, before anything is sent (one aims at
# a closed local port on purpose). It exits 1 on the first expectation that fails.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fail() { echo "clean install check FAILED: $*" >&2; exit 1; }
step() { echo "== $*"; }

if [ $# -ge 1 ]; then
  wheel=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
else
  step "build the wheel"
  if command -v uv >/dev/null 2>&1; then
    uv build --wheel --out-dir "$work/dist" "$root" >/dev/null 2>&1 || fail "uv build"
  else
    python3 -m build --wheel --outdir "$work/dist" "$root" >/dev/null 2>&1 || fail "python -m build"
  fi
  wheel=$(ls "$work"/dist/*.whl)
fi

step "install into an empty environment"
python3 -m venv "$work/venv"
"$work/venv/bin/python" -m pip install --quiet --disable-pip-version-check "$wheel" || fail "pip install"
cli="$work/venv/bin/ocpp-test"

step "--version"
"$cli" --version | grep -q '^ocpp-test [0-9]' || fail "--version does not print the version"

step "the packaged scenarios are found, for every OCPP version"
for version in 1.6 2.0.1 2.1; do
  count=$("$cli" list --ocpp "$version" | grep -c '^v' || true)
  [ "$count" -ge 30 ] || fail "list --ocpp $version shows only $count scenarios"
done

step "a run without an API key stops at setup (exit 2) and names the variable"
"$cli" run --help | grep -q -- '--simulator' || fail "run --help has no --simulator"
code=0
env -u SIMITNOW_API_KEY "$cli" run --csms-url ws://csms.example.test/ocpp --cp-id CP1 --ocpp 1.6 \
  >"$work/out" 2>&1 || code=$?
[ "${code:-0}" -eq 2 ] || fail "a run without an API key exits ${code:-0}, expected 2"
grep -q 'SIMITNOW_API_KEY' "$work/out" || fail "the missing-key message does not name SIMITNOW_API_KEY"

step "the local simulator adapter reports an unreachable daemon as a setup error"
code=0
OCPP_CP_SIMULATOR_URL=http://127.0.0.1:9 "$cli" run --simulator ocpp-cp-simulator \
  --csms-url ws://localhost:8080/ocpp --cp-id CP1 --ocpp 1.6 --select ".heartbeat" \
  >"$work/out" 2>&1 || code=$?
[ "$code" -eq 2 ] || fail "an unreachable daemon exits $code, expected 2"
grep -q 'OCPP_CP_SIMULATOR_URL' "$work/out" || fail "the message does not name OCPP_CP_SIMULATOR_URL"

step "an unknown simulator is a setup error that lists the installed adapters"
code=0
"$cli" run --simulator nope --csms-url ws://x.example.test/ocpp --cp-id CP1 --ocpp 1.6 \
  >"$work/out" 2>&1 || code=$?
[ "$code" -eq 2 ] || fail "an unknown simulator exits $code, expected 2"
grep -q 'ocpp-cp-simulator' "$work/out" || fail "the message does not list the installed adapters"

echo "clean install check passed"
