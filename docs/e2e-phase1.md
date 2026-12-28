# End-to-end results, phase 1

SteVe and CitrineOS are two examples. They show that the suite works with any central system that speaks the OCPP version under test. They are not a conformance gate, and no issues were filed upstream. SimItNow drove the first two runs. The 2.1 run and the repeat of the 2.0.1 run were driven by the local `ocpp-cp-simulator` adapter.

**Run date:** 2026-12-15. One run per OCPP version, by hand, with the `simitnow` adapter (SimItNow API v1.65.1). The SimItNow stack and the central system ran on one Docker network, so no tunnel was needed. The steps are in [nightly/README.md](../nightly/README.md). The OCPP 1.6 and 2.0.1 tables are from later runs, dated in their sections.

## What the run records

For every scenario the outcome is one of:

- **pass**;
- **deviation**: the scenario fails because the central system behaves differently from what the scenario accepts. It is listed in [nightly/known_deviations.yaml](../nightly/known_deviations.yaml) with the reason;
- **not drivable**: the central system cannot do what the scenario needs, with the reason.

| OCPP | Central system | Version | Where |
| --- | --- | --- | --- |
| 1.6J | SteVe | 3.15.0 | `nightly/steve/` |
| 2.0.1 | CitrineOS | 2.1.0 | `nightly/citrineos/` |
| 2.1 | CitrineOS | 2.1.0 | `nightly/citrineos/` |

SteVe speaks OCPP 1.2, 1.5 and 1.6 only, so the 2.0.1 and 2.1 scenarios are not drivable on it. CitrineOS also serves OCPP 1.6, but the rig carries no OCPP 1.6 hooks for it. Each version therefore runs on one central system. CitrineOS serves 2.0.1 and 2.1 on the same port, and the 2.1 run uses its own station id because CitrineOS keeps the OCPP version of an id's first connection.

## Results: OCPP 1.6 on SteVe 3.15.0

92 of 92 pass with each adapter. Run on 2026-12-28 with the `ocpp-cp-simulator` and the `simitnow` adapter at the same time. Each run was split into three parts under three charge point ids, all with exit code 0; the longest part took 122.3 seconds with `ocpp-cp-simulator` and 132.4 seconds with `simitnow`.

