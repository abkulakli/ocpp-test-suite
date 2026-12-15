# End-to-end results, phase 1

SteVe and CitrineOS are two examples. They show that the suite works with any central system that speaks the OCPP version under test. They are not a conformance gate, and no issues were filed upstream. SimItNow drove both runs.

**Run date:** 2026-12-15. One run per OCPP version, by hand, with the `simitnow` adapter (SimItNow API v1.65.1). The SimItNow stack and the central system ran on one Docker network, so no tunnel was needed. The steps are in [nightly/README.md](../nightly/README.md).

## What the run records

For every scenario the outcome is one of:

- **pass**;
- **deviation**: the scenario fails because the central system behaves differently from what the scenario accepts. It is listed in [nightly/known_deviations.yaml](../nightly/known_deviations.yaml) with the reason;
- **not drivable**: the central system cannot do what the scenario needs, with the reason.

| OCPP | Central system | Version | Where |
| --- | --- | --- | --- |
| 1.6J | SteVe | 3.15.0 | `nightly/steve/` |
| 2.0.1 | CitrineOS | 2.1.0 | `nightly/citrineos/` |

SteVe speaks OCPP 1.2, 1.5 and 1.6 only, so the 2.0.1 scenarios are not drivable on it. CitrineOS also serves OCPP 1.6, but the rig carries no OCPP 1.6 hooks for it. Each version therefore runs on one central system.

## Results: OCPP 1.6 on SteVe 3.15.0

35 of 35 pass, in 44 seconds.

| Scenario | Hook | Result | Deviation or reason |
| --- | --- | --- | --- |
| `v16.connection.reconnect_reboot` | - | pass |  |
| `v16.core.authorize_invalid` | - | pass |  |
| `v16.core.authorize_valid` | - | pass |  |
| `v16.core.boot_accepted` | - | pass |  |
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
| `v16.core.meter_values_outside_transaction` | - | pass |  |
| `v16.core.remote_start` | remote_start | pass |  |
| `v16.core.remote_stop` | remote_stop | pass |  |
| `v16.core.reserve_now` | reserve_now | pass |  |
| `v16.core.reset_hard` | reset_hard | pass |  |
| `v16.core.reset_soft` | reset_soft | pass |  |
| `v16.core.start_transaction_invalid_tag` | - | pass |  |
| `v16.core.status_notification` | - | pass |  |
| `v16.core.status_notification_cycle` | - | pass |  |
| `v16.core.status_notification_fault` | - | pass |  |
| `v16.core.stop_transaction_minimal` | - | pass |  |
| `v16.core.transaction_full` | - | pass |  |
| `v16.core.unlock_connector` | unlock_connector | pass |  |
| `v16.remote_trigger.trigger_heartbeat` | trigger_heartbeat | pass |  |
| `v16.remote_trigger.trigger_status_notification` | trigger_status_notification | pass |  |
| `v16.rpc.malformed_frame` | - | pass |  |
| `v16.rpc.unknown_action` | - | pass |  |
| `v16.rpc.unknown_message_type` | - | pass |  |
| `v16.rpc.unsolicited_call_result` | - | pass |  |

## Results: OCPP 2.0.1 on CitrineOS 2.1.0

34 of 35 pass and 1 is a deviation, in 80 seconds.

| Scenario | Hook | Result | Deviation or reason |
| --- | --- | --- | --- |
| `v201.authorization.authorize_invalid` | - | pass |  |
| `v201.authorization.authorize_valid` | - | pass |  |
| `v201.authorization.clear_cache` | clear_cache | pass |  |
| `v201.authorization.get_local_list_version` | get_local_list_version | pass |  |
| `v201.availability.heartbeat` | - | pass |  |
| `v201.availability.meter_values_outside_transaction` | - | pass |  |
| `v201.availability.status_notification` | - | pass |  |
| `v201.availability.status_notification_cycle` | - | pass |  |
| `v201.connection.reconnect_reboot` | - | pass |  |
| `v201.diagnostics.firmware_status_notification` | - | pass |  |
| `v201.diagnostics.get_log` | get_log | pass |  |
| `v201.diagnostics.log_status_notification` | - | pass |  |
| `v201.provisioning.boot_accepted` | - | pass |  |
| `v201.provisioning.change_availability` | change_availability_inoperative, change_availability_operative | pass |  |
| `v201.provisioning.data_transfer_from_csms` | data_transfer | pass |  |
| `v201.provisioning.data_transfer_unknown_vendor` | - | pass |  |
| `v201.provisioning.get_base_report` | get_base_report | pass |  |
| `v201.provisioning.get_composite_schedule` | get_composite_schedule | pass |  |
| `v201.provisioning.get_variables` | get_variables | pass |  |
| `v201.provisioning.reset_on_idle` | reset_on_idle | pass |  |
| `v201.provisioning.reset_with_transaction` | reset_with_transaction | pass |  |
| `v201.provisioning.set_variables` | set_variables | pass |  |
| `v201.remote_control.request_start` | request_start | pass |  |
| `v201.remote_control.request_stop` | request_stop | pass |  |
| `v201.remote_control.trigger_heartbeat` | trigger_heartbeat | pass |  |
| `v201.remote_control.trigger_status_notification` | trigger_status_notification | pass |  |
| `v201.remote_control.unlock_connector` | unlock_connector | pass |  |
| `v201.rpc.malformed_frame` | - | deviation | CitrineOS answers the truncated frame with an InternalError CallError. The scenario accepts the format and protocol error codes (OCPP-J 4.2.3). Recorded in [known_deviations.yaml](../nightly/known_deviations.yaml). |
| `v201.rpc.unknown_action` | - | pass |  |
| `v201.rpc.unknown_message_type` | - | pass |  |
| `v201.rpc.unsolicited_call_result` | - | pass |  |
| `v201.security.security_event_notification` | - | pass |  |
| `v201.transactions.transaction_full` | - | pass |  |
| `v201.transactions.transaction_invalid_token` | - | pass |  |
| `v201.transactions.transaction_meter_values` | - | pass |  |

## The same OCPP 1.6 run through the local adapter

The `ocpp-cp-simulator` adapter ran the 35 OCPP 1.6 scenarios against the same SteVe: 35 of 35
pass, in 33 seconds, with the daemon image `ghcr.io/shiv3/ocpp-cp-simulator:latest` (version
`acbecfa-dev`) on the same Docker network as SteVe. The OCPP 2.0.1 scenarios have no result through this adapter yet.

## Message count

How to read the counts is in [nightly/README.md](../nightly/README.md#reading-the-message-count-of-a-full-run).

| OCPP | Messages in one full run | How it was read |
| --- | --- | --- |
| 1.6 | not measured | SteVe keeps no per-frame record, and the simulator account counter was not read. |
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
| CitrineOS 2.1.0 | Any scenario after the first | CitrineOS rejects a connection for an id it still sees as connected, which lasts about half a second after the previous station closes. A very fast reconnect can come back as HTTP 401. The `simitnow` adapter retries a refusal of that kind (401, 403, 429 or 503) for an id it released itself, within its settle timeout, so a run over a fast local network passes. |
| SteVe 3.15.0 | `v16.core.get_configuration` and others | SteVe sends a GetConfiguration of its own when a station connects. The suite ignores calls that arrived before a hook ran, so it does not count. |
| Both | Hook scenarios | A CitrineOS REST call returns when the call is sent, and a SteVe one when the station has answered. Neither waits longer than the 30 seconds a hook may take. |
