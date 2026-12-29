"""Constants and helpers shared by the acceptance specs (no fixtures here)."""

from __future__ import annotations

import shlex
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from fake_adapter import FakeAdapter

HOOKS_DIR = Path(__file__).parent / "hooks"
CSMS_URL = "wss://csms.example.test/ocpp"
CP_ID = "TEST01"
OCPP = {"v16": "1.6", "v201": "2.0.1", "v21": "2.1"}

#: hook name -> (fake CSMS action, parameter). The packaged scenarios use these names.
HOOKS = {
    "v16": {
        "remote_start": ("RemoteStartTransaction", ""),
        "remote_stop": ("RemoteStopTransaction", ""),
        "reset_soft": ("Reset", "Soft"),
        "reset_hard": ("Reset", "Hard"),
        "get_configuration": ("GetConfiguration", ""),
        "change_configuration": ("ChangeConfiguration", ""),
        "trigger_status_notification": ("TriggerMessage", "StatusNotification"),
        "trigger_heartbeat": ("TriggerMessage", "Heartbeat"),
        "change_availability_inoperative": ("ChangeAvailability", "Inoperative"),
        "change_availability_operative": ("ChangeAvailability", "Operative"),
        "clear_cache": ("ClearCache", ""),
        "unlock_connector": ("UnlockConnector", ""),
        "data_transfer": ("DataTransfer", ""),
        "get_local_list_version": ("GetLocalListVersion", ""),
        "reserve_now": ("ReserveNow", ""),
        "reserve_now_short": ("ReserveNow", "short"),
        "reserve_now_station": ("ReserveNow", "station"),
        "reserve_now_parent": ("ReserveNow", "parent"),
        "cancel_reservation": ("CancelReservation", ""),
        "set_default_profile": ("SetChargingProfile", "TxDefaultProfile"),
        "set_transaction_profile": ("SetChargingProfile", "TxProfile"),
        "remote_start_with_profile": ("RemoteStartTransaction", "profile"),
        "clear_charging_profile": ("ClearChargingProfile", ""),
        "get_composite_schedule": ("GetCompositeSchedule", ""),
        "get_diagnostics": ("GetDiagnostics", ""),
        "get_configuration_all": ("GetConfiguration", "all"),
        "get_configuration_key": ("GetConfiguration", "HeartbeatInterval"),
        "unlock_unknown_connector": ("UnlockConnector", "99"),
        "send_local_list_full": ("SendLocalList", "Full"),
        "send_local_list_differential": ("SendLocalList", "Differential"),
        "update_firmware": ("UpdateFirmware", ""),
        "trigger_meter_values": ("TriggerMessage", "MeterValues"),
        "trigger_diagnostics_status": ("TriggerMessage", "DiagnosticsStatusNotification"),
        "trigger_firmware_status": ("TriggerMessage", "FirmwareStatusNotification"),
        "install_manufacturer_root": ("InstallCertificate", "ManufacturerRootCertificate"),
        "install_central_root": ("InstallCertificate", "CentralSystemRootCertificate"),
        "get_installed_certificates": (
            "GetInstalledCertificateIds",
            "ManufacturerRootCertificate",
        ),
        # The parameter is the serial number of the certificate to delete.
        "delete_certificate": ("DeleteCertificate", "1001"),
        "get_security_log": ("GetLog", "SecurityLog"),
        "signed_update_firmware": ("SignedUpdateFirmware", ""),
    },
    "v201": {
        "request_start": ("RequestStartTransaction", ""),
        "request_stop": ("RequestStopTransaction", ""),
        "reset_on_idle": ("Reset", "OnIdle"),
        "reset_with_transaction": ("Reset", "Immediate"),
        "get_variables": ("GetVariables", ""),
        "set_variables": ("SetVariables", ""),
        "trigger_status_notification": ("TriggerMessage", "StatusNotification"),
        "trigger_heartbeat": ("TriggerMessage", "Heartbeat"),
        "change_availability_inoperative": ("ChangeAvailability", "Inoperative"),
        "change_availability_operative": ("ChangeAvailability", "Operative"),
        "clear_cache": ("ClearCache", ""),
        "unlock_connector": ("UnlockConnector", ""),
        "data_transfer": ("DataTransfer", ""),
        "get_local_list_version": ("GetLocalListVersion", ""),
        "get_base_report": ("GetBaseReport", "SummaryInventory"),
        "get_composite_schedule": ("GetCompositeSchedule", ""),
        "get_log": ("GetLog", ""),
        "get_variables_many": ("GetVariables", "many"),
        "set_variables_many": ("SetVariables", "many"),
        "get_report_configuration": ("GetBaseReport", "ConfigurationInventory"),
        "get_report_full": ("GetBaseReport", "FullInventory"),
        "reset_evse_on_idle": ("Reset", "evse-OnIdle"),
        "reset_evse_immediate": ("Reset", "evse-Immediate"),
        "set_network_profile": ("SetNetworkProfile", "JSON"),
        "get_security_log": ("GetLog", "SecurityLog"),
        "trigger_meter_values": ("TriggerMessage", "MeterValues"),
        "trigger_meter_values_all": ("TriggerMessage", "all-MeterValues"),
        "trigger_transaction_event": ("TriggerMessage", "TransactionEvent"),
        "trigger_transaction_event_all": ("TriggerMessage", "all-TransactionEvent"),
        "trigger_log_status": ("TriggerMessage", "LogStatusNotification"),
        "trigger_firmware_status": ("TriggerMessage", "FirmwareStatusNotification"),
        "change_connector_inoperative": ("ChangeAvailability", "Inoperative"),
        "change_connector_operative": ("ChangeAvailability", "Operative"),
        "change_station_inoperative": ("ChangeAvailability", "station-Inoperative"),
        "change_station_operative": ("ChangeAvailability", "station-Operative"),
        "get_transaction_status": ("GetTransactionStatus", "of-transaction"),
        "get_transaction_status_all": ("GetTransactionStatus", "no-transaction"),
        "update_firmware": ("UpdateFirmware", ""),
        "update_firmware_install_later": ("UpdateFirmware", "install-later"),
        "update_firmware_download_later": ("UpdateFirmware", "download-later"),
        "install_csms_root": ("InstallCertificate", "csms-root"),
        "install_manufacturer_root": ("InstallCertificate", "manufacturer-root"),
        "list_csms_root": ("GetInstalledCertificateIds", "csms-root"),
        "list_manufacturer_root": ("GetInstalledCertificateIds", "manufacturer-root"),
        "list_two_certificate_types": ("GetInstalledCertificateIds", "two-types"),
        "install_v2g_root": ("InstallCertificate", "v2g-root"),
        "install_mo_root": ("InstallCertificate", "mo-root"),
        "list_v2g_root": ("GetInstalledCertificateIds", "v2g-root"),
        "list_v2g_chain": ("GetInstalledCertificateIds", "v2g-chain"),
        "list_mo_root": ("GetInstalledCertificateIds", "mo-root"),
        "list_all_certificates": ("GetInstalledCertificateIds", "every-type"),
        "delete_certificate": ("DeleteCertificate", "1001"),
        "report_customer": ("CustomerInformation", "report"),
        "clear_customer": ("CustomerInformation", "clear"),
        "clear_and_report_customer": ("CustomerInformation", "clear-report"),
        "clear_and_report_customer_id": ("CustomerInformation", "clear-report-id"),
        "clear_and_report_customer_certificate": (
            "CustomerInformation",
            "clear-report-certificate",
        ),
        "send_local_list_full": ("SendLocalList", "Full"),
        "send_local_list_differential": ("SendLocalList", "Differential"),
        "send_local_list_remove": ("SendLocalList", "remove"),
        "send_local_list_empty": ("SendLocalList", "empty"),
        "send_local_list_group": ("SendLocalList", "group"),
        "send_local_list_blocked": ("SendLocalList", "blocked"),
        "reserve_now": ("ReserveNow", ""),
        "reserve_now_short": ("ReserveNow", "short"),
        "reserve_now_station": ("ReserveNow", "station"),
        "reserve_now_connector_type": ("ReserveNow", "connector_type"),
        "reserve_now_parent": ("ReserveNow", "parent"),
        "cancel_reservation": ("CancelReservation", ""),
        "set_default_profile": ("SetChargingProfile", "TxDefaultProfile"),
        "set_default_profile_all": ("SetChargingProfile", "all-TxDefaultProfile"),
        "set_station_max_profile": ("SetChargingProfile", "ChargingStationMaxProfile"),
        "set_recurring_profile": ("SetChargingProfile", "recurring"),
        "set_transaction_profile": ("SetChargingProfile", "TxProfile"),
        "replace_default_profile": ("SetChargingProfile", "TxDefaultProfile"),
        "clear_charging_profile": ("ClearChargingProfile", "by-id"),
        "clear_charging_profile_criteria": ("ClearChargingProfile", "by-criteria"),
        "get_charging_profiles_station": ("GetChargingProfiles", "station"),
        "get_charging_profiles_evse": ("GetChargingProfiles", "evse"),
        "get_charging_profiles_evse_level": ("GetChargingProfiles", "level"),
        "get_charging_profiles_by_id": ("GetChargingProfiles", "ids"),
        "get_charging_profiles_by_source": ("GetChargingProfiles", "source"),
        "request_start_with_profile": ("RequestStartTransaction", "profile"),
        "get_composite_schedule_station": ("GetCompositeSchedule", "station"),
        "get_monitoring_report_all": ("GetMonitoringReport", "unfiltered"),
        "get_monitoring_report_criteria": ("GetMonitoringReport", "criteria"),
        "get_monitoring_report_variable": ("GetMonitoringReport", "variable"),
        "get_monitoring_report_both": ("GetMonitoringReport", "both"),
        "get_report_custom": ("GetReport", ""),
        "set_monitoring_base": ("SetMonitoringBase", "All"),
        "set_variable_monitoring": ("SetVariableMonitoring", "one"),
        "set_variable_monitoring_many": ("SetVariableMonitoring", "many"),
        "set_monitoring_level": ("SetMonitoringLevel", "4"),
        "set_variable_monitoring_periodic": ("SetVariableMonitoring", "periodic"),
        "clear_variable_monitoring": ("ClearVariableMonitoring", "given-id"),
        "publish_firmware": ("PublishFirmware", ""),
        "unpublish_firmware": ("UnpublishFirmware", ""),
        "set_display_message": ("SetDisplayMessage", "shown"),
        "set_display_message_state": ("SetDisplayMessage", "shown-idle"),
        "set_display_message_transaction": ("SetDisplayMessage", "in-transaction"),
        "set_display_message_scheduled": ("SetDisplayMessage", "scheduled"),
        "set_display_message_scheduled_transaction": (
            "SetDisplayMessage",
            "scheduled-in-transaction",
        ),
        "get_display_messages_all": ("GetDisplayMessages", "messages-all"),
        "get_display_messages_by_id": ("GetDisplayMessages", "messages-id"),
        "get_display_messages_by_priority": ("GetDisplayMessages", "messages-priority"),
        "get_display_messages_by_state": ("GetDisplayMessages", "messages-state"),
        "clear_display_message": ("ClearDisplayMessage", "message-id"),
        "cost_updated": ("CostUpdated", "running"),
    },
}