| Scenario | Hook | Result | Deviation or reason |
| --- | --- | --- | --- |
| `v16.configuration.read_all_settings` | get_configuration_all | pass |  |
| `v16.configuration.read_one_setting` | get_configuration_key | pass |  |
| `v16.configuration.setting_not_supported` | change_configuration | pass |  |
| `v16.configuration.setting_refused` | change_configuration | pass |  |
| `v16.connection.reconnect_reboot` | - | pass |  |
| `v16.core.authorize_blocked` | - | pass |  |
| `v16.core.authorize_expired` | - | pass |  |
| `v16.core.authorize_invalid` | - | pass |  |
| `v16.core.authorize_valid` | - | pass |  |
| `v16.core.boot_accepted` | - | pass |  |
| `v16.core.cable_pulled_on_ev_side` | - | pass |  |
| `v16.core.change_availability` | change_availability_inoperative, change_availability_operative | pass |  |
| `v16.core.change_configuration` | change_configuration | pass |  |
| `v16.core.clear_cache` | clear_cache | pass |  |
| `v16.core.data_transfer_from_csms` | data_transfer | pass |  |
| `v16.core.data_transfer_unknown_vendor` | - | pass |  |
| `v16.core.diagnostics_status_notification` | - | pass |  |
| `v16.core.firmware_status_notification` | - | pass |  |
| `v16.core.get_composite_schedule` | get_composite_schedule | pass |  |
| `v16.core.get_configuration` | get_configuration | pass |  |
| `v16.core.get_diagnostics` | get_diagnostics | pass |  |
| `v16.core.get_local_list_version` | get_local_list_version | pass |  |
| `v16.core.heartbeat` | - | pass |  |
| `v16.core.lock_failure` | - | pass |  |
| `v16.core.meter_values_outside_transaction` | - | pass |  |
| `v16.core.remote_start` | remote_start | pass |  |
| `v16.core.remote_stop` | remote_stop | pass |  |
| `v16.core.reserve_now` | reserve_now | pass |  |
| `v16.core.reset_hard` | reset_hard | pass |  |
| `v16.core.reset_soft` | reset_soft | pass |  |
| `v16.core.session_plug_first` | - | pass |  |
| `v16.core.session_token_first` | - | pass |  |
| `v16.core.start_transaction_blocked_tag` | - | pass |  |
| `v16.core.start_transaction_invalid_tag` | - | pass |  |
| `v16.core.status_notification_cycle` | - | pass |  |
| `v16.core.status_notification_fault` | - | pass |  |
| `v16.core.status_notification` | - | pass |  |
| `v16.core.stop_transaction_minimal` | - | pass |  |
| `v16.core.token_then_no_plug` | - | pass |  |
| `v16.core.transaction_full` | - | pass |  |
| `v16.core.unlock_connector` | unlock_connector | pass |  |
| `v16.diagnostics.diagnostics_failed` | get_diagnostics | pass |  |
| `v16.firmware.firmware_download_failed` | update_firmware | pass |  |
| `v16.firmware.firmware_install_failed` | update_firmware | pass |  |
| `v16.firmware.firmware_installed` | update_firmware | pass |  |
| `v16.local_list.list_version_unsupported` | get_local_list_version | pass |  |
| `v16.local_list.local_list_differential` | send_local_list_differential | pass |  |
| `v16.local_list.local_list_failed` | send_local_list_full | pass |  |
| `v16.local_list.local_list_full` | send_local_list_full | pass |  |
| `v16.local_list.local_list_unsupported` | send_local_list_full | pass |  |
| `v16.offline.offline_start_known` | - | pass |  |
| `v16.offline.offline_start_unknown` | - | pass |  |
| `v16.offline.offline_whole_session` | - | pass |  |
| `v16.offline.power_loss_stop` | - | pass |  |
| `v16.remote.remote_start_no_plug` | remote_start | pass |  |
| `v16.remote.remote_start_plugged` | remote_start | pass |  |
| `v16.remote.remote_start_refused` | remote_start | pass |  |
| `v16.remote.remote_start_unplugged` | remote_start | pass |  |
| `v16.remote.remote_stop_refused` | remote_stop | pass |  |
| `v16.remote_trigger.trigger_all` | trigger_heartbeat, trigger_status_notification, trigger_meter_values, trigger_diagnostics_status, trigger_firmware_status | pass |  |
| `v16.remote_trigger.trigger_heartbeat` | trigger_heartbeat | pass |  |
| `v16.remote_trigger.trigger_refused` | trigger_meter_values | pass |  |
| `v16.remote_trigger.trigger_status_notification` | trigger_status_notification | pass |  |
| `v16.reservation.reservation_cancel_refused` | reserve_now, cancel_reservation | pass |  |
| `v16.reservation.reservation_cancelled` | reserve_now, cancel_reservation | pass |  |
| `v16.reservation.reservation_expired` | reserve_now_short | pass |  |
| `v16.reservation.reservation_faulted` | reserve_now | pass |  |
| `v16.reservation.reservation_occupied` | reserve_now | pass |  |
| `v16.reservation.reservation_parent_token` | reserve_now_parent | pass |  |
| `v16.reservation.reservation_refused` | reserve_now | pass |  |
| `v16.reservation.reservation_unavailable` | reserve_now | pass |  |
| `v16.reservation.reservation_used` | reserve_now | pass |  |
| `v16.reservation.reservation_whole_station` | reserve_now_station | pass |  |
| `v16.rpc.malformed_frame` | - | pass |  |
| `v16.rpc.unknown_action` | - | pass |  |
| `v16.rpc.unknown_message_type` | - | pass |  |
| `v16.rpc.unsolicited_call_result` | - | pass |  |
| `v16.security.central_certificate_refused` | install_central_root | pass |  |
| `v16.security.delete_certificate` | get_installed_certificates, delete_certificate | pass |  |
| `v16.security.install_central_root` | install_central_root, get_installed_certificates | pass |  |
| `v16.security.install_manufacturer_root` | install_manufacturer_root, get_installed_certificates | pass |  |
| `v16.security.security_log` | get_security_log | pass |  |
| `v16.security.signed_firmware_bad_signature` | signed_update_firmware | pass |  |
| `v16.security.signed_firmware` | signed_update_firmware | pass |  |
| `v16.smart_charging.clear_profile` | set_default_profile, clear_charging_profile | pass |  |
| `v16.smart_charging.default_profile` | set_default_profile | pass |  |
| `v16.smart_charging.remote_start_with_profile` | remote_start_with_profile | pass |  |
| `v16.smart_charging.transaction_profile` | set_transaction_profile | pass |  |
| `v16.unlock.unlock_during_session` | unlock_connector | pass |  |
| `v16.unlock.unlock_failed` | unlock_connector | pass |  |
| `v16.unlock.unlock_idle_not_supported` | unlock_connector | pass |  |
| `v16.unlock.unlock_unknown_connector` | unlock_unknown_connector | pass |  |

## Results: OCPP 2.0.1 on CitrineOS 2.1.0

216 of 218 pass with each adapter and 2 are deviations. Both adapters, `ocpp-cp-simulator` and `simitnow`, ran all 218 scenarios on 2026-12-28. The `ocpp-cp-simulator` run was under one charge point id and took 495.1 seconds. The `simitnow` run was split into three parts under three charge point ids, and the longest part took 348.0 seconds. The two `csms_renegotiates` scenarios ran last, on their own, because one of them is a deviation that leaves its transaction open. CitrineOS allows one open transaction per token, so each part had its own tokens. `v201.authorization.local_list_group` therefore failed in those runs, since its hook names the sibling token of the packaged profile, and it passed on both adapters when run again with that profile. The rig sets no tariff in CitrineOS, so the `totalCost` it returns in `v201.cost.final_total` is 0.

