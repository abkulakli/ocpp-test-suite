#!/bin/bash
# Entrypoint of the GitHub Action image. GitHub passes each action input as an INPUT_<NAME>
# environment variable (the name is upper-cased, hyphens stay); this script turns them into an
# `ocpp-test run` command line and hands over its exit code. It needs bash: a POSIX sh such as
# dash drops environment variables whose names contain a hyphen (INPUT_CSMS-URL).
set -eu
set -f # values are passed on as they are: no globbing

# input NAME: the value of INPUT_NAME, empty when it is unset.
input() {
    printenv "INPUT_$1" 2>/dev/null || true
}

# words NAME: the value of INPUT_NAME split at commas and white space, one word per line.
words() {
    input "$1" | tr ',' '\n' | tr -s ' \t\r' '\n\n\n'
}

set -- run

value=$(input CSMS-URL)
[ -z "$value" ] || set -- "$@" --csms-url "$value"
value=$(input CP-ID)
[ -z "$value" ] || set -- "$@" --cp-id "$value"
value=$(input OCPP)
[ -z "$value" ] || set -- "$@" --ocpp "$value"
value=$(input SIMULATOR)
[ -z "$value" ] || set -- "$@" --simulator "$value"
value=$(input PROFILE)
[ -z "$value" ] || set -- "$@" --profile "$value"
value=$(input SECURITY-PROFILE)
[ -z "$value" ] || set -- "$@" --security-profile "$value"

for word in $(words SELECT); do
    set -- "$@" --select "$word"
done
for word in $(words TAG); do
    set -- "$@" --tag "$word"
done

case $(input LENIENT | tr 'A-Z' 'a-z') in
true) set -- "$@" --lenient ;;
esac

value=$(input JUNIT)
if [ -n "$value" ]; then
    mkdir -p "$(dirname "$value")"
    set -- "$@" --junit "$value"
fi
value=$(input HTML)
if [ -n "$value" ]; then
    mkdir -p "$(dirname "$value")"
    set -- "$@" --html "$value"
fi

exec ocpp-test "$@"
