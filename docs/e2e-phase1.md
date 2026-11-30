# End-to-end results, phase 1

**Status: not run yet.** No scenario has been run against a real central system through the default simulator. Every "Result" cell below says "not run". The rig and the runbook are ready: see [nightly/README.md](../nightly/README.md).

The run needs the simulator's API deployed and an API key set by its owner, because the simulator connects to the central system from the cloud. Until the run is done and this page holds its results, review finding I1 in [reviews-phase1.md](reviews-phase1.md) stays open.

## What the run does

Each OCPP version runs once against one open-source central system, by hand, through a tunnel. For every scenario the outcome is one of:

- **pass**;
- **deviation**: the scenario fails because the central system behaves differently from the specification. It is listed in [nightly/known_deviations.yaml](../nightly/known_deviations.yaml) with an upstream issue link;
- **not drivable**: the central system cannot do what the scenario needs, with the reason.

Every scenario has to end as pass on at least one central system, or be listed as a deviation or as not drivable.

| OCPP | Central system | Version | Where |
| --- | --- | --- | --- |
| 1.6J | SteVe | 3.15.0 | `nightly/steve/` |
| 2.0.1 | CitrineOS | 2.1.0 | `nightly/citrineos/` |

## Results: OCPP 1.6 on SteVe 3.15.0

| Scenario | Hook | Result | Deviation or reason |
| --- | --- | --- | --- |
| `v16.connection.reconnect_reboot` | - | not run |  |
| `v16.core.authorize_invalid` | - | not run |  |
| `v16.core.authorize_valid` | - | not run |  |
| `v16.core.boot_accepted` | - | not run |  |
| `v16.core.change_configuration` | change_configuration | not run |  |
| `v16.core.get_configuration` | get_configuration | not run |  |
| `v16.core.heartbeat` | - | not run |  |
| `v16.core.remote_start` | remote_start | not run |  |
| `v16.core.remote_stop` | remote_stop | not run |  |
| `v16.core.reset_hard` | reset_hard | not run |  |
| `v16.core.reset_soft` | reset_soft | not run |  |
| `v16.core.status_notification` | - | not run |  |
| `v16.core.transaction_full` | - | not run |  |
| `v16.remote_trigger.trigger_status_notification` | trigger_status_notification | not run |  |
| `v16.rpc.malformed_frame` | - | not run |  |
| `v16.rpc.unknown_action` | - | not run |  |

## Results: OCPP 2.0.1 on CitrineOS 2.1.0

| Scenario | Hook | Result | Deviation or reason |
| --- | --- | --- | --- |
| `v201.authorization.authorize_invalid` | - | not run |  |
| `v201.authorization.authorize_valid` | - | not run |  |
| `v201.availability.heartbeat` | - | not run |  |
| `v201.availability.status_notification` | - | not run |  |
| `v201.connection.reconnect_reboot` | - | not run |  |
| `v201.provisioning.boot_accepted` | - | not run |  |
| `v201.provisioning.get_variables` | get_variables | not run |  |
| `v201.provisioning.reset_on_idle` | reset_on_idle | not run |  |
| `v201.provisioning.reset_with_transaction` | reset_with_transaction | not run |  |
| `v201.provisioning.set_variables` | set_variables | not run |  |
| `v201.remote_control.request_start` | request_start | not run |  |
| `v201.remote_control.request_stop` | request_stop | not run |  |
| `v201.remote_control.trigger_status_notification` | trigger_status_notification | not run |  |
| `v201.rpc.malformed_frame` | - | not run | Risk: in a local rehearsal CitrineOS answered a truncated frame with an InternalError CallError, not one of the error codes the scenario accepts. Expected to fail; if it does, record it as a deviation. |
| `v201.rpc.unknown_action` | - | not run |  |
| `v201.transactions.transaction_full` | - | not run |  |

## Message count

Not measured yet. One full run per OCPP version, read as described in [nightly/README.md](../nightly/README.md#reading-the-message-count-of-a-full-run).

| OCPP | Messages in one full run | How it was read |
| --- | --- | --- |
| 1.6 | not measured | |
| 2.0.1 | not measured | |

## Expected before the run

These come from reading each central system's documentation and API, and from starting both of them. They are expectations, not results.

### Not drivable, or not run, on one of the two

| Central system | Scenarios | Status | Reason |
| --- | --- | --- | --- |
| SteVe 3.15.0 | All sixteen OCPP 2.0.1 scenarios | not drivable | SteVe speaks OCPP 1.2, 1.5 and 1.6 only. These scenarios are covered on CitrineOS. |
| CitrineOS 2.1.0 | The OCPP 1.6 scenarios | not run | CitrineOS also serves OCPP 1.6, but the rig carries no OCPP 1.6 hooks for it. These scenarios are covered on SteVe. |

Every action the hooks need has an API call on its central system, so no hook scenario is expected to be undrivable on the central system that runs its OCPP version. The reachable hooks were tested against a connected throwaway station: SteVe through its REST API, CitrineOS through its REST API.

### Setup that works around a missing API

| Central system | Gap | How the rig handles it |
| --- | --- | --- |
| SteVe | No REST call adds a charge point. SteVe refuses a station it does not know. | `nightly/steve/seed.sh` fills in the admin page's own form. A SteVe upgrade that changes the form breaks the script. |
| CitrineOS | No REST call adds an identifier token. | `nightly/citrineos/seed.sh` inserts the row with SQL. A schema change breaks it. |
| CitrineOS | It checks the format of an ISO14443 token (8 or 14 hexadecimal characters) and answers a malformed one with an error, not a refusal. | The profile uses hexadecimal tokens. |

### Things to watch during the run

| Central system | Scenario | What to expect |
| --- | --- | --- |
| CitrineOS 2.1.0 | `v201.rpc.malformed_frame` | A truncated frame was answered with an InternalError CallError in a local rehearsal. The scenario accepts a format or protocol error code. Expect a fail and, if it holds, a deviation entry with an upstream issue. |
| CitrineOS 2.1.0 | Any scenario after the first | CitrineOS rejects a connection for an id it still sees as connected, which lasts about half a second after the previous station closes. The simulator creates a new station for each scenario, so a very fast reconnect can come back as HTTP 401. The simulator's own delay between scenarios decides. |
| SteVe 3.15.0 | `v16.core.get_configuration` and others | SteVe sends a GetConfiguration of its own when a station connects. The suite ignores calls that arrived before a hook ran, so this should not count. |
| Both | Hook scenarios | A CitrineOS REST call returns when the call is sent, and a SteVe one when the station has answered. Neither waits longer than the 30 seconds a hook may take. |