| Scenario | Hook | Result | Deviation or reason |
| --- | --- | --- | --- |
| `v201.authorization.authorize_blocked` | - | pass |  |
| `v201.authorization.authorize_expired` | - | pass |  |
| `v201.authorization.authorize_invalid` | - | pass |  |
| `v201.authorization.authorize_valid` | - | pass |  |
| `v201.authorization.clear_cache` | clear_cache | pass |  |
| `v201.authorization.clear_cache_refused` | clear_cache | pass |  |
| `v201.authorization.contract_refused` | - | pass |  |
| `v201.authorization.get_local_list_version` | get_local_list_version | pass |  |
| `v201.authorization.group_token_stops` | - | pass |  |
| `v201.authorization.local_list_blocked` | send_local_list_blocked | pass |  |
| `v201.authorization.local_list_emptied` | send_local_list_empty | pass |  |
| `v201.authorization.local_list_full` | send_local_list_full | pass |  |
| `v201.authorization.local_list_group` | send_local_list_group | pass |  |
| `v201.authorization.local_list_remove` | send_local_list_remove | pass |  |
| `v201.authorization.local_list_update` | send_local_list_differential | pass |  |
| `v201.authorization.master_stops_all` | - | pass |  |
| `v201.authorization.master_stops_one` | - | pass |  |
| `v201.authorization.start_without_authorize` | - | pass |  |
| `v201.availability.connector_busy` | change_connector_inoperative, change_connector_operative | pass |  |
| `v201.availability.connector_cycle` | change_connector_inoperative, change_connector_operative | pass |  |
| `v201.availability.evse_busy` | change_availability_inoperative, change_availability_operative | pass |  |
| `v201.availability.heartbeat` | - | pass |  |
| `v201.availability.lock_failure` | - | pass |  |
| `v201.availability.meter_values_outside_transaction` | - | pass |  |
| `v201.availability.station_busy` | change_station_inoperative, change_station_operative | pass |  |
| `v201.availability.station_cycle` | change_station_inoperative, change_station_operative | pass |  |
| `v201.availability.status_notification` | - | pass |  |
| `v201.availability.status_notification_cycle` | - | pass |  |
| `v201.certificates.delete` | list_manufacturer_root, delete_certificate | pass |  |
| `v201.certificates.delete_failed` | list_manufacturer_root, delete_certificate | pass |  |
| `v201.certificates.install_csms_root` | install_csms_root | pass |  |
| `v201.certificates.install_failed` | install_csms_root | pass |  |
| `v201.certificates.install_manufacturer_root` | install_manufacturer_root | pass |  |
| `v201.certificates.install_mo_root` | install_mo_root | pass |  |
| `v201.certificates.install_v2g_root` | install_v2g_root | pass |  |
| `v201.certificates.list_all` | list_all_certificates | pass |  |
| `v201.certificates.list_csms_root` | list_csms_root | pass |  |
| `v201.certificates.list_manufacturer_root` | list_manufacturer_root | pass |  |
| `v201.certificates.list_mo_root` | list_mo_root | pass |  |
| `v201.certificates.list_none_found` | list_csms_root | pass |  |
| `v201.certificates.list_two_types` | list_two_certificate_types | pass |  |
| `v201.certificates.list_v2g_chain` | list_v2g_chain | pass |  |
| `v201.certificates.list_v2g_root` | list_v2g_root | pass |  |
| `v201.connection.reconnect_reboot` | - | pass |  |
| `v201.cost.final_total` | - | pass |  |
| `v201.cost.running_total` | cost_updated | pass |  |
| `v201.customer_data.by_certificate` | clear_and_report_customer_certificate | pass |  |
| `v201.customer_data.by_identifier` | clear_and_report_customer_id | pass |  |
| `v201.customer_data.cleared_and_reported` | clear_and_report_customer | pass |  |
| `v201.customer_data.cleared_silently` | clear_customer | pass |  |
| `v201.customer_data.nothing_to_clear` | clear_and_report_customer | pass |  |
| `v201.customer_data.nothing_to_report` | report_customer | pass |  |
| `v201.customer_data.refused` | report_customer | pass |  |
| `v201.customer_data.reported` | report_customer | pass |  |
| `v201.diagnostics.firmware_status_notification` | - | pass |  |
| `v201.diagnostics.get_log` | get_log | pass |  |
| `v201.diagnostics.log_refused` | get_log | pass |  |
| `v201.diagnostics.log_replaced` | get_log | pass |  |
| `v201.diagnostics.log_status_notification` | - | pass |  |
| `v201.diagnostics.security_log` | get_security_log | pass |  |
| `v201.display.clear_unknown` | clear_display_message | pass |  |
| `v201.display.list_all` | set_display_message, get_display_messages_all | pass |  |
| `v201.display.list_by_id` | set_display_message, get_display_messages_by_id | pass |  |
| `v201.display.list_by_priority` | set_display_message, get_display_messages_by_priority | pass |  |
| `v201.display.list_by_state` | set_display_message_state, get_display_messages_by_state | pass |  |
| `v201.display.list_no_match` | get_display_messages_by_id | pass |  |
| `v201.display.list_none` | get_display_messages_all | pass |  |
| `v201.display.message_cleared` | set_display_message, clear_display_message | pass |  |
| `v201.display.message_for_state` | set_display_message_state | pass |  |
| `v201.display.message_for_transaction` | set_display_message_transaction | pass |  |
| `v201.display.message_refused` | set_display_message, set_display_message_state | pass |  |
| `v201.display.message_replaced` | set_display_message | pass |  |
| `v201.display.message_scheduled` | set_display_message_scheduled | pass |  |
| `v201.display.message_scheduled_transaction` | set_display_message_scheduled_transaction | pass |  |
| `v201.display.message_set` | set_display_message | pass |  |
| `v201.display.transaction_unknown` | set_display_message_transaction | pass |  |
| `v201.firmware.certificate_invalid` | update_firmware | pass |  |
| `v201.firmware.certificate_revoked` | update_firmware | pass |  |
| `v201.firmware.download_failed` | update_firmware | pass |  |
| `v201.firmware.download_scheduled` | update_firmware_download_later | pass |  |
| `v201.firmware.install_scheduled` | update_firmware_install_later | pass |  |
| `v201.firmware.installation_failed` | update_firmware | pass |  |
| `v201.firmware.installed` | update_firmware | pass |  |
| `v201.firmware.not_replaced` | update_firmware | pass |  |
| `v201.firmware.publish_checksum_invalid` | publish_firmware | pass |  |
| `v201.firmware.publish_download_failed` | publish_firmware | pass |  |
| `v201.firmware.publish_failed` | publish_firmware | pass |  |
| `v201.firmware.published` | publish_firmware | pass |  |
| `v201.firmware.replaced` | update_firmware | pass |  |
| `v201.firmware.signature_invalid` | update_firmware | pass |  |
| `v201.firmware.unpublish_refused` | publish_firmware, unpublish_firmware | pass |  |
| `v201.firmware.unpublished` | publish_firmware, unpublish_firmware | pass |  |
| `v201.firmware.verification_failed` | update_firmware | pass |  |
| `v201.firmware.waits_for_transaction` | update_firmware | pass |  |
| `v201.metering.clock_at_end` | - | pass |  |
| `v201.metering.clock_during_transaction` | - | pass |  |
| `v201.metering.clock_signed` | - | pass |  |
| `v201.metering.sampled_at_start` | - | pass |  |
| `v201.metering.sampled_evse_unknown` | - | pass |  |
| `v201.metering.sampled_signed` | - | pass |  |
| `v201.monitoring.alert_cleared_after_reboot` | - | pass |  |
| `v201.monitoring.alert_without_value` | - | pass |  |
| `v201.monitoring.base` | set_monitoring_base | pass |  |
| `v201.monitoring.clear_error` | clear_variable_monitoring | pass |  |
| `v201.monitoring.clear_refused` | clear_variable_monitoring | pass |  |
| `v201.monitoring.level` | set_monitoring_level | pass |  |
| `v201.monitoring.level_refused` | set_monitoring_level | pass |  |
| `v201.monitoring.periodic` | set_variable_monitoring_periodic | pass |  |
| `v201.monitoring.report_all` | get_monitoring_report_all | pass |  |
| `v201.monitoring.report_by_both` | get_monitoring_report_both | pass |  |
| `v201.monitoring.report_by_criteria` | get_monitoring_report_criteria | pass |  |
| `v201.monitoring.report_by_variable` | get_monitoring_report_variable | pass |  |
| `v201.monitoring.set_many` | set_variable_monitoring_many | pass |  |
| `v201.monitoring.set_one` | set_variable_monitoring | pass |  |
| `v201.provisioning.boot_accepted` | - | pass |  |
| `v201.provisioning.change_availability` | change_availability_inoperative, change_availability_operative | pass |  |
| `v201.provisioning.data_transfer_from_csms` | data_transfer | pass |  |
| `v201.provisioning.data_transfer_unknown_vendor` | - | pass |  |
| `v201.provisioning.get_base_report` | get_base_report | pass |  |
| `v201.provisioning.get_composite_schedule` | get_composite_schedule | pass |  |
| `v201.provisioning.get_variables` | get_variables | pass |  |
| `v201.provisioning.get_variables_many` | get_variables_many | pass |  |
| `v201.provisioning.network_profile` | set_network_profile | pass |  |
| `v201.provisioning.network_profile_failed` | set_network_profile | pass |  |
| `v201.provisioning.report_configuration` | get_report_configuration | pass |  |
| `v201.provisioning.report_custom` | get_report_custom | pass |  |
| `v201.provisioning.report_full` | get_report_full | pass |  |
| `v201.provisioning.report_summary` | get_base_report | pass |  |
| `v201.provisioning.reset_evse` | reset_evse_on_idle | pass |  |
| `v201.provisioning.reset_evse_immediate` | reset_evse_immediate | pass |  |
| `v201.provisioning.reset_evse_waits` | reset_evse_on_idle | pass |  |
| `v201.provisioning.reset_on_idle` | reset_on_idle | pass |  |
| `v201.provisioning.reset_waits_for_transaction` | reset_on_idle | pass |  |
| `v201.provisioning.reset_with_transaction` | reset_with_transaction | pass |  |
| `v201.provisioning.set_variables` | set_variables | pass |  |
| `v201.provisioning.set_variables_many` | set_variables_many | pass |  |
| `v201.remote_control.request_start` | request_start | pass |  |
| `v201.remote_control.request_start_authorize` | request_start | pass |  |
| `v201.remote_control.request_start_no_plug` | request_start | pass |  |
| `v201.remote_control.request_start_unplugged` | request_start | pass |  |
| `v201.remote_control.request_stop` | request_stop | pass |  |
| `v201.remote_control.trigger_firmware_status` | trigger_firmware_status | pass |  |
| `v201.remote_control.trigger_heartbeat` | trigger_heartbeat | pass |  |
| `v201.remote_control.trigger_log_status` | trigger_log_status | pass |  |
| `v201.remote_control.trigger_meter_values` | trigger_meter_values | pass |  |
| `v201.remote_control.trigger_meter_values_all` | trigger_meter_values_all | pass |  |
| `v201.remote_control.trigger_not_implemented` | trigger_heartbeat | pass |  |
| `v201.remote_control.trigger_status_notification` | trigger_status_notification | pass |  |
| `v201.remote_control.trigger_status_occupied` | trigger_status_notification | pass |  |
| `v201.remote_control.trigger_transaction_event` | trigger_transaction_event | pass |  |
| `v201.remote_control.trigger_transaction_event_all` | trigger_transaction_event_all | pass |  |
| `v201.remote_control.unlock_connector` | unlock_connector | pass |  |
| `v201.reservation.any_evse` | reserve_now_station | pass |  |
| `v201.reservation.cancelled` | reserve_now, cancel_reservation | pass |  |
| `v201.reservation.connector_type` | reserve_now_connector_type | pass |  |
| `v201.reservation.expired` | reserve_now_short | pass |  |
| `v201.reservation.refused` | reserve_now | pass |  |
| `v201.reservation.removed_on_fault` | reserve_now | pass |  |
| `v201.reservation.used` | reserve_now | pass |  |
| `v201.reservation.used_by_group` | reserve_now_parent | pass |  |
| `v201.rpc.custom_data` | - | pass |  |
| `v201.rpc.malformed_frame` | - | deviation | CitrineOS answers the truncated frame with an InternalError CallError. The scenario accepts the format and protocol error codes (OCPP-J 4.2.3). Recorded in [known_deviations.yaml](../nightly/known_deviations.yaml). |
| `v201.rpc.unknown_action` | - | pass |  |
| `v201.rpc.unknown_message_type` | - | pass |  |
| `v201.rpc.unsolicited_call_result` | - | pass |  |
| `v201.security.security_event_notification` | - | pass |  |
| `v201.smart_charging.cleared_by_criteria` | clear_charging_profile_criteria | pass |  |
| `v201.smart_charging.cleared_by_id` | set_default_profile, clear_charging_profile | pass |  |
| `v201.smart_charging.composite_schedule` | get_composite_schedule | pass |  |
| `v201.smart_charging.composite_schedule_station` | get_composite_schedule_station | pass |  |
| `v201.smart_charging.csms_renegotiates` | set_transaction_profile | pass |  |
| `v201.smart_charging.csms_renegotiates_needs` | set_transaction_profile | deviation | CitrineOS answers the second NotifyEVChargingNeeds with Rejected and sends no SetChargingProfile, because the 32 A the vehicle asks for is above the 12 A of the profile it had just sent. K16.FR.12 asks for a new profile. Recorded in [known_deviations.yaml](../nightly/known_deviations.yaml). |
| `v201.smart_charging.default_profile` | set_default_profile | pass |  |
| `v201.smart_charging.default_profile_all` | set_default_profile_all | pass |  |
| `v201.smart_charging.ev_renegotiates` | - | pass |  |
| `v201.smart_charging.ev_schedule` | - | pass |  |
| `v201.smart_charging.ev_schedule_over_limit` | - | pass |  |
| `v201.smart_charging.external_limit` | - | pass |  |
| `v201.smart_charging.external_limit_reported` | get_charging_profiles_by_source | pass |  |
| `v201.smart_charging.external_limit_transaction` | - | pass |  |
| `v201.smart_charging.nothing_to_clear` | clear_charging_profile_criteria | pass |  |
| `v201.smart_charging.profile_refused` | set_transaction_profile | pass |  |
| `v201.smart_charging.profile_replaced` | set_default_profile, replace_default_profile | pass |  |
| `v201.smart_charging.profiles_by_id` | get_charging_profiles_by_id | pass |  |
| `v201.smart_charging.profiles_by_source` | get_charging_profiles_by_source | pass |  |
| `v201.smart_charging.profiles_of_evse` | get_charging_profiles_evse | pass |  |
| `v201.smart_charging.profiles_of_evse_level` | get_charging_profiles_evse_level | pass |  |
| `v201.smart_charging.profiles_of_station` | get_charging_profiles_station | pass |  |
| `v201.smart_charging.recurring_profile` | set_recurring_profile | pass |  |
| `v201.smart_charging.start_with_profile` | request_start_with_profile | pass |  |
| `v201.smart_charging.station_maximum` | set_default_profile, set_station_max_profile | pass |  |
| `v201.smart_charging.transaction_profile` | set_transaction_profile | pass |  |
| `v201.transactions.ev_not_ready` | - | pass |  |
| `v201.transactions.sequence_restarts` | - | pass |  |
| `v201.transactions.start_authorized` | - | pass |  |
| `v201.transactions.start_data_signed` | - | pass |  |
| `v201.transactions.start_energy_transfer` | - | pass |  |
| `v201.transactions.start_parking_bay` | - | pass |  |
| `v201.transactions.start_power_path_closed` | - | pass |  |
| `v201.transactions.status_ended_queued` | get_transaction_status | pass |  |
| `v201.transactions.status_ongoing` | get_transaction_status | pass |  |
| `v201.transactions.status_ongoing_queued` | get_transaction_status | pass |  |
| `v201.transactions.status_station` | get_transaction_status_all | pass |  |
| `v201.transactions.status_station_queued` | get_transaction_status_all | pass |  |
| `v201.transactions.stop_connect_timeout` | - | pass |  |
| `v201.transactions.stop_deauthorized_on_unplug` | - | pass |  |
| `v201.transactions.stop_energy_ended` | - | pass |  |
| `v201.transactions.stop_ev_suspended` | - | pass |  |
| `v201.transactions.stop_parking_bay_left` | - | pass |  |
| `v201.transactions.stop_power_path_opened` | - | pass |  |
| `v201.transactions.stop_token_refused` | - | pass |  |
| `v201.transactions.stop_unplugged_at_ev` | - | pass |  |
| `v201.transactions.stop_unplugged_at_station` | - | pass |  |
| `v201.transactions.token_before_cable` | - | pass |  |
| `v201.transactions.transaction_full` | - | pass |  |
| `v201.transactions.transaction_invalid_token` | - | pass |  |
| `v201.transactions.transaction_meter_values` | - | pass |  |
| `v201.transactions.unplug_and_resume` | - | pass |  |