#: OCPP 2.1 uses the hook names of 2.0.1 and adds its own.
HOOKS["v21"] = HOOKS["v201"] | {
    "set_network_variables": ("SetVariables", "NetworkConfiguration"),
    "reset_and_resume": ("Reset", "ImmediateAndResume"),
    "trigger_custom": ("TriggerMessage", "custom"),
    "get_data_collector_log": ("GetLog", "DataCollectorLog"),
    "set_default_tariff": ("SetDefaultTariff", ""),
    "clear_tariffs": ("ClearTariffs", "of-tariff"),
    "change_transaction_tariff": ("ChangeTransactionTariff", "running"),
    "notify_web_payment": ("NotifyWebPaymentStarted", ""),
    "set_variable_monitoring_target_delta": ("SetVariableMonitoring", "target-delta"),
    "set_variable_monitoring_stream": ("SetVariableMonitoring", "stream"),
    "get_periodic_event_streams": ("GetPeriodicEventStream", ""),
    "set_display_message_languages": ("SetDisplayMessage", "languages"),
    "set_profile_offline_duration": ("SetChargingProfile", "offline-duration"),
    "set_profile_limit_at_soc": ("SetChargingProfile", "limit-at-soc"),
    "set_profile_randomized_delay": ("SetChargingProfile", "randomized-delay"),
    "set_priority_profile": ("SetChargingProfile", "priority"),
    "use_priority_charging": ("UsePriorityCharging", "priority-on"),
    "install_oem_root": ("InstallCertificate", "oem-root"),
    "set_v2x_central_push": ("SetChargingProfile", "v2x-central-push"),
    "set_v2x_external_setpoint": ("SetChargingProfile", "v2x-external-setpoint"),
    "set_v2x_external_limit": ("SetChargingProfile", "v2x-external-limit"),
    "set_v2x_idle": ("SetChargingProfile", "v2x-idle"),
    "set_v2x_load_balancing": ("SetChargingProfile", "v2x-load-balancing"),
    "set_v2x_central_schedule": ("SetChargingProfile", "v2x-central-schedule"),
    "set_v2x_central_frequency": ("SetChargingProfile", "v2x-central-frequency"),
    "set_v2x_frequency": ("SetChargingProfile", "v2x-frequency"),
    "update_dynamic_schedule": ("UpdateDynamicSchedule", ""),
    "afrr_signal": ("AFRRSignal", ""),
    "set_der_control": ("SetDERControl", "FreqDroop"),
    "get_der_control": ("GetDERControl", ""),
    "clear_der_control": ("ClearDERControl", ""),
    "request_battery_swap": ("RequestBatterySwap", "given-token"),
}

