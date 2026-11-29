"""Acceptance specs for OCPP 2.0.1 (the same run behaviour as 1.6, on the 2.0.1 scenarios)."""

from __future__ import annotations

from checks import (
    check_all_core_pass,
    check_failing_hook,
    check_invalid_payload,
    check_minimal_profile,
    check_unknown_action_wrong_code,
    check_unsolicited_call,
)

V = "v201"


def test_all_core_scenarios_pass_against_correct_csms(run):
    check_all_core_pass(run, V)


def test_minimal_profile_runs_wire_only_scenarios(run):
    check_minimal_profile(run, V)


def test_unknown_action_wrong_code_fails(run):
    check_unknown_action_wrong_code(run, V)


def test_invalid_payload_fails_strict_warns_lenient(run):
    check_invalid_payload(run, V)


def test_unsolicited_csms_call_does_not_break_matching(run):
    check_unsolicited_call(run, V)


def test_failing_hook_fails_scenario(run):
    check_failing_hook(run, V)
