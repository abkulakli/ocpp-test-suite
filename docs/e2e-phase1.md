# End-to-end results, phase 1

SteVe and CitrineOS are two examples. They show that the suite works with any central system that speaks the OCPP version under test. They are not a conformance gate, and no issues were filed upstream. SimItNow is the default simulator and drove both runs.

**Run date:** 2026-12-01. One run per OCPP version, by hand, through an ngrok tunnel, with the `simitnow` adapter (SimItNow API v1.59.0). The steps are in [nightly/README.md](../nightly/README.md).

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

16 of 16 pass, in 42 seconds.

| Scenario | Hook | Result | Deviation or reason |
| --- | --- | --- | --- |
| `v16.connection.reconnect_reboot` | - | pass |  |
| `v16.core.authorize_invalid` | - | pass |  |
| `v16.core.authorize_valid` | - | pass |  |
| `v16.core.boot_accepted` | - | pass |  |
| `v16.core.change_configuration` | change_configuration | pass |  |
| `v16.core.get_configuration` | get_configuration | pass |  |
| `v16.core.heartbeat` | - | pass |  |
| `v16.core.remote_start` | remote_start | pass |  |
| `v16.core.remote_stop` | remote_stop | pass |  |
| `v16.core.reset_hard` | reset_hard | pass |  |
| `v16.core.reset_soft` | reset_soft | pass |  |
| `v16.core.status_notification` | - | pass |  |
| `v16.core.transaction_full` | - | pass |  |
| `v16.remote_trigger.trigger_status_notification` | trigger_status_notification | pass |  |
| `v16.rpc.malformed_frame` | - | pass |  |
| `v16.rpc.unknown_action` | - | pass |  |

## Results: OCPP 2.0.1 on CitrineOS 2.1.0

15 of 16 pass and 1 is a deviation, in 40 seconds.

| Scenario | Hook | Result | Deviation or reason |
| --- | --- | --- | --- |
| `v201.authorization.authorize_invalid` | - | pass |  |
| `v201.authorization.authorize_valid` | - | pass |  |
| `v201.availability.heartbeat` | - | pass |  |
| `v201.availability.status_notification` | - | pass |  |
| `v201.connection.reconnect_reboot` | - | pass |  |
| `v201.provisioning.boot_accepted` | - | pass |  |
| `v201.provisioning.get_variables` | get_variables | pass |  |
| `v201.provisioning.reset_on_idle` | reset_on_idle | pass |  |
| `v201.provisioning.reset_with_transaction` | reset_with_transaction | pass |  |
| `v201.provisioning.set_variables` | set_variables | pass |  |
| `v201.remote_control.request_start` | request_start | pass |  |
| `v201.remote_control.request_stop` | request_stop | pass |  |
| `v201.remote_control.trigger_status_notification` | trigger_status_notification | pass |  |
| `v201.rpc.malformed_frame` | - | deviation | CitrineOS answers the truncated frame with an InternalError CallError. The scenario accepts the format and protocol error codes (OCPP-J 4.2.3). Recorded in [known_deviations.yaml](../nightly/known_deviations.yaml). |
| `v201.rpc.unknown_action` | - | pass |  |
| `v201.transactions.transaction_full` | - | pass |  |

## Message count

One full run per OCPP version. How to read the counts is in [nightly/README.md](../nightly/README.md#reading-the-message-count-of-a-full-run).

| OCPP | Messages in one full run | How it was read |
| --- | --- | --- |
| 1.6 | not measured | SteVe keeps no per-frame record, and the simulator account counter was not read. A local rehearsal saw about 176 frames. |
| 2.0.1 | 218 | CitrineOS stored 218 frames, both directions (`nightly/citrineos/count_messages.sh`). |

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
| CitrineOS 2.1.0 | Any scenario after the first | CitrineOS rejects a connection for an id it still sees as connected, which lasts about half a second after the previous station closes. A very fast reconnect can come back as HTTP 401. The simulator's own delay between scenarios decides. This did not occur in the run. |
| SteVe 3.15.0 | `v16.core.get_configuration` and others | SteVe sends a GetConfiguration of its own when a station connects. The suite ignores calls that arrived before a hook ran, so it does not count. |
| Both | Hook scenarios | A CitrineOS REST call returns when the call is sent, and a SteVe one when the station has answered. Neither waits longer than the 30 seconds a hook may take. |