## Results: OCPP 2.1 on CitrineOS 2.1.0

**Run date:** 2026-12-28, by hand, with the `ocpp-cp-simulator` adapter (daemon image `ghcr.io/shiv3/ocpp-cp-simulator:latest`, version `73403a8-dev`) on the same Docker network as CitrineOS, with `nightly/profiles/citrineos-21.yaml`. The 2.1 scenarios are the 2.0.1 ones checked against the 2.1 schemas. The run covered the 35 scenarios that 2.1 had then. 2.1 has 218 now: a row for one of the other 183 carries the result of the 2.0.1 table and says so, until a 2.1 run replaces it. The summary line of the run of the 35:

```
34 passed, 1 failed, 0 warnings, 0 skipped in 47.0s
```

The one failure is the same deviation as in 2.0.1. CitrineOS handles the connection as OCPP 2.1 (its log names the `ocpp2.1` subprotocol).

| Scenario | Hook | Result | Deviation or reason |
| --- | --- | --- | --- |
| `v21.authorization.authorize_blocked` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.authorize_expired` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.authorize_invalid` | - | pass |  |
| `v21.authorization.authorize_valid` | - | pass |  |
| `v21.authorization.clear_cache` | clear_cache | pass |  |
| `v21.authorization.clear_cache_refused` | clear_cache | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.contract_refused` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.get_local_list_version` | get_local_list_version | pass |  |
| `v21.authorization.group_token_stops` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.local_list_blocked` | send_local_list_blocked | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.local_list_emptied` | send_local_list_empty | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.local_list_full` | send_local_list_full | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.local_list_group` | send_local_list_group | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.local_list_remove` | send_local_list_remove | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.local_list_update` | send_local_list_differential | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.master_stops_all` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.master_stops_one` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.authorization.start_without_authorize` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.availability.connector_busy` | change_connector_inoperative, change_connector_operative | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.availability.connector_cycle` | change_connector_inoperative, change_connector_operative | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.availability.evse_busy` | change_availability_inoperative, change_availability_operative | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.availability.heartbeat` | - | pass |  |
| `v21.availability.lock_failure` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.availability.meter_values_outside_transaction` | - | pass |  |
| `v21.availability.station_busy` | change_station_inoperative, change_station_operative | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.availability.station_cycle` | change_station_inoperative, change_station_operative | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.availability.status_notification` | - | pass |  |
| `v21.availability.status_notification_cycle` | - | pass |  |
| `v21.certificates.delete` | list_manufacturer_root, delete_certificate | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.delete_failed` | list_manufacturer_root, delete_certificate | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.install_csms_root` | install_csms_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.install_failed` | install_csms_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.install_manufacturer_root` | install_manufacturer_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.install_mo_root` | install_mo_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.install_v2g_root` | install_v2g_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.list_all` | list_all_certificates | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.list_csms_root` | list_csms_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.list_manufacturer_root` | list_manufacturer_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.list_mo_root` | list_mo_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.list_none_found` | list_csms_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.list_two_types` | list_two_certificate_types | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.list_v2g_chain` | list_v2g_chain | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.certificates.list_v2g_root` | list_v2g_root | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.connection.reconnect_reboot` | - | pass |  |
| `v21.cost.final_total` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.cost.running_total` | cost_updated | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.customer_data.by_certificate` | clear_and_report_customer_certificate | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.customer_data.by_identifier` | clear_and_report_customer_id | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.customer_data.cleared_and_reported` | clear_and_report_customer | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.customer_data.cleared_silently` | clear_customer | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.customer_data.nothing_to_clear` | clear_and_report_customer | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.customer_data.nothing_to_report` | report_customer | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.customer_data.refused` | report_customer | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.customer_data.reported` | report_customer | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.diagnostics.firmware_status_notification` | - | pass |  |
| `v21.diagnostics.get_log` | get_log | pass |  |
| `v21.diagnostics.log_refused` | get_log | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.diagnostics.log_replaced` | get_log | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.diagnostics.log_status_notification` | - | pass |  |
| `v21.diagnostics.security_log` | get_security_log | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.clear_unknown` | clear_display_message | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.list_all` | set_display_message, get_display_messages_all | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.list_by_id` | set_display_message, get_display_messages_by_id | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.list_by_priority` | set_display_message, get_display_messages_by_priority | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.list_by_state` | set_display_message_state, get_display_messages_by_state | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.list_no_match` | get_display_messages_by_id | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.list_none` | get_display_messages_all | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.message_cleared` | set_display_message, clear_display_message | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.message_for_state` | set_display_message_state | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.message_for_transaction` | set_display_message_transaction | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.message_refused` | set_display_message, set_display_message_state | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.message_replaced` | set_display_message | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.message_scheduled` | set_display_message_scheduled | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.message_scheduled_transaction` | set_display_message_scheduled_transaction | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.message_set` | set_display_message | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.display.transaction_unknown` | set_display_message_transaction | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.certificate_invalid` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.certificate_revoked` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.download_failed` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.download_scheduled` | update_firmware_download_later | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.install_scheduled` | update_firmware_install_later | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.installation_failed` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.installed` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.not_replaced` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.publish_checksum_invalid` | publish_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.publish_download_failed` | publish_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.publish_failed` | publish_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.published` | publish_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.replaced` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.signature_invalid` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.unpublish_refused` | publish_firmware, unpublish_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.unpublished` | publish_firmware, unpublish_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.verification_failed` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.firmware.waits_for_transaction` | update_firmware | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.metering.clock_at_end` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.metering.clock_during_transaction` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.metering.clock_signed` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.metering.sampled_at_start` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.metering.sampled_evse_unknown` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.metering.sampled_signed` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.alert_cleared_after_reboot` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.alert_without_value` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.base` | set_monitoring_base | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.clear_error` | clear_variable_monitoring | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.clear_refused` | clear_variable_monitoring | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.level` | set_monitoring_level | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.level_refused` | set_monitoring_level | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.periodic` | set_variable_monitoring_periodic | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.report_all` | get_monitoring_report_all | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.report_by_both` | get_monitoring_report_both | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.report_by_criteria` | get_monitoring_report_criteria | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.report_by_variable` | get_monitoring_report_variable | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.set_many` | set_variable_monitoring_many | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.monitoring.set_one` | set_variable_monitoring | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.boot_accepted` | - | pass |  |
| `v21.provisioning.change_availability` | change_availability_inoperative, change_availability_operative | pass |  |
| `v21.provisioning.data_transfer_from_csms` | data_transfer | pass |  |
| `v21.provisioning.data_transfer_unknown_vendor` | - | pass |  |
| `v21.provisioning.get_base_report` | get_base_report | pass |  |
| `v21.provisioning.get_composite_schedule` | get_composite_schedule | pass |  |
| `v21.provisioning.get_variables` | get_variables | pass |  |
| `v21.provisioning.get_variables_many` | get_variables_many | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.network_profile` | set_network_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.network_profile_failed` | set_network_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.report_configuration` | get_report_configuration | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.report_custom` | get_report_custom | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.report_full` | get_report_full | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.report_summary` | get_base_report | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.reset_evse` | reset_evse_on_idle | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.reset_evse_immediate` | reset_evse_immediate | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.reset_evse_waits` | reset_evse_on_idle | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.reset_on_idle` | reset_on_idle | pass |  |
| `v21.provisioning.reset_waits_for_transaction` | reset_on_idle | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.provisioning.reset_with_transaction` | reset_with_transaction | pass |  |
| `v21.provisioning.set_variables` | set_variables | pass |  |
| `v21.provisioning.set_variables_many` | set_variables_many | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.request_start` | request_start | pass |  |
| `v21.remote_control.request_start_authorize` | request_start | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.request_start_no_plug` | request_start | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.request_start_unplugged` | request_start | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.request_stop` | request_stop | pass |  |
| `v21.remote_control.trigger_firmware_status` | trigger_firmware_status | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.trigger_heartbeat` | trigger_heartbeat | pass |  |
| `v21.remote_control.trigger_log_status` | trigger_log_status | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.trigger_meter_values` | trigger_meter_values | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.trigger_meter_values_all` | trigger_meter_values_all | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.trigger_not_implemented` | trigger_heartbeat | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.trigger_status_notification` | trigger_status_notification | pass |  |
| `v21.remote_control.trigger_status_occupied` | trigger_status_notification | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.trigger_transaction_event` | trigger_transaction_event | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.trigger_transaction_event_all` | trigger_transaction_event_all | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.remote_control.unlock_connector` | unlock_connector | pass |  |
| `v21.reservation.any_evse` | reserve_now_station | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.reservation.cancelled` | reserve_now, cancel_reservation | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.reservation.connector_type` | reserve_now_connector_type | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.reservation.expired` | reserve_now_short | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.reservation.refused` | reserve_now | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.reservation.removed_on_fault` | reserve_now | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.reservation.used` | reserve_now | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.reservation.used_by_group` | reserve_now_parent | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.rpc.custom_data` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.rpc.malformed_frame` | - | deviation | CitrineOS answers the truncated frame with an InternalError CallError. The scenario accepts the format and protocol error codes (OCPP-J 4.2.3). Recorded in [known_deviations.yaml](../nightly/known_deviations.yaml). |
| `v21.rpc.unknown_action` | - | pass |  |
| `v21.rpc.unknown_message_type` | - | pass |  |
| `v21.rpc.unsolicited_call_result` | - | pass |  |
| `v21.security.security_event_notification` | - | pass |  |
| `v21.smart_charging.cleared_by_criteria` | clear_charging_profile_criteria | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.cleared_by_id` | set_default_profile, clear_charging_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.composite_schedule` | get_composite_schedule | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.composite_schedule_station` | get_composite_schedule_station | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.csms_renegotiates` | set_transaction_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.csms_renegotiates_needs` | set_transaction_profile | deviation | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.default_profile` | set_default_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.default_profile_all` | set_default_profile_all | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.ev_renegotiates` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.ev_schedule` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.ev_schedule_over_limit` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.external_limit` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.external_limit_reported` | get_charging_profiles_by_source | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.external_limit_transaction` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.nothing_to_clear` | clear_charging_profile_criteria | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.profile_refused` | set_transaction_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.profile_replaced` | set_default_profile, replace_default_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.profiles_by_id` | get_charging_profiles_by_id | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.profiles_by_source` | get_charging_profiles_by_source | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.profiles_of_evse` | get_charging_profiles_evse | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.profiles_of_evse_level` | get_charging_profiles_evse_level | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.profiles_of_station` | get_charging_profiles_station | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.recurring_profile` | set_recurring_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.start_with_profile` | request_start_with_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.station_maximum` | set_default_profile, set_station_max_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.smart_charging.transaction_profile` | set_transaction_profile | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.ev_not_ready` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.sequence_restarts` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.start_authorized` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.start_data_signed` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.start_energy_transfer` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.start_parking_bay` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.start_power_path_closed` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.status_ended_queued` | get_transaction_status | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.status_ongoing` | get_transaction_status | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.status_ongoing_queued` | get_transaction_status | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.status_station` | get_transaction_status_all | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.status_station_queued` | get_transaction_status_all | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.stop_connect_timeout` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.stop_deauthorized_on_unplug` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.stop_energy_ended` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.stop_ev_suspended` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.stop_parking_bay_left` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.stop_power_path_opened` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.stop_token_refused` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.stop_unplugged_at_ev` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.stop_unplugged_at_station` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.token_before_cable` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |
| `v21.transactions.transaction_full` | - | pass |  |
| `v21.transactions.transaction_invalid_token` | - | pass |  |
| `v21.transactions.transaction_meter_values` | - | pass |  |
| `v21.transactions.unplug_and_resume` | - | pass | Carried over from the 2.0.1 table; waits for a 2.1 run. |

## An earlier OCPP 1.6 run through the local adapter

An earlier run of the `ocpp-cp-simulator` adapter covered the 35 OCPP 1.6 scenarios that existed
then, against the same SteVe: 35 of 35 pass, in 33 seconds, with the daemon image `ghcr.io/shiv3/ocpp-cp-simulator:latest` (version
`acbecfa-dev`) on the same Docker network as SteVe.

The same adapter ran the 35 OCPP 2.0.1 scenarios that existed then against CitrineOS 2.1.0 on 2026-12-21, with the same profile as the first run. The summary line:

```
34 passed, 1 failed, 0 warnings, 0 skipped in 43.8s
```

The failure is the `v201.rpc.malformed_frame` deviation above, so the results match the SimItNow run. The run first stopped after 17 scenarios with a refused connect (see the note below on a CitrineOS id that is still connected); the adapter now retries it.

## Message count

How to read the counts is in [nightly/README.md](../nightly/README.md#reading-the-message-count-of-a-full-run).

| OCPP | Messages in one full run | How it was read |
| --- | --- | --- |
| 1.6 | not measured | SteVe keeps no per-frame record, and the simulator account counter was not read. |
| 2.1 | not measured | Not read: the CitrineOS database was shared with other runs under other ids. |
| 2.0.1 | not measured | The CitrineOS database held frames from earlier rehearsals under the same id, so its count would mix runs. The 16-scenario run of 2026-12-01 stored 218 frames (`nightly/citrineos/count_messages.sh`). |

## Notes

### Setup that works around a missing API

| Central system | Gap | How the rig handles it |
| --- | --- | --- |
| SteVe | No REST call adds a charge point. SteVe refuses a station it does not know. | `nightly/steve/seed.sh` fills in the admin page's own form. A SteVe upgrade that changes the form breaks the script. |
| CitrineOS | No REST call adds an identifier token. | `nightly/citrineos/seed.sh` inserts the row with SQL. A schema change breaks it. |
| CitrineOS | It checks the format of an ISO14443 token (8 or 14 hexadecimal characters) and answers a malformed one with an error, not a refusal. | The profile uses hexadecimal tokens. |

### Behavior to know about

| Central system | Scenario | Note |
| --- | --- | --- |
| CitrineOS 2.1.0 | Any scenario after the first | CitrineOS rejects a connection for an id it still sees as connected, which lasts from about half a second to about five seconds after the previous station closes. A fast reconnect can come back as HTTP 401 (the local daemon reports it as a failed upgrade, `Expected 101 status code`). Both adapters retry a refusal of that kind for an id they released themselves, within their settle timeout (5 seconds for `simitnow`, 15 for `ocpp-cp-simulator`), so a run over a fast local network passes. |
| SteVe 3.15.0 | `v16.core.get_configuration` and others | SteVe sends a GetConfiguration of its own when a station connects. The suite ignores calls that arrived before a hook ran, so it does not count. |
| Both | Hook scenarios | A CitrineOS REST call returns when the call is sent, and a SteVe one when the station has answered. Neither waits longer than the 30 seconds a hook may take. |