#: How many scenarios each version ships. A new scenario changes this number on purpose.
SCENARIO_COUNT = {"v16": 92, "v201": 218, "v21": 261}


@dataclass
class RunResult:
    exit_code: int
    output: str
    adapter: FakeAdapter | None
    junit_path: Path | None
    html_path: Path | None
    exception: BaseException | None = None
    _cases: list[dict] = field(default_factory=list)

    @property
    def junit_text(self) -> str:
        return self.junit_path.read_text() if self.junit_path and self.junit_path.exists() else ""

    @property
    def html_text(self) -> str:
        return self.html_path.read_text() if self.html_path and self.html_path.exists() else ""

    def suite(self) -> ET.Element:
        root = ET.fromstring(self.junit_text)
        return root if root.tag == "testsuite" else root.find("testsuite")

    def cases(self) -> dict[str, dict]:
        """scenario id -> {"status": pass|fail|warn|skipped, "reason": str}."""
        out = {}
        for case in self.suite().iter("testcase"):
            failure, skipped = case.find("failure"), case.find("skipped")
            stdout = case.findtext("system-out") or ""
            if failure is not None:
                status, node = "fail", failure
            elif skipped is not None:
                status, node = "skipped", skipped
            elif stdout.startswith("WARN"):
                status, node = "warn", None
            else:
                status, node = "pass", None
            reason = ""
            if node is not None:
                reason = (node.get("message") or "") + " " + (node.text or "")
            elif status == "warn":
                reason = stdout
            out[case.get("name")] = {"status": status, "reason": reason.strip()}
        return out

    def by_name(self, name: str) -> dict:
        """The one case whose scenario id ends with ``.<name>``."""
        hits = {k: v for k, v in self.cases().items() if k.endswith("." + name)}
        assert len(hits) == 1, f"expected one scenario ending in .{name}, got {sorted(hits)}"
        return next(iter(hits.values()))

    def assert_setup_error(self, *needles: str) -> None:
        assert self.exit_code == 2, self.describe()
        assert "Usage:" not in self.output, self.describe()
        assert "Traceback" not in self.output, self.describe()
        assert "Setup error" in self.output, self.describe()
        for needle in needles:
            assert needle in self.output, f"{needle!r} missing from output\n{self.describe()}"

    def describe(self) -> str:
        return f"exit={self.exit_code} exception={self.exception!r}\n{self.output}"


