#!/bin/sh
# Trigger hook that always fails, to check that a failing hook fails the scenario.
echo "csms admin api unreachable" >&2
exit 3
