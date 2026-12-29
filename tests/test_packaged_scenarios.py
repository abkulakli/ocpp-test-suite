"""The scenarios shipped inside the package: they load, stay unique and cite known refs."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner
from fake_adapter import FakeAdapter

from ocpp_test_suite import adapters
from ocpp_test_suite.cli import main
from ocpp_test_suite.loader import FRAGMENTS_DIR, load_scenarios
from ocpp_test_suite.model import Await, Capture, Send, SendRaw, SetReply, Sleep, Trigger
from ocpp_test_suite.profile import Profile
from ocpp_test_suite.runner import packaged_root
from ocpp_test_suite.schemas import known_actions

REPO = Path(__file__).resolve().parents[1]

V16_IDS = {
    "v16.reservation.reservation_expired",
    "v16.reservation.reservation_whole_station",
    "v16.reservation.reservation_cancelled",
    "v16.reservation.reservation_cancel_refused",
    "v16.reservation.reservation_parent_token",
    "v16.smart_charging.default_profile",
    "v16.smart_charging.transaction_profile",
    "v16.smart_charging.remote_start_with_profile",
    "v16.smart_charging.clear_profile",
    "v16.configuration.read_all_settings",
    "v16.configuration.read_one_setting",
    "v16.configuration.setting_not_supported",
    "v16.configuration.setting_refused",
    "v16.connection.reconnect_reboot",
    "v16.core.authorize_blocked",
    "v16.core.authorize_expired",
    "v16.core.authorize_invalid",
    "v16.core.authorize_valid",
    "v16.core.boot_accepted",
    "v16.core.cable_pulled_on_ev_side",
    "v16.core.change_availability",
    "v16.core.change_configuration",
    "v16.core.clear_cache",
    "v16.core.data_transfer_from_csms",
    "v16.core.data_transfer_unknown_vendor",
    "v16.core.diagnostics_status_notification",
    "v16.core.firmware_status_notification",
    "v16.core.get_composite_schedule",
    "v16.core.get_configuration",
    "v16.core.get_diagnostics",
    "v16.core.get_local_list_version",
    "v16.core.heartbeat",
    "v16.core.lock_failure",
    "v16.core.meter_values_outside_transaction",
    "v16.core.remote_start",
    "v16.core.remote_stop",
    "v16.core.reserve_now",
    "v16.core.reset_hard",
    "v16.core.reset_soft",
    "v16.core.session_plug_first",
    "v16.core.session_token_first",
    "v16.core.start_transaction_blocked_tag",
    "v16.core.start_transaction_invalid_tag",
    "v16.core.status_notification",
    "v16.core.status_notification_cycle",
    "v16.core.status_notification_fault",
    "v16.core.stop_transaction_minimal",
    "v16.core.token_then_no_plug",
    "v16.core.transaction_full",
    "v16.core.unlock_connector",
    "v16.diagnostics.diagnostics_failed",
    "v16.firmware.firmware_download_failed",
    "v16.firmware.firmware_install_failed",
    "v16.firmware.firmware_installed",
    "v16.local_list.list_version_unsupported",
    "v16.local_list.local_list_differential",
    "v16.local_list.local_list_failed",
    "v16.local_list.local_list_full",
    "v16.local_list.local_list_unsupported",
    "v16.offline.offline_start_known",
    "v16.offline.offline_start_unknown",
    "v16.offline.offline_whole_session",
    "v16.offline.power_loss_stop",
    "v16.remote.remote_start_no_plug",
    "v16.remote.remote_start_plugged",
    "v16.remote.remote_start_refused",
    "v16.remote.remote_start_unplugged",
    "v16.remote.remote_stop_refused",
    "v16.remote_trigger.trigger_all",
    "v16.remote_trigger.trigger_heartbeat",
    "v16.remote_trigger.trigger_refused",
    "v16.remote_trigger.trigger_status_notification",
    "v16.reservation.reservation_faulted",
    "v16.reservation.reservation_occupied",
    "v16.reservation.reservation_refused",
    "v16.reservation.reservation_unavailable",
    "v16.reservation.reservation_used",
    "v16.rpc.malformed_frame",
    "v16.rpc.unknown_action",
    "v16.rpc.unknown_message_type",
    "v16.rpc.unsolicited_call_result",
    "v16.unlock.unlock_during_session",
    "v16.unlock.unlock_failed",
    "v16.unlock.unlock_idle_not_supported",
    "v16.unlock.unlock_unknown_connector",
    "v16.security.install_manufacturer_root",
    "v16.security.install_central_root",
    "v16.security.delete_certificate",
    "v16.security.central_certificate_refused",
    "v16.security.security_log",
    "v16.security.signed_firmware",
    "v16.security.signed_firmware_bad_signature",
}

#: The hook names the profile documents for OCPP 1.6 (keys of ``hooks:`` in ocpp-test.yaml).
V16_HOOKS = {
    "remote_start",
    "remote_stop",
    "reset_soft",
    "reset_hard",
    "get_configuration",
    "change_configuration",
    "trigger_status_notification",
    "change_availability_inoperative",
    "change_availability_operative",
    "clear_cache",
    "unlock_connector",
    "data_transfer",
    "get_local_list_version",
    "trigger_heartbeat",
    "reserve_now",
    "get_composite_schedule",
    "get_diagnostics",
    "get_configuration_all",
    "get_configuration_key",
    "unlock_unknown_connector",
    "send_local_list_full",
    "send_local_list_differential",
    "update_firmware",
    "trigger_meter_values",
    "trigger_diagnostics_status",
    "trigger_firmware_status",
    "reserve_now_short",
    "reserve_now_station",
    "reserve_now_parent",
    "cancel_reservation",
    "set_default_profile",
    "set_transaction_profile",
    "remote_start_with_profile",
    "clear_charging_profile",
    "install_manufacturer_root",
    "install_central_root",
    "get_installed_certificates",
    "delete_certificate",
    "get_security_log",
    "signed_update_firmware",
}

ID_TOKENS = ("valid", "invalid", "expired", "blocked", "sibling")
PROFILE_KEYS = {f"id_token.{name}" for name in ID_TOKENS} | {f"hooks.{name}" for name in V16_HOOKS}

REF = re.compile(r"^(1\.6|1\.6J|1\.6S):\d+(\.\d+)*$")
FORBIDDEN_WORDS = re.compile(r"certified|complian|official|simitnow", re.IGNORECASE)


@pytest.fixture(scope="module")
def v16():
    return load_scenarios(packaged_root(), "v16")


def covered_refs() -> set[str]:
    doc = yaml.safe_load((REPO / "coverage" / "v16.yaml").read_text(encoding="utf-8"))
    return set(doc["requirements"])


def test_the_packaged_v16_scenarios_are_exactly_the_documented_ones(v16):
    ids = [s.id for s in v16]
    assert len(ids) == len(set(ids)) == 92
    assert set(ids) == V16_IDS


def test_each_id_matches_the_file_path(v16):
    root = packaged_root() / "v16"
    for s in v16:
        relative = s.source.relative_to(root).with_suffix("")
        assert s.id == "v16." + ".".join(relative.parts), s.source


def test_every_cited_ref_is_in_the_coverage_file(v16):
    covered = covered_refs()
    cited = {ref for s in v16 for ref in s.spec_refs}
    assert cited, "no scenario cites a requirement"
    assert cited <= covered, sorted(cited - covered)


def test_refs_have_the_edition_and_section_form(v16):
    for s in v16:
        for ref in s.spec_refs:
            assert REF.match(ref), (s.id, ref)


def test_the_ref_form_accepts_the_security_extension():
    assert REF.match("1.6S:4.1")
    assert not REF.match("1.6X:4.1")


def test_the_optional_token_names_are_documented_requirements():
    names = ("expired", "blocked", "sibling")
    with_them = Profile(id_tokens={name: f"TOKEN-{name}" for name in names})
    without_them = Profile(id_tokens={"valid": "A", "invalid": "B"})
    doc = (REPO / "docs" / "profile.md").read_text(encoding="utf-8")
    for name in names:
        assert f"id_token.{name}" in PROFILE_KEYS
        assert with_them.has(f"id_token.{name}"), name
        assert not without_them.has(f"id_token.{name}"), name
        assert f"`id_tokens.{name}`" in doc, name


#: The OCPP 1.6 hooks a profile could name before the newer batches. Frozen on purpose: it stands
#: for a user's existing profile, so do not add to it when ``V16_HOOKS`` grows.
HOOKS_BEFORE_NEW_BATCHES = (
    "remote_start",
    "remote_stop",
    "reset_soft",
    "reset_hard",
    "get_configuration",
    "change_configuration",
    "trigger_status_notification",
    "change_availability_inoperative",
    "change_availability_operative",
    "clear_cache",
    "unlock_connector",
    "data_transfer",
    "get_local_list_version",
    "trigger_heartbeat",
    "reserve_now",
    "get_composite_schedule",
    "get_diagnostics",
)


def test_a_profile_without_a_newer_hook_skips_its_scenario_and_exits_0(tmp_path, monkeypatch):
    """A profile written for today's hooks keeps working when a scenario needs another one."""
    scenario = tmp_path / "mine" / "v16" / "reservation" / "cancel.yaml"
    scenario.parent.mkdir(parents=True)
    scenario.write_text(
        "id: v16.reservation.cancel\n"
        "title: A title\n"
        'ocpp: "1.6"\n'
        'spec_refs: ["1.6:5.2"]\n'
        "summary: One sentence.\n"
        "requires: [hooks.cancel_reservation]\n"
        "steps:\n"
        "  - trigger: cancel_reservation\n",
        encoding="utf-8",
    )
    profile = tmp_path / "ocpp-test.yaml"
    profile.write_text(yaml.safe_dump({"hooks": dict.fromkeys(HOOKS_BEFORE_NEW_BATCHES, "true")}))
    monkeypatch.setattr(adapters, "load_adapter", lambda name: FakeAdapter())
    result = CliRunner().invoke(
        main,
        [
            "run", "--csms-url", "wss://csms.example.test/ocpp", "--cp-id", "CP1",
            "--ocpp", "1.6", "--simulator", "fake", "--no-color",
            "--profile", str(profile),
            "--scenarios-dir", str(tmp_path / "mine"),
            "--select", "v16.reservation.cancel",
        ],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert "SKIP  v16.reservation.cancel" in result.output
    assert "Skipped scenarios need: hooks.cancel_reservation\n" in result.output


def test_requires_and_hooks_use_documented_names(v16):
    for s in v16:
        assert set(s.requires) <= PROFILE_KEYS, (s.id, s.requires)
        for step in s.steps:
            if isinstance(step, Trigger):
                assert step.hook in V16_HOOKS, (s.id, step.hook)
                assert f"hooks.{step.hook}" in s.requires, (s.id, step.hook)


def test_a_scenario_whose_hook_is_given_the_valid_token_requires_it(v16):
    by_id = {s.id: s for s in v16}
    scenario = by_id["v16.smart_charging.remote_start_with_profile"]
    assert "id_token.valid" in scenario.requires


def test_every_documented_v16_hook_is_used(v16):
    used = {step.hook for s in v16 for step in s.steps if isinstance(step, Trigger)}
    assert used == V16_HOOKS


def test_every_hook_scenario_sets_a_reply_triggers_then_awaits(v16):
    for s in v16:
        kinds = [type(step) for step in s.steps]
        if Trigger not in kinds:
            continue
        index = kinds.index(Trigger)
        assert SetReply in kinds[:index], f"{s.id}: set_reply must come before the trigger"
        assert Await in kinds[index + 1 :], f"{s.id}: the trigger must be followed by an await"


def test_actions_are_known_ocpp_16_actions_except_the_deliberate_unknown_one(v16):
    known = known_actions("1.6")
    for s in v16:
        for step in s.steps:
            if isinstance(step, Send | SetReply | Await):
                assert step.action in known, (s.id, step.action)


def test_summaries_are_one_sentence_and_free_of_forbidden_words(v16):
    for s in v16:
        assert s.summary.strip().count(". ") == 0, (s.id, s.summary)
        assert not FORBIDDEN_WORDS.search(f"{s.title} {s.summary}"), s.id


def test_negative_rpc_scenarios_use_raw_frames(v16):
    by_id = {s.id: s for s in v16}
    for name in (
        "unknown_action",
        "malformed_frame",
        "unknown_message_type",
        "unsolicited_call_result",
    ):
        steps = by_id[f"v16.rpc.{name}"].steps
        assert any(isinstance(step, SendRaw) for step in steps), name


def test_the_boot_fragment_exists_and_is_not_a_scenario(v16):
    fragment = packaged_root() / "v16" / FRAGMENTS_DIR / "boot.yaml"
    assert fragment.is_file()
    assert all(FRAGMENTS_DIR not in s.source.parts for s in v16)


def test_malformed_frame_accepts_only_payload_error_codes(v16):
    scenario = next(s for s in v16 if s.id == "v16.rpc.malformed_frame")
    raw = next(step for step in scenario.steps if isinstance(step, SendRaw))
    accepted = set(raw.expect.call_error)
    assert {"FormationViolation", "FormatViolation", "ProtocolError", "GenericError"} <= accepted
    assert not accepted & {"NotImplemented", "NotSupported", "InternalError", "SecurityError"}


def test_unknown_action_accepts_only_not_implemented(v16):
    scenario = next(s for s in v16 if s.id == "v16.rpc.unknown_action")
    raw = next(step for step in scenario.steps if isinstance(step, SendRaw))
    assert raw.expect.call_error == ("NotImplemented",)
    assert raw.expect.close_is_warn and not raw.expect.no_answer_is_warn


def test_remote_start_does_not_pin_the_identifier(v16):
    scenario = next(s for s in v16 if s.id == "v16.core.remote_start")
    await_step = next(step for step in scenario.steps if isinstance(step, Await))
    assert await_step.match is None


# --- OCPP 2.0.1 ------------------------------------------------------------------------

#: One scenario per way a transaction starts, stops or is interrupted.
V201_TRANSACTION_FLOWS = [
    "v201.transactions.start_authorized",
    "v201.transactions.start_data_signed",
    "v201.transactions.start_power_path_closed",
    "v201.transactions.start_energy_transfer",
    "v201.transactions.start_parking_bay",
    "v201.transactions.token_before_cable",
    "v201.transactions.stop_power_path_opened",
    "v201.transactions.stop_energy_ended",
    "v201.transactions.stop_unplugged_at_station",
    "v201.transactions.stop_unplugged_at_ev",
    "v201.transactions.stop_token_refused",
    "v201.transactions.stop_deauthorized_on_unplug",
    "v201.transactions.stop_parking_bay_left",
    "v201.transactions.stop_ev_suspended",
    "v201.transactions.unplug_and_resume",
    "v201.transactions.ev_not_ready",
    "v201.transactions.stop_connect_timeout",
    "v201.transactions.sequence_restarts",
]

#: Authorization by token status and group, meter values and the rest that need no hook.
V201_WIRE_BATCH = [
    "v201.authorization.authorize_blocked",
    "v201.authorization.authorize_expired",
    "v201.authorization.start_without_authorize",
    "v201.authorization.group_token_stops",
    "v201.authorization.master_stops_one",
    "v201.authorization.master_stops_all",
    "v201.metering.clock_during_transaction",
    "v201.metering.clock_at_end",
    "v201.metering.clock_signed",
    "v201.metering.sampled_at_start",
    "v201.metering.sampled_evse_unknown",
    "v201.metering.sampled_signed",
    "v201.availability.lock_failure",
    "v201.rpc.custom_data",
]

V201_HOOK_BATCH = [
    "v201.authorization.clear_cache_refused",
    "v201.availability.evse_busy",
    "v201.diagnostics.log_refused",
    "v201.diagnostics.log_replaced",
    "v201.provisioning.reset_waits_for_transaction",
    "v201.remote_control.request_start_authorize",
    "v201.remote_control.request_start_no_plug",
    "v201.remote_control.request_start_unplugged",
    "v201.remote_control.trigger_not_implemented",
    "v201.remote_control.trigger_status_occupied",
]

#: Settings, reports, resets of one EVSE, network profiles and the security log.
V201_SETTINGS_BATCH = [
    "v201.provisioning.get_variables_many",
    "v201.provisioning.set_variables_many",
    "v201.provisioning.report_configuration",
    "v201.provisioning.report_full",
    "v201.provisioning.report_summary",
    "v201.provisioning.reset_evse",
    "v201.provisioning.reset_evse_waits",
    "v201.provisioning.reset_evse_immediate",
    "v201.provisioning.network_profile",
    "v201.provisioning.network_profile_failed",
    "v201.diagnostics.security_log",
]

#: Triggered messages, availability of a connector and the station, and transaction status.
V201_STATUS_BATCH = [
    "v201.remote_control.trigger_meter_values",
    "v201.remote_control.trigger_meter_values_all",
    "v201.remote_control.trigger_transaction_event",
    "v201.remote_control.trigger_transaction_event_all",
    "v201.remote_control.trigger_log_status",
    "v201.remote_control.trigger_firmware_status",
    "v201.availability.connector_cycle",
    "v201.availability.station_cycle",
    "v201.availability.connector_busy",
    "v201.availability.station_busy",
    "v201.transactions.status_ongoing_queued",
    "v201.transactions.status_ongoing",
    "v201.transactions.status_ended_queued",
    "v201.transactions.status_station_queued",
    "v201.transactions.status_station",
]

#: Firmware updates.
V201_FIRMWARE_BATCH = [
    "v201.firmware.installed",
    "v201.firmware.install_scheduled",
    "v201.firmware.download_scheduled",
    "v201.firmware.certificate_revoked",
    "v201.firmware.certificate_invalid",
    "v201.firmware.signature_invalid",
    "v201.firmware.download_failed",
    "v201.firmware.verification_failed",
    "v201.firmware.installation_failed",
    "v201.firmware.replaced",
    "v201.firmware.not_replaced",
    "v201.firmware.waits_for_transaction",
    "v201.firmware.published",
    "v201.firmware.publish_checksum_invalid",
    "v201.firmware.publish_failed",
    "v201.firmware.publish_download_failed",
    "v201.firmware.unpublished",
    "v201.firmware.unpublish_refused",
]

V201_CUSTOMER_BATCH = [
    "v201.certificates.install_csms_root",
    "v201.certificates.install_manufacturer_root",
    "v201.certificates.install_failed",
    "v201.certificates.list_csms_root",
    "v201.certificates.list_manufacturer_root",
    "v201.certificates.list_two_types",
    "v201.certificates.list_all",
    "v201.certificates.list_none_found",
    "v201.certificates.delete",
    "v201.certificates.delete_failed",
    "v201.customer_data.reported",
    "v201.customer_data.nothing_to_report",
    "v201.customer_data.refused",
    "v201.customer_data.cleared_and_reported",
    "v201.customer_data.nothing_to_clear",
    "v201.customer_data.cleared_silently",
    "v201.customer_data.by_identifier",
    "v201.customer_data.by_certificate",
    "v201.certificates.install_v2g_root",
    "v201.certificates.install_mo_root",
    "v201.certificates.list_v2g_root",
    "v201.certificates.list_v2g_chain",
    "v201.certificates.list_mo_root",
    "v201.authorization.contract_refused",
]

V201_LOCAL_LIST_BATCH = [
    "v201.authorization.local_list_full",
    "v201.authorization.local_list_update",
    "v201.authorization.local_list_remove",
    "v201.authorization.local_list_emptied",
    "v201.authorization.local_list_group",
    "v201.authorization.local_list_blocked",
]

V201_RESERVATION_BATCH = [
    "v201.reservation.used",
    "v201.reservation.expired",
    "v201.reservation.any_evse",
    "v201.reservation.connector_type",
    "v201.reservation.cancelled",
    "v201.reservation.used_by_group",
    "v201.reservation.removed_on_fault",
    "v201.reservation.refused",
]

V201_CHARGING_PROFILE_BATCH = [
    "v201.smart_charging.default_profile",
    "v201.smart_charging.default_profile_all",
    "v201.smart_charging.station_maximum",
    "v201.smart_charging.recurring_profile",
    "v201.smart_charging.transaction_profile",
    "v201.smart_charging.profile_refused",
    "v201.smart_charging.profile_replaced",
    "v201.smart_charging.cleared_by_id",
    "v201.smart_charging.cleared_by_criteria",
    "v201.smart_charging.nothing_to_clear",
]

#: Reading profiles back, a remote start with a profile, composite schedules, external limits and
#: schedules agreed with the vehicle.
V201_SCHEDULE_BATCH = [
    "v201.smart_charging.profiles_of_station",
    "v201.smart_charging.profiles_of_evse",
    "v201.smart_charging.profiles_of_evse_level",
    "v201.smart_charging.profiles_by_id",
    "v201.smart_charging.profiles_by_source",
    "v201.smart_charging.start_with_profile",
    "v201.smart_charging.composite_schedule",
    "v201.smart_charging.composite_schedule_station",
    "v201.smart_charging.external_limit",
    "v201.smart_charging.external_limit_transaction",
    "v201.smart_charging.external_limit_reported",
    "v201.smart_charging.ev_schedule",
    "v201.smart_charging.ev_schedule_over_limit",
    "v201.smart_charging.ev_renegotiates",
    "v201.smart_charging.csms_renegotiates",
    "v201.smart_charging.csms_renegotiates_needs",
]

#: Monitoring: reports, settings and events, and the custom report.
V201_MONITORING_BATCH = [
    "v201.monitoring.report_all",
    "v201.monitoring.report_by_criteria",
    "v201.monitoring.report_by_variable",
    "v201.monitoring.report_by_both",
    "v201.provisioning.report_custom",
    "v201.monitoring.base",
    "v201.monitoring.set_one",
    "v201.monitoring.set_many",
    "v201.monitoring.level",
    "v201.monitoring.level_refused",
    "v201.monitoring.clear_refused",
    "v201.monitoring.clear_error",
    "v201.monitoring.periodic",
    "v201.monitoring.alert_without_value",
    "v201.monitoring.alert_cleared_after_reboot",
]

V201_DISPLAY_BATCH = [
    "v201.display.message_set",
    "v201.display.message_for_state",
    "v201.display.message_for_transaction",
    "v201.display.transaction_unknown",
    "v201.display.message_replaced",
    "v201.display.message_scheduled",
    "v201.display.message_scheduled_transaction",
    "v201.display.message_refused",
    "v201.display.list_all",
    "v201.display.list_none",
    "v201.display.list_by_id",
    "v201.display.list_by_priority",
    "v201.display.list_by_state",
    "v201.display.list_no_match",
    "v201.display.message_cleared",
    "v201.display.clear_unknown",
    "v201.cost.running_total",
    "v201.cost.final_total",
]

V201_IDS = {
    *V201_DISPLAY_BATCH,
    *V201_MONITORING_BATCH,
    *V201_SCHEDULE_BATCH,
    *V201_CHARGING_PROFILE_BATCH,
    *V201_LOCAL_LIST_BATCH,
    *V201_RESERVATION_BATCH,
    *V201_CUSTOMER_BATCH,
    *V201_FIRMWARE_BATCH,
    *V201_STATUS_BATCH,
    *V201_SETTINGS_BATCH,
    *V201_TRANSACTION_FLOWS,
    *V201_WIRE_BATCH,
    *V201_HOOK_BATCH,
    "v201.authorization.authorize_invalid",
    "v201.authorization.authorize_valid",
    "v201.authorization.clear_cache",
    "v201.authorization.get_local_list_version",
    "v201.availability.heartbeat",
    "v201.availability.meter_values_outside_transaction",
    "v201.availability.status_notification",
    "v201.availability.status_notification_cycle",
    "v201.connection.reconnect_reboot",
    "v201.diagnostics.firmware_status_notification",
    "v201.diagnostics.get_log",
    "v201.diagnostics.log_status_notification",
    "v201.provisioning.boot_accepted",
    "v201.provisioning.change_availability",
    "v201.provisioning.data_transfer_from_csms",
    "v201.provisioning.data_transfer_unknown_vendor",
    "v201.provisioning.get_base_report",
    "v201.provisioning.get_composite_schedule",
    "v201.provisioning.get_variables",
    "v201.provisioning.reset_on_idle",
    "v201.provisioning.reset_with_transaction",
    "v201.provisioning.set_variables",
    "v201.remote_control.request_start",
    "v201.remote_control.request_stop",
    "v201.remote_control.trigger_heartbeat",
    "v201.remote_control.trigger_status_notification",
    "v201.remote_control.unlock_connector",
    "v201.rpc.malformed_frame",
    "v201.rpc.unknown_action",
    "v201.rpc.unknown_message_type",
    "v201.rpc.unsolicited_call_result",
    "v201.security.security_event_notification",
    "v201.transactions.transaction_full",
    "v201.transactions.transaction_invalid_token",
    "v201.transactions.transaction_meter_values",
}

#: The hook names the profile documents for OCPP 2.0.1 and 2.1.
V201_HOOKS = {
    "request_start",
    "request_stop",
    "reset_on_idle",
    "reset_with_transaction",
    "get_variables",
    "set_variables",
    "trigger_status_notification",
    "change_availability_inoperative",
    "change_availability_operative",
    "clear_cache",
    "unlock_connector",
    "data_transfer",
    "get_local_list_version",
    "trigger_heartbeat",
    "get_base_report",
    "get_composite_schedule",
    "get_log",
    "get_variables_many",
    "set_variables_many",
    "get_report_configuration",
    "get_report_full",
    "reset_evse_on_idle",
    "reset_evse_immediate",
    "set_network_profile",
    "get_security_log",
    "trigger_meter_values",
    "trigger_meter_values_all",
    "trigger_transaction_event",
    "trigger_transaction_event_all",
    "trigger_log_status",
    "trigger_firmware_status",
    "change_connector_inoperative",
    "change_connector_operative",
    "change_station_inoperative",
    "change_station_operative",
    "get_transaction_status",
    "get_transaction_status_all",
    "update_firmware",
    "update_firmware_install_later",
    "update_firmware_download_later",
    "install_csms_root",
    "install_manufacturer_root",
    "list_csms_root",
    "list_manufacturer_root",
    "list_two_certificate_types",
    "list_all_certificates",
    "delete_certificate",
    "report_customer",
    "clear_customer",
    "clear_and_report_customer",
    "clear_and_report_customer_id",
    "clear_and_report_customer_certificate",
    "install_v2g_root",
    "install_mo_root",
    "list_v2g_root",
    "list_v2g_chain",
    "list_mo_root",
    "send_local_list_full",
    "send_local_list_differential",
    "send_local_list_remove",
    "send_local_list_empty",
    "send_local_list_group",
    "send_local_list_blocked",
    "reserve_now",
    "reserve_now_short",
    "reserve_now_station",
    "reserve_now_connector_type",
    "reserve_now_parent",
    "cancel_reservation",
    "set_default_profile",
    "set_default_profile_all",
    "set_station_max_profile",
    "set_recurring_profile",
    "set_transaction_profile",
    "replace_default_profile",
    "clear_charging_profile",
    "clear_charging_profile_criteria",
    "get_charging_profiles_station",
    "get_charging_profiles_evse",
    "get_charging_profiles_evse_level",
    "get_charging_profiles_by_id",
    "get_charging_profiles_by_source",
    "request_start_with_profile",
    "get_composite_schedule_station",
    "get_monitoring_report_all",
    "get_monitoring_report_criteria",
    "get_monitoring_report_variable",
    "get_monitoring_report_both",
    "get_report_custom",
    "set_monitoring_base",
    "set_variable_monitoring",
    "set_variable_monitoring_many",
    "set_monitoring_level",
    "clear_variable_monitoring",
    "set_variable_monitoring_periodic",
    "publish_firmware",
    "unpublish_firmware",
    "set_display_message",
    "set_display_message_state",
    "set_display_message_transaction",
    "set_display_message_scheduled",
    "set_display_message_scheduled_transaction",
    "get_display_messages_all",
    "get_display_messages_by_id",
    "get_display_messages_by_priority",
    "get_display_messages_by_state",
    "clear_display_message",
    "cost_updated",
}

#: The token names docs/profile.md gives a meaning in OCPP 2.0.1.
ID_TOKENS_V201 = ("valid", "invalid", "expired", "blocked", "sibling", "master")
#: The hook names only the OCPP 2.1 scenarios use.
V21_ONLY_HOOKS = {
    "set_network_variables",
    "reset_and_resume",
    "trigger_custom",
    "get_data_collector_log",
    "set_default_tariff",
    "clear_tariffs",
    "change_transaction_tariff",
    "notify_web_payment",
    "set_variable_monitoring_target_delta",
    "set_variable_monitoring_stream",
    "get_periodic_event_streams",
    "set_display_message_languages",
    "set_v2x_central_push",
    "set_v2x_external_setpoint",
    "set_v2x_external_limit",
    "set_v2x_idle",
    "set_v2x_load_balancing",
    "set_v2x_central_schedule",
    "set_v2x_central_frequency",
    "set_v2x_frequency",
    "update_dynamic_schedule",
    "afrr_signal",
    "set_der_control",
    "get_der_control",
    "clear_der_control",
    "request_battery_swap",
    "set_profile_offline_duration",
    "set_profile_limit_at_soc",
    "set_profile_randomized_delay",
    "set_priority_profile",
    "use_priority_charging",
    "install_oem_root",
}
#: The profile keys only the OCPP 2.1 scenarios require.
V21_ONLY_PROFILE_KEYS = {f"hooks.{n}" for n in V21_ONLY_HOOKS} | {
    "id_token.no_credit",
    "features.payment_terminal",
    "features.der_control",
    "features.battery_swap",
}
PROFILE_KEYS_V201 = (
    {f"id_token.{name}" for name in ID_TOKENS_V201}
    | {f"hooks.{n}" for n in V201_HOOKS}
    | {"second_evse_id", "features.contract_tokens", "features.external_limits"}
    | {"features.ev_schedules", "features.total_cost"}
)

#: Scenarios whose broken-CSMS rows are written for 2.0.1 alone. Most are one file for both
#: versions; the few with a file of their own in v21/ have 2.1 rows written next to the others.
PROVED_BY_2_0_1_ROWS: set[str] = {
    *V201_DISPLAY_BATCH,
    *V201_MONITORING_BATCH,
    *V201_TRANSACTION_FLOWS,
    *V201_WIRE_BATCH,
    *V201_HOOK_BATCH,
    *V201_SETTINGS_BATCH,
    *V201_STATUS_BATCH,
    *V201_FIRMWARE_BATCH,
    *V201_CUSTOMER_BATCH,
    *V201_LOCAL_LIST_BATCH,
    *V201_RESERVATION_BATCH,
    *V201_CHARGING_PROFILE_BATCH,
    *V201_SCHEDULE_BATCH,
}


def test_the_2_0_1_profile_keys_are_documented_and_can_be_set():
    full = Profile(id_tokens={n: f"TOKEN-{n}" for n in ID_TOKENS_V201}, second_evse_id=2)
    empty = Profile()
    doc = (REPO / "docs" / "profile.md").read_text(encoding="utf-8")
    example = (REPO / "examples" / "ocpp-test.yaml").read_text(encoding="utf-8")
    for name in ID_TOKENS_V201:
        assert full.has(f"id_token.{name}") and not empty.has(f"id_token.{name}"), name
        assert f"`id_tokens.{name}`" in doc and f"{name}: " in example, name
    assert full.has("second_evse_id") and not empty.has("second_evse_id")
    assert "`second_evse_id`" in doc and "second_evse_id:" in example


def test_optional_token_scenarios_are_skipped_with_only_the_two_main_tokens(tmp_path, monkeypatch):
    needs = {
        "authorize_blocked": "id_token.blocked",
        "authorize_expired": "id_token.expired",
        "group_token_stops": "id_token.sibling",
        "master_stops_one": "id_token.master",
        "master_stops_all": "id_token.sibling, id_token.master, second_evse_id",
        "start_without_authorize": "id_token.blocked",
    }
    profile = tmp_path / "ocpp-test.yaml"
    profile.write_text(yaml.safe_dump({"id_tokens": {"valid": "A", "invalid": "B"}}))
    monkeypatch.setattr(adapters, "load_adapter", lambda name: FakeAdapter())
    selects = [arg for name in needs for arg in ("--select", f"v201.authorization.{name}")]
    result = CliRunner().invoke(
        main,
        [
            "run", "--csms-url", "wss://csms.example.test/ocpp", "--cp-id", "CP1",
            "--ocpp", "2.0.1", "--simulator", "fake", "--no-color",
            "--profile", str(profile), *selects,
        ],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert "0 passed, 0 failed, 0 warnings, 6 skipped" in result.output
    for name, keys in needs.items():
        line = f"SKIP  v201.authorization.{name}: needs {keys} in ocpp-test.yaml"
        assert line in result.output


def test_a_scenario_that_needs_a_second_evse_is_skipped_without_one(tmp_path, monkeypatch):
    scenario = tmp_path / "mine" / "v201" / "availability" / "second.yaml"
    scenario.parent.mkdir(parents=True)
    scenario.write_text(
        "id: v201.availability.second\n"
        "title: A title\n"
        'ocpp: "2.0.1"\n'
        'spec_refs: ["G01"]\n'
        "summary: One sentence.\n"
        "requires: [second_evse_id]\n"
        "steps:\n"
        "  - send: Heartbeat\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(adapters, "load_adapter", lambda name: FakeAdapter())
    result = CliRunner().invoke(
        main,
        [
            "run", "--csms-url", "wss://csms.example.test/ocpp", "--cp-id", "CP1",
            "--ocpp", "2.0.1", "--simulator", "fake", "--no-color",
            "--scenarios-dir", str(tmp_path / "mine"),
            "--select", "v201.availability.second",
        ],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert "SKIP  v201.availability.second" in result.output
    assert "Skipped scenarios need: second_evse_id\n" in result.output


#: A use case id (``B01``), one of its requirements (``B01.FR.01``) or a requirement of the
#: generic section (``FR.03``).
#: or a section of the OCPP-J 2.0.1 guide (``OCPP-J:4.2.3``).
REF_V201 = re.compile(r"^([A-Z]\d{2}(\.FR\.\d{2,3})?|FR\.\d{2,3}|OCPP-J:\d+(\.\d+)*)$")

WIRE_ONLY_V201 = {
    "boot_accepted",
    "heartbeat",
    "status_notification",
    "unknown_action",
    "malformed_frame",
    "reconnect_reboot",
    "status_notification_cycle",
    "meter_values_outside_transaction",
    "data_transfer_unknown_vendor",
    "security_event_notification",
    "log_status_notification",
    "firmware_status_notification",
    "unsolicited_call_result",
    "unknown_message_type",
    "sampled_at_start",
    "lock_failure",
    "custom_data",
    "alert_without_value",
    "alert_cleared_after_reboot",
}


@pytest.fixture(scope="module")
def v201():
    return load_scenarios(packaged_root(), "v201")


def by_id(scenarios, scenario_id):
    return next(s for s in scenarios if s.id == scenario_id)


def first_step(scenario, kind, action=None):
    """The first step of a kind (and, when given, of an action) in a scenario."""
    return next(
        s
        for s in scenario.steps
        if isinstance(s, kind) and (action is None or getattr(s, "action", None) == action)
    )


def covered_refs_v201() -> set[str]:
    doc = yaml.safe_load((REPO / "coverage" / "v201.yaml").read_text(encoding="utf-8"))
    return set(doc["requirements"])


def test_the_packaged_v201_scenarios_are_exactly_the_documented_ones(v201):
    ids = [s.id for s in v201]
    assert len(ids) == len(set(ids)) == 218
    assert set(ids) == V201_IDS
    assert all(s.ocpp == "2.0.1" for s in v201)


def test_v201_each_id_matches_the_file_path(v201):
    root = packaged_root() / "v201"
    for s in v201:
        relative = s.source.relative_to(root).with_suffix("")
        assert s.id == "v201." + ".".join(relative.parts), s.source


def test_v201_every_cited_ref_is_in_the_coverage_file(v201):
    cited = {ref for s in v201 for ref in s.spec_refs}
    assert cited, "no scenario cites a requirement"
    assert cited <= covered_refs_v201(), sorted(cited - covered_refs_v201())


def test_v201_refs_have_the_use_case_form(v201):
    for s in v201:
        for ref in s.spec_refs:
            assert REF_V201.match(ref), (s.id, ref)
        # A scenario about the RPC framing alone may cite only the OCPP-J sections it checks.
        framing_only = s.id.startswith("v201.rpc.") and all(
            ref.startswith("OCPP-J:") for ref in s.spec_refs
        )
        assert framing_only or any(
            re.fullmatch(r"[A-Z]\d{2}|FR\.\d{2,3}", ref) for ref in s.spec_refs
        ), s.id


def test_v201_requires_and_hooks_use_documented_names(v201):
    for s in v201:
        assert set(s.requires) <= PROFILE_KEYS_V201, (s.id, s.requires)
        for step in s.steps:
            if isinstance(step, Trigger):
                assert step.hook in V201_HOOKS, (s.id, step.hook)
                assert f"hooks.{step.hook}" in s.requires, (s.id, step.hook)


def test_every_documented_v201_hook_is_used(v201):
    used = {step.hook for s in v201 for step in s.steps if isinstance(step, Trigger)}
    assert used == V201_HOOKS


#: The hooks that have the CSMS set a charging profile.
PROFILE_SET_HOOKS = {
    "set_default_profile",
    "set_default_profile_all",
    "set_station_max_profile",
    "set_recurring_profile",
    "set_transaction_profile",
    "replace_default_profile",
    "request_start_with_profile",
}


def test_v201_a_scenario_that_sets_a_profile_accepts_a_clear_before_the_hook(v201):
    """A CSMS may drop the older profile before it sends the new one."""
    checked = 0
    for s in v201:
        steps = list(s.steps)
        first = next(
            (
                i
                for i, step in enumerate(steps)
                if isinstance(step, Trigger) and step.hook in PROFILE_SET_HOOKS
            ),
            None,
        )
        if first is None:
            continue
        checked += 1
        replies = [
            step.reply
            for step in steps[:first]
            if isinstance(step, SetReply) and step.action == "ClearChargingProfile"
        ]
        assert replies == [{"status": "Accepted"}], s.id
    assert checked == 11


def test_v201_the_second_send_of_a_replaced_profile_has_its_own_hook(v201):
    scenario = by_id(v201, "v201.smart_charging.profile_replaced")
    hooks = [step.hook for step in scenario.steps if isinstance(step, Trigger)]
    assert hooks == ["set_default_profile", "replace_default_profile"]
    assert set(scenario.requires) == {f"hooks.{hook}" for hook in hooks}


#: These two answer with the simulator's own default (it reads the request); a fixed reply
#: would ignore which variables the CSMS asked for.
DEFAULT_REPLY_SCENARIOS = {"v201.provisioning.get_variables", "v201.provisioning.set_variables"}


def test_v201_variable_scenarios_leave_the_reply_to_the_simulator(v201):
    for scenario_id in DEFAULT_REPLY_SCENARIOS:
        steps = by_id(v201, scenario_id).steps
        assert not any(isinstance(step, SetReply) for step in steps), scenario_id
        kinds = [type(step) for step in steps]
        assert kinds.index(Trigger) < kinds.index(Await), scenario_id


def test_v201_hook_scenarios_set_a_reply_trigger_then_await(v201):
    for s in v201:
        if s.id in DEFAULT_REPLY_SCENARIOS:
            continue
        kinds = [type(step) for step in s.steps]
        if Trigger not in kinds:
            continue
        index = kinds.index(Trigger)
        assert SetReply in kinds[:index], f"{s.id}: set_reply must come before the trigger"
        assert Await in kinds[index + 1 :], f"{s.id}: the trigger must be followed by an await"


def test_v201_actions_are_known_ocpp_201_actions(v201):
    known = known_actions("2.0.1")
    for s in v201:
        for step in s.steps:
            if isinstance(step, Send | SetReply | Await):
                assert step.action in known, (s.id, step.action)


def test_v201_summaries_are_one_sentence_and_free_of_forbidden_words(v201):
    for s in v201:
        assert s.summary.strip().count(". ") == 0, (s.id, s.summary)
        assert not FORBIDDEN_WORDS.search(f"{s.title} {s.summary}"), s.id


def test_v201_wire_only_scenarios_need_nothing_from_the_profile(v201):
    for s in v201:
        name = s.id.rsplit(".", 1)[1]
        has_trigger = any(isinstance(step, Trigger) for step in s.steps)
        assert (name in WIRE_ONLY_V201) == (not s.requires and not has_trigger), s.id


def test_v201_boot_fragment_registers_with_a_setup_boot_then_reports_the_connector(v201):
    fragment = packaged_root() / "v201" / FRAGMENTS_DIR / "boot.yaml"
    assert fragment.is_file()
    assert all(FRAGMENTS_DIR not in s.source.parts for s in v201)
    steps = by_id(v201, "v201.provisioning.boot_accepted").steps
    boot, status = steps[0], steps[1]
    assert boot.action == "BootNotification" and boot.setup
    assert set(boot.payload) == {"reason", "chargingStation"}
    assert set(boot.payload["chargingStation"]) >= {"model", "vendorName"}
    assert status.action == "StatusNotification"
    assert set(status.payload) == {"timestamp", "connectorStatus", "evseId", "connectorId"}
    assert status.payload["connectorStatus"] == "Available"


def test_v201_negative_rpc_scenarios_use_raw_frames(v201):
    for name in (
        "unknown_action",
        "malformed_frame",
        "unknown_message_type",
        "unsolicited_call_result",
    ):
        steps = by_id(v201, f"v201.rpc.{name}").steps
        assert any(isinstance(step, SendRaw) for step in steps), name


def test_v201_malformed_frame_accepts_only_payload_error_codes(v201):
    raw = next(s for s in by_id(v201, "v201.rpc.malformed_frame").steps if isinstance(s, SendRaw))
    accepted = set(raw.expect.call_error)
    assert {"FormatViolation", "ProtocolError", "RpcFrameworkError", "GenericError"} <= accepted
    assert not accepted & {"NotImplemented", "NotSupported", "InternalError", "SecurityError"}
    assert "FormationViolation" not in accepted, "that is the OCPP 1.6 spelling"
    assert raw.expect.close_is_warn and raw.expect.no_answer_is_warn


def test_v201_unknown_action_accepts_only_not_implemented(v201):
    raw = next(s for s in by_id(v201, "v201.rpc.unknown_action").steps if isinstance(s, SendRaw))
    assert "OcppTestSuiteUnknownAction" in raw.text
    assert raw.expect.call_error == ("NotImplemented",)
    assert raw.expect.close_is_warn and not raw.expect.no_answer_is_warn


def test_v201_request_start_does_not_pin_the_token(v201):
    await_step = first_step(by_id(v201, "v201.remote_control.request_start"), Await)
    assert await_step.match is None


@pytest.mark.parametrize(
    ("name", "ref"),
    [("reset_on_idle", "B11"), ("reset_with_transaction", "B12")],
)
def test_v201_reset_scenarios_accept_either_reset_type(v201, name, ref):
    scenario = by_id(v201, f"v201.provisioning.{name}")
    await_step = first_step(scenario, Await)
    assert await_step.action == "Reset"
    assert await_step.match == {"type": {"$any_of": ["OnIdle", "Immediate"]}}
    assert ref in scenario.spec_refs
    assert "B12.FR.04" not in scenario.spec_refs


def test_v201_authorize_invalid_accepts_each_status_the_spec_allows(v201):
    send = first_step(by_id(v201, "v201.authorization.authorize_invalid"), Send, "Authorize")
    refusals = ["Invalid", "Unknown", "Blocked", "Expired"]
    assert send.expect.match == {"idTokenInfo": {"status": {"$any_of": refusals}}}
    assert send.payload["idToken"]["idToken"] == "{{id_token.invalid}}"


def test_v201_authorize_valid_expects_accepted(v201):
    send = first_step(by_id(v201, "v201.authorization.authorize_valid"), Send, "Authorize")
    assert send.expect.match == {"idTokenInfo": {"status": "Accepted"}}
    token = {"idToken": "{{id_token.valid}}", "type": "{{profile.id_token_type}}"}
    assert send.payload["idToken"] == token


def transaction_events(scenario):
    return [s for s in scenario.steps if isinstance(s, Send) and s.action == "TransactionEvent"]


@pytest.mark.parametrize(
    "scenario_id",
    [
        "v201.transactions.transaction_full",
        "v201.remote_control.request_stop",
        "v201.provisioning.reset_with_transaction",
        # sequence_restarts has two transactions and is checked on its own below.
        *(i for i in V201_TRANSACTION_FLOWS if not i.endswith(".sequence_restarts")),
    ],
)
def test_v201_transactions_have_one_id_and_strictly_increasing_seq_no(v201, scenario_id):
    scenario = by_id(v201, scenario_id)
    capture = next(s for s in scenario.steps if isinstance(s, Capture))
    assert capture.values == {"transaction_id": "{{uuid}}"}
    events = transaction_events(scenario)
    assert [e.payload["seqNo"] for e in events] == list(range(len(events)))
    assert events[0].payload["eventType"] == "Started"
    assert events[-1].payload["eventType"] == "Ended"
    assert all(e.payload["eventType"] == "Updated" for e in events[1:-1])
    for event in events:
        assert event.payload["transactionInfo"]["transactionId"] == "{{transaction_id}}"
    positions = [scenario.steps.index(e) for e in events]
    for before, after in zip(positions, positions[1:], strict=False):
        assert any(isinstance(s, Sleep) for s in scenario.steps[before + 1 : after]), scenario_id


def test_v201_sequence_restarts_counts_each_transaction_from_zero(v201):
    scenario = by_id(v201, "v201.transactions.sequence_restarts")
    captures = [s for s in scenario.steps if isinstance(s, Capture)]
    assert [c.values for c in captures] == [{"transaction_id": "{{uuid}}"}] * 2
    # By position: the two transactions may hold equal steps.
    second = max(i for i, s in enumerate(scenario.steps) if isinstance(s, Capture))
    halves = [
        transaction_events(replace(scenario, steps=steps))
        for steps in (scenario.steps[:second], scenario.steps[second:])
    ]
    for half in halves:
        assert [e.payload["seqNo"] for e in half] == list(range(len(half)))
        assert half[0].payload["eventType"] == "Started"
        assert half[-1].payload["eventType"] == "Ended"


def message_shape(scenario):
    """What a scenario sends and waits for, without ids, clock values and meter numbers."""

    def of(step):
        if isinstance(step, Trigger):
            return ("trigger", step.hook)
        if isinstance(step, Await):
            return ("await", step.action)
        if isinstance(step, SendRaw):
            return ("raw", step.text)
        if not isinstance(step, Send):
            return None
        payload = step.payload
        info = payload.get("transactionInfo") or {}
        return (
            step.action,
            payload.get("eventType"),
            payload.get("triggerReason"),
            payload.get("connectorStatus"),
            info.get("chargingState"),
            info.get("stoppedReason"),
            (payload.get("idToken") or {}).get("idToken"),
            "evse" in payload,
            "customData" in payload,
            tuple(
                (sample.get("context"), sample.get("measurand"), "signedMeterValue" in sample)
                for reading in payload.get("meterValue", ())
                for sample in reading["sampledValue"]
            ),
        )

    return tuple(shape for shape in map(of, scenario.steps) if shape)


def test_v201_no_two_charging_scenarios_send_the_same_messages(v201):
    groups = ("v201.transactions.", "v201.metering.", "v201.authorization.")
    seen = {}
    for scenario in v201:
        if scenario.id.startswith(groups):
            seen.setdefault(message_shape(scenario), []).append(scenario.id)
    assert [ids for ids in seen.values() if len(ids) > 1] == []


def test_v201_transaction_full_is_started_updated_twice_ended(v201):
    events = transaction_events(by_id(v201, "v201.transactions.transaction_full"))
    assert [e.payload["eventType"] for e in events] == ["Started", "Updated", "Updated", "Ended"]
    authorized = next(e for e in events if e.payload["triggerReason"] == "Authorized")
    assert authorized.expect.match == {"idTokenInfo": {"status": "Accepted"}}


def test_v201_request_stop_pins_the_open_transaction(v201):
    await_step = first_step(by_id(v201, "v201.remote_control.request_stop"), Await)
    assert await_step.match == {"transactionId": {"$ignore_case": "{{transaction_id}}"}}


def test_v16_authorize_invalid_accepts_each_refusal_for_an_unknown_identifier(v16):
    send = first_step(by_id(v16, "v16.core.authorize_invalid"), Send, "Authorize")
    refusals = ["Invalid", "Blocked", "Expired"]
    assert send.expect.match == {"idTagInfo": {"status": {"$any_of": refusals}}}


def test_v201_every_id_token_type_comes_from_the_profile(v201):
    def walk(value):
        if isinstance(value, dict):
            if "idToken" in value and "type" in value:
                yield value["type"]
            for item in value.values():
                yield from walk(item)
        elif isinstance(value, list):
            for item in value:
                yield from walk(item)

    # A contract id is an eMAID whatever type the profile's own tokens have.
    contract = "v201.authorization.contract_refused"
    sent = {
        s.id: [t for step in s.steps if isinstance(step, Send) for t in walk(step.payload)]
        for s in v201
    }
    assert sent.pop(contract) == ["eMAID"]
    types = [t for of_scenario in sent.values() for t in of_scenario]
    assert types and set(types) == {"{{profile.id_token_type}}"}


def test_v201_request_start_cites_the_cable_first_use_case(v201):
    refs = by_id(v201, "v201.remote_control.request_start").spec_refs
    assert {"F01", "F01.FR.04"} <= set(refs)
    # The cable is in before the request; remote start first is request_start_unplugged.
    assert "F02" not in refs
    assert "F02" in by_id(v201, "v201.remote_control.request_start_unplugged").spec_refs
    # F02.FR.05 constrains the station's next TransactionEvent; this scenario never checks one.
    assert "F02.FR.05" not in refs


@pytest.mark.parametrize(
    ("name", "refs"),
    [
        ("unknown_action", {"OCPP-J:4.1.7", "OCPP-J:4.2.3", "OCPP-J:4.3"}),
        ("malformed_frame", {"OCPP-J:4.1.2", "OCPP-J:4.2.3", "OCPP-J:4.3"}),
    ],
)
def test_v201_rpc_scenarios_cite_the_ocpp_j_sections(v201, name, refs):
    assert refs <= set(by_id(v201, f"v201.rpc.{name}").spec_refs)


# Requirements that bind only the charging station. The scenarios drive a simulated station, so
# they could only show that the CSMS accepts what the simulator sent, not that the requirement
# holds. A requirement counts as covered only when a scenario checks the CSMS's own behavior.
STATION_SIDE_REFS = ("B01.FR.03", "B01.FR.05", "G01.FR.03", "G01.FR.04", "B12.FR.02")


def test_no_scenario_cites_a_requirement_that_binds_only_the_station(v201):
    cited = {ref for scenario in v201 for ref in scenario.spec_refs}
    assert not cited & set(STATION_SIDE_REFS)


def test_the_use_cases_those_requirements_belong_to_are_still_cited(v201):
    cited = {ref for scenario in v201 for ref in scenario.spec_refs}
    assert {"B01", "B12", "G01"} <= cited


def test_the_coverage_docs_say_a_requirement_needs_the_csms_side_checked():
    from pathlib import Path

    from ocpp_test_suite.coverage import render_markdown

    repo = Path(__file__).resolve().parents[1]
    rule = "only when a scenario checks the CSMS's behavior"
    assert rule in render_markdown({})
    assert rule in (repo / "README.md").read_text(encoding="utf-8")
    for name in ("v16.yaml", "v201.yaml", "v21.yaml"):
        header = (repo / "coverage" / name).read_text(encoding="utf-8").split("requirements:")[0]
        assert rule in " ".join(header.replace("# ", " ").split()), name
    guide = (repo / "docs" / "writing-scenarios.md").read_text(encoding="utf-8")
    assert "only when the scenario checks the CSMS's behavior" in " ".join(guide.split())


def test_one_station_reports_each_certificate_under_one_type(v201):
    """The certificate scenarios run against one station, so a serial number or a hash that
    stands for one type must not stand for another in a later scenario."""
    types: dict[str, set[str]] = {}
    for s in v201:
        for step in s.steps:
            reply = getattr(step, "reply", None) or {}
            for entry in reply.get("certificateHashDataChain", []):
                data = entry["certificateHashData"]
                for field in ("serialNumber", "issuerNameHash", "issuerKeyHash"):
                    types.setdefault(data[field], set()).add(entry["certificateType"])
    assert types
    assert {value: found for value, found in types.items() if len(found) > 1} == {}


@pytest.mark.parametrize("version", ["v201", "v21"])
def test_the_list_version_the_station_reports_says_that_a_list_exists(version):
    """Version 0 is reserved for a station without a list, so a CSMS may act on it."""
    scenarios = load_scenarios(packaged_root(), version)
    scenario = by_id(scenarios, f"{version}.authorization.get_local_list_version")
    reply = first_step(scenario, SetReply, "GetLocalListVersion").reply
    assert reply["versionNumber"] > 0


def test_the_reported_monitors_are_not_the_ones_the_set_hooks_ask_for(v201):
    """A CSMS that stores a report must still be able to set its monitors as new ones."""
    asked = {
        (entry["type"], entry["severity"])
        for s in v201
        for step in s.steps
        if isinstance(step, Await) and step.action == "SetVariableMonitoring"
        for entry in step.match["setMonitoringData"]
    }
    reported = {
        (monitor["type"], monitor["severity"])
        for s in v201
        for step in s.steps
        if isinstance(step, Send) and step.action == "NotifyMonitoringReport"
        for part in step.payload.get("monitor", [])
        for monitor in part["variableMonitoring"]
    }
    assert asked == {("UpperThreshold", 4), ("Periodic", 8)}
    assert reported and not reported & asked, reported & asked