def write_profile(
    path: Path,
    version: str,
    queue_dir: Path,
    hooks: dict | None = None,
    overrides: dict | None = None,
) -> Path:
    """Write a full profile. ``hooks`` replaces hook commands (a ``None`` value removes the
    hook); ``overrides`` replaces or adds top-level profile keys."""

    def command(action: str, param: str) -> str:
        script = shlex.quote(str(HOOKS_DIR / "fake_csms_call.sh"))
        return f"FAKE_CSMS_QUEUE={shlex.quote(str(queue_dir))} sh {script} {action} {param}".strip()

    commands = {name: command(*spec) for name, spec in HOOKS[version].items()}
    for name, command_line in (hooks or {}).items():
        if command_line is None:
            commands.pop(name, None)
        else:
            commands[name] = command_line
    profile = {
        "station": {"vendor": "OpenOCPPTest", "model": "VirtualCP", "serial": "OTS-0001"},
        "id_tokens": {
            "valid": "VALID-TOKEN-1",
            "invalid": "INVALID-TOKEN-1",
            "expired": "EXPIRED-TOKEN-1",
            "blocked": "BLOCKED-TOKEN-1",
            "sibling": "SIBLING-TOKEN-1",
            "master": "MASTER-TOKEN-1",
            "no_credit": "NOCREDIT-TOKEN-1",
        },
        "connector_id": 1,
        "evse_id": 1,
        "second_evse_id": 2,
        "features": [
            "contract_tokens",
            "external_limits",
            "ev_schedules",
            "total_cost",
            "payment_terminal",
            "der_control",
            "battery_swap",
        ],
        "default_timeout": 3,
        "hooks": commands,
        "hooks_timeout": 10,
    }
    profile.update(overrides or {})
    path.write_text(yaml.safe_dump(profile))
    return path
