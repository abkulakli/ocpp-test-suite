# The profile file

A profile describes the station the suite simulates and the CSMS it talks to. Pass it with `ocpp-test run --profile ocpp-test.yaml`. The suite never looks for a profile on its own; without `--profile` every key has its default.

[examples/ocpp-test.yaml](../examples/ocpp-test.yaml) is a complete file to copy. Unknown keys are a setup error, also inside `station`, so a typo cannot go unnoticed. `id_tokens` is the one free-form map: its names are up to you.

## Keys

Where this page names a `v201.` scenario, what it says also holds for its `v21.` twin, unless it says otherwise.

| Key | Default | Meaning |
| --- | --- | --- |
| `station` | vendor `OpenOCPPTest`, model `VirtualCP`, serial `OTS-0001` | Identity sent in the registration message. Set `vendor`, `model` and `serial`; keys you leave out keep the default. |
| `id_tokens` | none | Named identifier tokens. `valid` and `invalid` are the main two; `expired`, `blocked`, `sibling`, `master` and `no_credit` are optional. See below. |
| `id_token_type` | `ISO14443` | The `type` of every `idToken` the OCPP 2.0.1 and 2.1 scenarios send, except the contract token of `v201.authorization.contract_refused`, which is always `eMAID`. One of `Central`, `eMAID`, `ISO14443`, `ISO15693`, `KeyCode`, `Local`, `MacAddress`, `NoAuthorization`. OCPP 1.6 has no token types and ignores it. |
| `connector_id` | `1` | Connector the scenarios use. |
| `evse_id` | `1` | EVSE the OCPP 2.0.1 and 2.1 scenarios use. |
| `second_evse_id` | none | A second EVSE your CSMS accepts beside `evse_id`, a number from 1 up that differs from `evse_id`. OCPP 2.0.1 and 2.1 scenarios that need two EVSEs are skipped without it. |
| `features` | none | The optional parts of OCPP 2.0.1 and 2.1 your CSMS implements, a list of names. See below. |
| `expected_boot_status` | `Accepted` | The registration status that counts as success. See below. |
| `default_timeout` | `5` | Seconds a step waits for the CSMS to answer when the scenario sets no limit. |
| `hooks` | none | Trigger hooks, by name. See below. |
| `hooks_timeout` | `30` | Seconds a hook may run before it is killed and the scenario fails. |
| `security_profile` | `0` | OCPP security profile of the connection, 0 to 3. `--security-profile` takes 0 to 2 and overrides it; 3 can only be set here. The Basic auth password is never a profile key: pass it with `--password` or the `OCPP_TEST_PASSWORD` environment variable. |

A scenario lists what it needs in `requires` (for example `id_token.valid` or `hooks.remote_start`). If a key is missing, the scenario is skipped and the report says which one.

## Identifier tokens

Every value in `id_tokens` must be a non-empty string. You may add names of your own for custom scenarios, which read them as `{{id_token.<name>}}`.

The scenarios compare a token exactly as written, so write each one in the letter case your CSMS sends.

`id_tokens.valid` is a token your CSMS accepts. The authorization and transaction scenarios use it.

`id_tokens.invalid` must be a token your CSMS will refuse. The authorize-invalid scenario passes when the CSMS answers with one of these statuses:

- OCPP 1.6: `Invalid`, `Blocked` or `Expired`.
- OCPP 2.0.1 and 2.1: `Invalid`, `Unknown`, `Blocked` or `Expired`.

Any other status, `Accepted` included, fails the scenario. Pick a string that cannot belong to a real user.

Five more names are optional. A scenario that requires one of them is skipped when it is not set.

- `id_tokens.expired` is a token your CSMS knows and answers as `Expired`. In OCPP 2.0.1 and 2.1 that is the `status` in the `idTokenInfo` of the Authorize answer.
- `id_tokens.blocked` is a token your CSMS knows and answers as `Blocked`, in the same place. A TransactionEvent that carries it gets the same status.
- `id_tokens.sibling` is a second accepted token of the same group as `valid`.
  - In OCPP 1.6 the two share a parent id, and the CSMS returns it in its Authorize answer for the token. The group reservation scenario uses it.
  - In OCPP 2.0.1 and 2.1 the two share a group: the CSMS answers Authorize with `Accepted` and the same `groupIdToken` for both.

  Leave `sibling` out when your CSMS has no groups or does not return the group, and the scenarios that need it are skipped.
- `id_tokens.master` (OCPP 2.0.1 and 2.1) is an accepted token of a group that may stop any transaction; the CSMS answers it with `Accepted` and a group id. It is a different group from the one of `valid`, because tokens of a master group cannot start a transaction. The scenario that stops two transactions also needs `id_tokens.sibling` and `second_evse_id`.
- `id_tokens.no_credit` (OCPP 2.1) is the token of a prepaid account with nothing left on it. The CSMS answers its Authorize with `NoCredit` and sets `cacheExpiryDateTime`, so that the station does not cache the answer (C17.FR.02).

OCPP 2.0.1 reads the same `id_tokens` as 1.6. OCPP 2.1 reads them too. With only `valid` and `invalid`, 47 of the 218 OCPP 2.0.1 scenarios run, and 50 of the 261 OCPP 2.1 ones; the others need a hook, a feature or another token. `expired`, `blocked` and `sibling` values that a profile already sets for 1.6 are used by the 2.0.1 and 2.1 scenarios too. When your CSMS answers them differently from one version to another, keep a profile for each.

## Optional features

OCPP 2.0.1 and 2.1 let a CSMS leave some parts out. `features` names the ones yours has, so the suite does not fail a CSMS for a part it never offered. A scenario that requires `features.<name>` is skipped when the name is not in the list.

```yaml
features: [ev_schedules, total_cost]
```

- `external_limits`: the CSMS takes NotifyChargingLimit and ClearedChargingLimit from the station. In the three `v201.smart_charging.external_limit` scenarios the station reports a limit of 10 A from the limit source `EMS` for `evse_id`, with `isGridCritical` `false` and a schedule of one period, and later that the limit is lifted. Your CSMS has to answer each of the two messages within `default_timeout` seconds; the answers carry no fields. It may ask for the profiles, set one or clear one on its own, and the station accepts that. `external_limit_transaction` does this while a transaction runs, needs `id_tokens.valid` and sends a TransactionEvent with `triggerReason` `ChargingRateChanged` after each. `external_limit_reported` also runs the hook `get_charging_profiles_by_source` while the limit is in place, and the station reports the limit as a `ChargingStationExternalConstraints` profile.
- `ev_schedules`: the CSMS answers NotifyEVChargingNeeds by sending a SetChargingProfile, and takes NotifyEVChargingSchedule. See [vehicle schedules](#vehicle-schedules).
- `contract_tokens`: the CSMS checks contract certificates that are sent with Authorize. `v201.authorization.contract_refused` sends an invented eMAID, `DE-ABC-C12345678-8`, with invented certificate hash data whose responder host names end in `.invalid`. A CSMS may try to reach them. It has 30 seconds to answer with a token status other than `Accepted`.
- `total_cost`: the CSMS returns `totalCost` in its answer to the event that ends a transaction. `v201.cost.final_total` runs only with it. It needs `id_tokens.valid`. The station starts a transaction with a meter reading of 1000 Wh and ends it with 11000 Wh, and the answer to that last event has to carry `totalCost` (I03.FR.02). Any number passes, 0 too, which says that the transaction was free. The suite does not check the amount. In OCPP 2.1, `payment.cancelled` and `payment.central_cost` need it too. `payment.cancelled` assumes a tariff without a fixed fee per session, because its total has to be 0.
- `payment_terminal` (OCPP 2.1): the CSMS supports ad hoc payment through a payment terminal at the station. It accepts an `idToken` of type `DirectPayment` whose value it has never seen, the reference of the payment provider, takes NotifySettlement and validates VAT numbers. See [payment](#tariffs-limits-and-payment-in-ocpp-21).
- `der_control` (OCPP 2.1): the CSMS takes NotifyDERStartStop and NotifyDERAlarm. In `der.event` the station reports that a control with the id `OTS-DER-1` started, raises a `VoltWatt` alarm for `OverVoltage`, ends it and reports the control stopped. Your CSMS has to give each a valid answer, also for a control it never set. A CallError does not pass.
- `battery_swap` (OCPP 2.1): the CSMS takes BatterySwap. `battery_swap.completed` also needs `second_evse_id`, `id_tokens.valid` and the hook `request_battery_swap`. The station takes an empty battery into `evse_id` and hands a charged one out of `second_evse_id`, both under the `requestId` of your request, and reports the two slots with NotifyEvent. Your CSMS has to answer each message. A CSMS cannot refuse a battery in OCPP 2.1 without an extension, so only a valid answer is checked.

A name that is not on this list is a setup error. The same holds for an unknown `features.<name>` in the `requires` list of a scenario.

## Registration status

The suite assumes `expected_boot_status: Accepted` for the full set. Registration is a setup step: if the CSMS answers anything else, the run stops with a setup error, because nothing after it would mean much. A `Pending` answer is retried up to three times, waiting the interval the CSMS gave (between 1 and 30 seconds).

Set `Pending` or `Rejected` only for a run that targets the registration behaviour itself, for example with `--select boot`. The other scenarios assume a registered station, so keep `Accepted` for them.

## Trigger hooks

Some checks need your CSMS to start something: a remote start, a reset, a variable read. The suite has no way to make your CSMS do that, so you supply a shell command per action. When a scenario reaches its trigger step, the suite runs your command and then waits for the CSMS call that the command should cause.

Use a test CSMS: a hook may create state in the CSMS, for example a reservation, and that state can stay after the run.

`v16.core.reserve_now` leaves its reservation open, and `v16.reservation.reservation_cancel_refused` can leave one open even when it passes (so can other reservation scenarios when they fail). A CSMS may decline to send a second ReserveNow for that connector while one is open. The later reservation scenarios in the same run then fail although the CSMS is right. If your CSMS does not allow a second reservation, have every reservation hook (`reserve_now`, `reserve_now_short`, `reserve_now_station` and `reserve_now_parent`) first cancel or end the open one for the connector.

### Local lists

In `v16.local_list.list_version_unsupported` the station answers GetLocalListVersion with -1, and in `v16.local_list.local_list_unsupported` it answers SendLocalList with NotSupported. A CSMS that remembers either answer may refuse to send a list in a later scenario. In that case the `send_local_list_full` and `send_local_list_differential` hooks have to make the CSMS read the list version again, or reset what it stored about the station's local list support, before they send.

### Reservations and charging profiles

`v16.reservation.reservation_expired` waits 60 seconds in real time for the reservation of `reserve_now_short` to run out. A hook that reserves for longer makes the station free the connector early.

`v16.reservation.reservation_whole_station` reserves connector 0, which the station may only accept when it supports that. Leave out `reserve_now_station` for a CSMS that does not send ReserveNow for connector 0.

`v16.reservation.reservation_cancel_refused` has the station answer Rejected to a CancelReservation. The CSMS must still send the request for `OCPP_RESERVATION_ID`.

`v16.smart_charging.default_profile` leaves its default profile behind: in a full run `v16.smart_charging.clear_profile`, which clears the profile it sets itself, runs before it. A real station keeps that profile until something clears it.

```yaml
hooks:
  remote_start: >-
    curl -fsS -X POST https://csms.example.com/admin/remote-start
    -d "cp=$OCPP_CP_ID" -d "token=$OCPP_ID_TOKEN" -d "connector=$OCPP_CONNECTOR_ID"
```

### How a hook runs

- It runs where `ocpp-test` runs, not where the simulator runs. With pip that is your machine, so a hook can reach a CSMS on `localhost`. With the Docker image or the GitHub Action it runs inside the container, where `localhost` is the container itself and your files are only the ones you mounted or checked out. The images include `curl`; any other tool your hook needs has to be in the image.
- It runs with `sh -c`, in its own process group, with no standard input.
- It gets these environment variables, on top of your own:

  | Variable | Value |
  | --- | --- |
  | `OCPP_CP_ID` | The charge point id of the station (`--cp-id`). |
  | `OCPP_EVSE_ID` | `evse_id` from the profile. |
  | `OCPP_CONNECTOR_ID` | `connector_id` from the profile. |
  | `OCPP_ID_TOKEN` | `id_tokens.valid`, or empty when it is not set. |
  | `OCPP_TRANSACTION_ID` | The id of the transaction the scenario started, or empty when none has started. |
  | `OCPP_RESERVATION_ID` | The value the scenario captured under the name `reservation_id`, or empty. An id captured under another name does not reach the hook. |
  | `OCPP_CHARGING_PROFILE_ID` | The value captured under the name `charging_profile_id`, or empty. |
  | `OCPP_DISPLAY_MESSAGE_ID` | The value captured under the name `display_message_id`, or empty. |
  | `OCPP_MONITOR_ID` | The value captured under the name `monitor_id`, or empty. |
  | `OCPP_TARIFF_ID` | The value captured under the name `tariff_id`, the id of the tariff your CSMS sent, or empty. |

  For the charging profile, display message and monitor ids: a hook that sets something uses the id in the variable, or a new one when it is empty. A hook that clears uses the id it is given.

- It must exit with code 0 and finish within `hooks_timeout` seconds (30 by default). A non-zero exit, a start failure or a timeout fails the scenario, and the report shows the exit code and the end of stderr. A timed-out hook is killed together with its children.
- Exit 0 once the request has reached the station, whatever the station answered. The examples use `curl -f`, so that a wrong password or URL shows as a hook error. The exception is an admin API that answers a station's refusal with an HTTP error: the scenarios in which the station refuses then fail with a hook error. Let the hook accept that one status, here 409, and fail on everything else:

  ```sh
  code=$(curl -sS -o /dev/null -w '%{http_code}' -X POST "$URL") &&
  case $code in 2??|409) ;; *) echo "HTTP $code" >&2; false ;; esac
  ```

  Put your API's address in place of `$URL`.
- An `await` step after a trigger only counts CSMS calls that arrived after the hook started. A call the CSMS made earlier, after registration for example, cannot stand in for the one the hook is meant to cause.
- A hook may return as soon as your CSMS has accepted the request; the CSMS call can arrive after the hook exits. The suite waits up to 30 seconds for it.

### Hook names

OCPP 1.6:

| Hook | The CSMS should then send |
| --- | --- |
| `remote_start` | RemoteStartTransaction |
| `remote_stop` | RemoteStopTransaction for the running transaction |
| `reset_soft` | Reset of type `Soft` |
| `reset_hard` | Reset of type `Hard` |
| `get_configuration` | GetConfiguration |
| `change_configuration` | ChangeConfiguration |
| `trigger_status_notification` | TriggerMessage asking for a StatusNotification |
| `trigger_heartbeat` | TriggerMessage asking for a Heartbeat |
| `change_availability_inoperative` | ChangeAvailability of the connector with type `Inoperative` |
| `change_availability_operative` | ChangeAvailability of the connector with type `Operative` |
| `clear_cache` | ClearCache |
| `unlock_connector` | UnlockConnector for the connector |
| `data_transfer` | DataTransfer to the station |
| `get_local_list_version` | GetLocalListVersion |
| `reserve_now` | ReserveNow for the connector and `OCPP_ID_TOKEN` |
| `get_composite_schedule` | GetCompositeSchedule for the connector |
| `reserve_now_short` | ReserveNow for the connector and `OCPP_ID_TOKEN` whose expiry date is at most 60 seconds ahead |
| `reserve_now_station` | ReserveNow for connector 0 and `OCPP_ID_TOKEN` |
| `reserve_now_parent` | ReserveNow for the connector and `OCPP_ID_TOKEN` that names the parent id of that token |
| `cancel_reservation` | CancelReservation with `OCPP_RESERVATION_ID` |
| `set_default_profile` | SetChargingProfile with a `TxDefaultProfile` for the connector or connector 0 |
| `set_transaction_profile` | SetChargingProfile with a `TxProfile` for the connector that names `OCPP_TRANSACTION_ID` |
| `remote_start_with_profile` | RemoteStartTransaction for `OCPP_ID_TOKEN` that carries a `TxProfile` charging profile |
| `clear_charging_profile` | ClearChargingProfile that selects the profile `set_default_profile` set |
| `get_diagnostics` | GetDiagnostics with an upload location |
| `get_configuration_all` | GetConfiguration that names no key |
| `get_configuration_key` | GetConfiguration that names the key `HeartbeatInterval`, written like that |
| `unlock_unknown_connector` | UnlockConnector for connector 99, which the station does not have |
| `send_local_list_full` | SendLocalList of type `Full` whose list holds `OCPP_ID_TOKEN` with its authorization status |
| `send_local_list_differential` | SendLocalList of type `Differential` that adds or updates `OCPP_ID_TOKEN` with its authorization status |
| `update_firmware` | UpdateFirmware with a download location and a retrieve date of now, or at most 3 seconds ahead |
| `trigger_meter_values` | TriggerMessage asking for MeterValues |
| `trigger_diagnostics_status` | TriggerMessage asking for a DiagnosticsStatusNotification |
| `trigger_firmware_status` | TriggerMessage asking for a FirmwareStatusNotification |
| `install_manufacturer_root` | InstallCertificate for the type `ManufacturerRootCertificate`, with a PEM certificate |
| `install_central_root` | InstallCertificate for the type `CentralSystemRootCertificate`, with a PEM certificate |
| `get_installed_certificates` | The request for the installed certificates (section 5.7 of the security extension), for the type `ManufacturerRootCertificate` |
| `delete_certificate` | DeleteCertificate for one of the certificates the station reported ([hash data](#certificates-and-signed-firmware)) |
| `get_security_log` | GetLog for the `SecurityLog` with an upload location |
| `signed_update_firmware` | SignedUpdateFirmware with a download location, a signing certificate, a signature and a retrieve date of now, or at most 3 seconds ahead |

OCPP 2.0.1 and 2.1 (the OCPP 2.1 scenarios use the same hooks, so one profile serves both only when its commands do not depend on the version):

| Hook | The CSMS should then send |
| --- | --- |
| `request_start` | RequestStartTransaction with a token your CSMS accepts |
| `request_stop` | RequestStopTransaction for the running transaction |
| `reset_on_idle` | Reset of type `OnIdle` (`v201.provisioning.reset_on_idle` also takes `Immediate`) |
| `reset_with_transaction` | Reset of type `OnIdle` or `Immediate`, while a transaction runs |
| `get_variables` | GetVariables |
| `set_variables` | SetVariables |
| `trigger_status_notification` | TriggerMessage asking for a StatusNotification of the EVSE connector |
| `trigger_heartbeat` | TriggerMessage asking for a Heartbeat |
| `change_availability_inoperative` | ChangeAvailability of the EVSE with operational status `Inoperative` |
| `change_availability_operative` | ChangeAvailability of the EVSE with operational status `Operative` |
| `clear_cache` | ClearCache |
| `unlock_connector` | UnlockConnector for the EVSE connector |
| `data_transfer` | DataTransfer to the station |
| `get_local_list_version` | GetLocalListVersion |
| `get_base_report` | GetBaseReport. `v201.provisioning.get_base_report` and its 2.1 twin take any report; `v201.provisioning.report_summary` needs `SummaryInventory` |
| `get_composite_schedule` | GetCompositeSchedule for the EVSE |
| `get_log` | GetLog with an upload location |

More hooks for 2.0.1 and 2.1, with the scenarios that need them:

| Hook | The CSMS should then send | Needed by (`v201.` and `v21.`) |
| --- | --- | --- |
| `get_variables_many` | One GetVariables that asks for both `HeartbeatInterval` of `OCPPCommCtrlr` and `Enabled` of `AuthCtrlr`, in any letter case. Ask for no others: the simulated station answers for these two only | `provisioning.get_variables_many` |
| `set_variables_many` | One SetVariables that sets both `HeartbeatInterval` of `OCPPCommCtrlr` and `TxUpdatedInterval` of `SampledDataCtrlr`, in any letter case. Set no others: the simulated station answers for these two only | `provisioning.set_variables_many` |
| `get_report_configuration` | GetBaseReport with `reportBase` `ConfigurationInventory` | `provisioning.report_configuration` |
| `get_report_full` | GetBaseReport with `reportBase` `FullInventory` | `provisioning.report_full` |
| `reset_evse_on_idle` | Reset of type `OnIdle` with `evseId` set to `OCPP_EVSE_ID` (`provisioning.reset_evse` also takes `Immediate`) | `provisioning.reset_evse`, `provisioning.reset_evse_waits` |
| `reset_evse_immediate` | Reset of type `Immediate` with `evseId` set to `OCPP_EVSE_ID`, while a transaction runs | `provisioning.reset_evse_immediate` |
| `set_network_profile` | SetNetworkProfile with `ocppTransport` `JSON`; for 2.0.1 also `ocppVersion` `OCPP20` (2.1 does not check that field) | `provisioning.network_profile`, `provisioning.network_profile_failed` |
| `get_security_log` (name also used by OCPP 1.6) | GetLog with `logType` `SecurityLog` and an upload location | `diagnostics.security_log` |
| `trigger_meter_values` (name also used by OCPP 1.6) | TriggerMessage with `requestedMessage` `MeterValues` and `evse.id` set to `OCPP_EVSE_ID` | `remote_control.trigger_meter_values` |
| `trigger_meter_values_all` | TriggerMessage with `requestedMessage` `MeterValues` and no `evse` | `remote_control.trigger_meter_values_all` |
| `trigger_transaction_event` | TriggerMessage with `requestedMessage` `TransactionEvent` and `evse.id` set to `OCPP_EVSE_ID` | `remote_control.trigger_transaction_event` |
| `trigger_transaction_event_all` | TriggerMessage with `requestedMessage` `TransactionEvent` and no `evse` | `remote_control.trigger_transaction_event_all` |
| `trigger_log_status` | TriggerMessage with `requestedMessage` `LogStatusNotification` | `remote_control.trigger_log_status` |
| `trigger_firmware_status` (name also used by OCPP 1.6) | TriggerMessage with `requestedMessage` `FirmwareStatusNotification` | `remote_control.trigger_firmware_status` |
| `change_connector_inoperative` | ChangeAvailability with `operationalStatus` `Inoperative`, `evse.id` set to `OCPP_EVSE_ID` and `evse.connectorId` set to `OCPP_CONNECTOR_ID` | `availability.connector_cycle`, `availability.connector_busy` |
| `change_connector_operative` | The same ChangeAvailability with `operationalStatus` `Operative` | `availability.connector_cycle`, `availability.connector_busy` |
| `change_station_inoperative` | ChangeAvailability with `operationalStatus` `Inoperative` and no `evse` | `availability.station_cycle`, `availability.station_busy` |
| `change_station_operative` | ChangeAvailability with `operationalStatus` `Operative` and no `evse` | `availability.station_cycle`, `availability.station_busy` |
| `get_transaction_status` | GetTransactionStatus with `transactionId` set to `OCPP_TRANSACTION_ID`, also when the station has since stopped that transaction | `transactions.status_ongoing`, `transactions.status_ongoing_queued`, `transactions.status_ended_queued` |
| `get_transaction_status_all` | GetTransactionStatus with no `transactionId` | `transactions.status_station`, `transactions.status_station_queued` |
| `update_firmware` (name also used by OCPP 1.6) | UpdateFirmware with a `location`, a `signingCertificate` and a `signature`, a `retrieveDateTime` of now or at most 3 seconds ahead, and no `installDateTime` ([firmware updates](#firmware-updates-in-ocpp-201-and-21)) | `firmware.installed`, `firmware.certificate_revoked`, `firmware.certificate_invalid`, `firmware.signature_invalid`, `firmware.download_failed`, `firmware.verification_failed`, `firmware.installation_failed`, `firmware.replaced`, `firmware.not_replaced`, `firmware.waits_for_transaction` |
| `update_firmware_install_later` | UpdateFirmware with a `location`, a `signingCertificate`, a `signature`, an `installDateTime` in the future and a `retrieveDateTime` of now or in the past | `firmware.install_scheduled` |
| `update_firmware_download_later` | UpdateFirmware with a `location` and a `retrieveDateTime` in the future; an `installDateTime`, if there is one, must not be earlier than that | `firmware.download_scheduled` |
| `publish_firmware` | PublishFirmware with a `location`, a `checksum` and a `requestId`; `retries` and `retryInterval` are up to you ([local publishing](#local-firmware-publishing-in-ocpp-201-and-21)) | `firmware.published`, `firmware.publish_checksum_invalid`, `firmware.publish_failed`, `firmware.publish_download_failed`, `firmware.unpublished`, `firmware.unpublish_refused` |
| `unpublish_firmware` | UnpublishFirmware with the `checksum` that `publish_firmware` announced. One scenario runs it twice and needs a second request on the wire | `firmware.unpublished`, `firmware.unpublish_refused` |
| `install_csms_root` | InstallCertificate for the type `CSMSRootCertificate`, with a certificate | `certificates.install_csms_root`, `certificates.install_failed` |
| `install_manufacturer_root` (name also used by OCPP 1.6) | InstallCertificate for the type `ManufacturerRootCertificate`, with a certificate | `certificates.install_manufacturer_root` |
| `install_v2g_root` | InstallCertificate for the type `V2GRootCertificate`, with a certificate | `certificates.install_v2g_root` |
| `install_mo_root` | InstallCertificate for the type `MORootCertificate`, with a certificate | `certificates.install_mo_root` |
| `list_v2g_root` | GetInstalledCertificateIds with `certificateType` naming `V2GRootCertificate` only | `certificates.list_v2g_root` |
| `list_v2g_chain` | GetInstalledCertificateIds with `certificateType` naming `V2GCertificateChain` only | `certificates.list_v2g_chain` |
| `list_mo_root` | GetInstalledCertificateIds with `certificateType` naming `MORootCertificate` only | `certificates.list_mo_root` |
| `list_csms_root` | GetInstalledCertificateIds with `certificateType` naming `CSMSRootCertificate` only | `certificates.list_csms_root`, `certificates.list_none_found` |
| `list_manufacturer_root` | GetInstalledCertificateIds with `certificateType` naming `ManufacturerRootCertificate` only | `certificates.list_manufacturer_root`, `certificates.delete`, `certificates.delete_failed` |
| `list_two_certificate_types` | One GetInstalledCertificateIds whose `certificateType` names `CSMSRootCertificate` and `ManufacturerRootCertificate` | `certificates.list_two_types` |
| `list_all_certificates` | GetInstalledCertificateIds with no `certificateType`, or one that names every type: five in 2.0.1, six in 2.1 with `OEMRootCertificate` | `certificates.list_all` |
| `delete_certificate` (name also used by OCPP 1.6) | DeleteCertificate with the hash data of one of the two [reported certificates](#certificates-in-ocpp-201-and-21) | `certificates.delete`, `certificates.delete_failed` |
| `report_customer` | CustomerInformation with `report` `true`, `clear` `false`, the token in `OCPP_ID_TOKEN` as `idToken`, and no `customerIdentifier` or `customerCertificate` | `customer_data.reported`, `customer_data.nothing_to_report`, `customer_data.refused` |
| `clear_and_report_customer` | CustomerInformation with `report` `true`, `clear` `true`, the token in `OCPP_ID_TOKEN` as `idToken`, and no `customerIdentifier` or `customerCertificate` | `customer_data.cleared_and_reported`, `customer_data.nothing_to_clear` |
| `clear_customer` | CustomerInformation with `report` `false`, `clear` `true`, the token in `OCPP_ID_TOKEN` as `idToken`, and no `customerIdentifier` or `customerCertificate` | `customer_data.cleared_silently` |
| `clear_and_report_customer_id` | CustomerInformation with `report` `true`, `clear` `true`, `customerIdentifier` `OTS-CUSTOMER-0001`, and no `idToken` or `customerCertificate` | `customer_data.by_identifier` |
| `clear_and_report_customer_certificate` | CustomerInformation with `report` `true`, `clear` `true`, the [invented certificate](#customer-data-in-ocpp-201-and-21) as `customerCertificate`, and no `idToken` or `customerIdentifier` | `customer_data.by_certificate` |
| `send_local_list_full` (name also used by OCPP 1.6) | SendLocalList with `updateType` `Full` whose list holds the token in `OCPP_ID_TOKEN` with `idTokenInfo` `status` `Accepted` | `authorization.local_list_full` |
| `send_local_list_differential` (name also used by OCPP 1.6) | SendLocalList with `updateType` `Differential` that adds or changes the token in `OCPP_ID_TOKEN`, with `status` `Accepted` | `authorization.local_list_update` |
| `send_local_list_remove` | SendLocalList with `updateType` `Differential` that names the token in `OCPP_ID_TOKEN` with no `idTokenInfo` | `authorization.local_list_remove` |
| `send_local_list_empty` | SendLocalList with `updateType` `Full` and no `localAuthorizationList` | `authorization.local_list_emptied` |
| `send_local_list_group` | SendLocalList whose list holds `id_tokens.valid` and `id_tokens.sibling`, each with `status` `Accepted` and the `groupIdToken` of their group | `authorization.local_list_group` |
| `send_local_list_blocked` | SendLocalList whose list holds an entry for `id_tokens.blocked` with a `status` other than `Accepted` | `authorization.local_list_blocked` |
| `reserve_now` (name also used by OCPP 1.6) | ReserveNow with `evseId` set to `OCPP_EVSE_ID`, the token in `OCPP_ID_TOKEN` as `idToken` and an `expiryDateTime` in the future | `reservation.used`, `reservation.cancelled`, `reservation.removed_on_fault`, `reservation.refused` |
| `reserve_now_short` (name also used by OCPP 1.6) | The same ReserveNow with an `expiryDateTime` at most 60 seconds ahead | `reservation.expired` |
| `reserve_now_station` (name also used by OCPP 1.6) | ReserveNow for the token in `OCPP_ID_TOKEN` with no `evseId` | `reservation.any_evse` |
| `reserve_now_connector_type` | ReserveNow for the token in `OCPP_ID_TOKEN` with a `connectorType` and no `evseId` | `reservation.connector_type` |
| `reserve_now_parent` (name also used by OCPP 1.6) | ReserveNow with `evseId` set to `OCPP_EVSE_ID`, the token in `OCPP_ID_TOKEN` and the `groupIdToken` that `id_tokens.valid` and `id_tokens.sibling` share | `reservation.used_by_group` |
| `cancel_reservation` (name also used by OCPP 1.6) | CancelReservation with `reservationId` set to `OCPP_RESERVATION_ID` | `reservation.cancelled` |
| `set_default_profile` (name also used by OCPP 1.6) | SetChargingProfile with `evseId` set to `OCPP_EVSE_ID` and a `TxDefaultProfile` ([charging profiles](#charging-profiles-in-ocpp-201-and-21)) | `smart_charging.default_profile`, `smart_charging.cleared_by_id`, `smart_charging.station_maximum`, `smart_charging.profile_replaced` |
| `replace_default_profile` | SetChargingProfile with `evseId` set to `OCPP_EVSE_ID` and a `TxDefaultProfile` whose `id` is `OCPP_CHARGING_PROFILE_ID`, which is always set | `smart_charging.profile_replaced` |
| `set_default_profile_all` | SetChargingProfile with `evseId` 0 and a `TxDefaultProfile` | `smart_charging.default_profile_all` |
| `set_station_max_profile` | SetChargingProfile with `evseId` 0 and a `ChargingStationMaxProfile` whose `chargingProfileKind` is `Absolute` or `Recurring` | `smart_charging.station_maximum` |
| `set_recurring_profile` | SetChargingProfile with `evseId` set to `OCPP_EVSE_ID` or 0 and a `TxDefaultProfile` of kind `Recurring`, with a `recurrencyKind` of `Daily` or `Weekly` | `smart_charging.recurring_profile` |
| `set_transaction_profile` (name also used by OCPP 1.6) | SetChargingProfile with `evseId` set to `OCPP_EVSE_ID` and a `TxProfile` whose `transactionId` is `OCPP_TRANSACTION_ID` | `smart_charging.transaction_profile`, `smart_charging.profile_refused`, `smart_charging.csms_renegotiates`, `smart_charging.csms_renegotiates_needs` |
| `clear_charging_profile` (name also used by OCPP 1.6) | ClearChargingProfile with `chargingProfileId` set to `OCPP_CHARGING_PROFILE_ID`; a `chargingProfileCriteria` next to it is not needed | `smart_charging.cleared_by_id` |
| `clear_charging_profile_criteria` | ClearChargingProfile with no `chargingProfileId`, and `chargingProfileCriteria` that names `chargingProfilePurpose` `TxDefaultProfile` and a `stackLevel`; an `evseId` is up to you | `smart_charging.cleared_by_criteria`, `smart_charging.nothing_to_clear` |
| `get_charging_profiles_station` | GetChargingProfiles with `evseId` 0 whose `chargingProfile` names `chargingProfilePurpose` `ChargingStationMaxProfile` and no `chargingProfileId`, `stackLevel` or `chargingLimitSource` | `smart_charging.profiles_of_station` |
| `get_charging_profiles_evse` | GetChargingProfiles with `evseId` set to `OCPP_EVSE_ID` whose `chargingProfile` names `chargingProfilePurpose` `TxDefaultProfile` and no `chargingProfileId`, `stackLevel` or `chargingLimitSource` | `smart_charging.profiles_of_evse` |
| `get_charging_profiles_evse_level` | GetChargingProfiles with `evseId` set to `OCPP_EVSE_ID` whose `chargingProfile` names `chargingProfilePurpose` `TxDefaultProfile` and a `stackLevel`, and no `chargingProfileId` or `chargingLimitSource` | `smart_charging.profiles_of_evse_level` |
| `get_charging_profiles_by_id` | GetChargingProfiles with no `evseId` whose `chargingProfile` names at least one `chargingProfileId` and no `stackLevel`, `chargingProfilePurpose` or `chargingLimitSource` (K09.FR.03). Any number will do: the station reports a profile under the first one | `smart_charging.profiles_by_id` |
| `get_charging_profiles_by_source` | GetChargingProfiles whose `chargingLimitSource` names `EMS`, with no `chargingProfileId`, `stackLevel` or `chargingProfilePurpose`, and no `evseId` | `smart_charging.profiles_by_source`, `smart_charging.external_limit_reported` |
| `request_start_with_profile` | RequestStartTransaction with `evseId` set to `OCPP_EVSE_ID`, a token your CSMS accepts and a `chargingProfile` of purpose `TxProfile` with no `transactionId` ([charging profiles](#charging-profiles-in-ocpp-201-and-21)) | `smart_charging.start_with_profile` |
| `get_composite_schedule_station` | GetCompositeSchedule with `evseId` 0 | `smart_charging.composite_schedule_station` |
| `get_monitoring_report_all` | GetMonitoringReport with a `requestId` and neither `monitoringCriteria` nor `componentVariable` | `monitoring.report_all` |
| `get_monitoring_report_criteria` | GetMonitoringReport whose `monitoringCriteria` holds `ThresholdMonitoring`, `DeltaMonitoring` and `PeriodicMonitoring`, with no `componentVariable` | `monitoring.report_by_criteria` |
| `get_monitoring_report_variable` | GetMonitoringReport whose `componentVariable` is the variable `Power` of the component `ChargingStation`, with no `monitoringCriteria` | `monitoring.report_by_variable` |
| `get_monitoring_report_both` | GetMonitoringReport with all three `monitoringCriteria` and two `componentVariable` entries: `Power` of `ChargingStation`, and `Power` of `EVSE` with `evse.id` set to `OCPP_EVSE_ID` | `monitoring.report_by_both` |
| `get_report_custom` | GetReport whose `componentCriteria` holds `Active`, `Available`, `Enabled` and `Problem`, with two `componentVariable` entries: `AvailabilityState` of `ChargingStation`, and `AvailabilityState` of `EVSE` with `evse.id` set to `OCPP_EVSE_ID` | `provisioning.report_custom` |
| `set_monitoring_base` | SetMonitoringBase with `monitoringBase` `All` | `monitoring.base` |
| `set_variable_monitoring` | SetVariableMonitoring with one entry: a monitor of `type` `UpperThreshold` and `severity` 4 on the variable `Power` of `ChargingStation`, with a `value` of your choice and no `id` | `monitoring.set_one` |
| `set_variable_monitoring_many` | One SetVariableMonitoring with two such entries: one for `Power` of `ChargingStation` and one for `Power` of `EVSE` with `evse.id` set to `OCPP_EVSE_ID` | `monitoring.set_many` |
| `set_variable_monitoring_periodic` | SetVariableMonitoring with one entry: a monitor of `type` `Periodic` and `severity` 8 on the variable `Power` of `ChargingStation`, with an interval in seconds as `value` and no `id` | `monitoring.periodic` |
| `set_monitoring_level` | SetMonitoringLevel with a `severity` from 0 to 9 | `monitoring.level`, `monitoring.level_refused` |
| `clear_variable_monitoring` | ClearVariableMonitoring whose `id` holds `OCPP_MONITOR_ID` and nothing else | `monitoring.clear_refused`, `monitoring.clear_error` |
| `set_display_message` | SetDisplayMessage with a message of `priority` `NormalCycle` and a `content` of your choice, with no `state` and no `transactionId`. Its `id` is `OCPP_DISPLAY_MESSAGE_ID`, or a new one when that is empty ([display messages](#display-messages-in-ocpp-201-and-21)) | `display.message_set`, `display.message_replaced`, `display.message_refused`, `display.list_all`, `display.list_by_id`, `display.list_by_priority`, `display.message_cleared` |
| `set_display_message_state` | SetDisplayMessage as above, with `state` `Idle` and no `transactionId` | `display.message_for_state`, `display.list_by_state`, `display.message_refused` |
| `set_display_message_transaction` | SetDisplayMessage as above, with no `state` and the `transactionId` `OCPP_TRANSACTION_ID` | `display.message_for_transaction`, `display.transaction_unknown` |
| `set_display_message_scheduled` | SetDisplayMessage as for `set_display_message`, with no `state` and no `transactionId`, and with a `startDateTime` and a later `endDateTime`, both in the future | `display.message_scheduled` |
| `set_display_message_scheduled_transaction` | SetDisplayMessage as for `set_display_message`, with no `state`, with the `transactionId` `OCPP_TRANSACTION_ID` and with a `startDateTime` and a later `endDateTime`, both in the future | `display.message_scheduled_transaction` |
| `get_display_messages_all` | GetDisplayMessages with a `requestId` and no `id`, `priority` or `state` | `display.list_all`, `display.list_none` |
| `get_display_messages_by_id` | GetDisplayMessages whose `id` holds `OCPP_DISPLAY_MESSAGE_ID` and nothing else, with no `priority` or `state` | `display.list_by_id`, `display.list_no_match` |
| `get_display_messages_by_priority` | GetDisplayMessages with `priority` `NormalCycle` and no `id` or `state` | `display.list_by_priority` |
| `get_display_messages_by_state` | GetDisplayMessages with `state` `Idle` and no `id` or `priority` | `display.list_by_state` |
| `clear_display_message` | ClearDisplayMessage with `id` `OCPP_DISPLAY_MESSAGE_ID` | `display.message_cleared`, `display.clear_unknown` |
| `cost_updated` | CostUpdated with the `transactionId` `OCPP_TRANSACTION_ID` and a `totalCost` of your choice ([running cost](#running-cost-in-ocpp-201-and-21)) | `cost.running_total` |

OCPP 2.1 only:

| Hook | The CSMS should then send | Scenarios (all `v21.`) |
| --- | --- | --- |
| `set_network_variables` | One SetVariables that writes `OcppCsmsUrl`, `OcppTransport` (`JSON`), `OcppInterface`, `MessageTimeout`, `SecurityProfile`, `ApnEnabled` (`false`) and `VpnEnabled` (`false`) of the component `NetworkConfiguration`, each with the same `instance`, the configuration slot. OCPP lets a CSMS split the variables over several SetVariables requests; this scenario accepts only one request with all of them | `provisioning.network_profile_by_variables` |
| `reset_and_resume` | Reset of type `ImmediateAndResume` without an `evseId` or with 0, while a transaction runs | `provisioning.reset_and_resume` |
| `trigger_custom` | TriggerMessage with `requestedMessage` `CustomTrigger` and `customTrigger` `OcppTestSuite` | `remote_control.trigger_custom` |
| `get_data_collector_log` | GetLog with `logType` `DataCollectorLog` and an upload location | `diagnostics.data_collector_log` |
| `set_default_tariff` | SetDefaultTariff for `OCPP_EVSE_ID` or EVSE 0, with a new `tariffId`, a `currency` and an energy price | `tariff.default_set`, `tariff.default_refused`, `tariff.default_cleared` |
| `clear_tariffs` | ClearTariffs that names `OCPP_TARIFF_ID` in `tariffIds`, or no tariff id, and `OCPP_EVSE_ID`, 0 or no `evseId` | `tariff.default_cleared` |
| `change_transaction_tariff` | ChangeTransactionTariff for `OCPP_TRANSACTION_ID` with a new `tariffId` and the `currency` your CSMS prices the transaction in; any is accepted | `tariff.transaction_changed`, `tariff.change_refused` |
| `notify_web_payment` | NotifyWebPaymentStarted for `OCPP_EVSE_ID` with a `timeout` | `payment.web_payment` |
| `set_variable_monitoring_target_delta` | SetVariableMonitoring with one entry: a monitor of `type` `TargetDelta` and `severity` 4 on the variable `Power` of the component `ChargingStation`, neither with an `instance` or an `evse`, with a `value` of your choice and no `id` | `monitoring.target_delta` |
| `set_variable_monitoring_stream` | SetVariableMonitoring with one entry: a monitor of `type` `Periodic` and `severity` 8 on the variable `Power` of the component `ChargingStation`, neither with an `instance` or an `evse`, with a `value`, no `id` and a `periodicEventStream` that names an `interval`, `values` or both | `monitoring.event_stream_opened`, `monitoring.event_stream_refused` |
| `get_periodic_event_streams` | GetPeriodicEventStream | `monitoring.event_streams` |
| `set_display_message_languages` | SetDisplayMessage with a message of `priority` `NormalCycle`, no `state` and no `transactionId`, whose `message` has a `content` and a `language`, and whose `messageExtra` has at least one more text with a `language` | `display.driver_language` |
| `set_profile_offline_duration` | SetChargingProfile with `evseId` set to `OCPP_EVSE_ID` or 0 and a `TxDefaultProfile` whose `maxOfflineDuration` is 600 and whose `invalidAfterOfflineDuration` is `true`. A profile of kind `Dynamic` is valid OCPP and does not pass | `smart_charging.offline_duration` |
| `set_profile_limit_at_soc` | SetChargingProfile with `evseId` set to `OCPP_EVSE_ID` or 0 and a `TxDefaultProfile` that has a `limitAtSoC` in the schedule whose `soc` is 80 and which has a `limit`. A profile of kind `Dynamic` is valid OCPP and does not pass | `smart_charging.limit_at_soc` |
| `set_profile_randomized_delay` | SetChargingProfile with `evseId` set to `OCPP_EVSE_ID` or 0 and a `TxDefaultProfile` that has `randomizedDelay` 600 in the schedule. A profile of kind `Dynamic` is valid OCPP and does not pass | `smart_charging.randomized_delay` |
| `set_priority_profile` | SetChargingProfile with `evseId` set to `OCPP_EVSE_ID` or 0 and a profile of purpose `PriorityCharging`, with no `transactionId` and no `duration`. A profile of kind `Dynamic` is valid OCPP and does not pass | `smart_charging.priority_profile` |
| `use_priority_charging` | UsePriorityCharging with `transactionId` `OCPP_TRANSACTION_ID` and `activate` `true` | `smart_charging.priority_requested` |
| `install_oem_root` | InstallCertificate with `certificateType` `OEMRootCertificate` and a certificate | `certificates.install_oem_root` |
| `set_v2x_central_push` | SetChargingProfile with a `TxProfile` for `OCPP_TRANSACTION_ID` on `OCPP_EVSE_ID`, or a `TxDefaultProfile` with `evseId` set to `OCPP_EVSE_ID` or 0 and no `transactionId`, of kind `Dynamic`, with a period at `startPeriod` 0 of `operationMode` `CentralSetpoint` and a `setpoint`. Another kind is valid OCPP and does not pass. The schedule has one period (K28.FR.01, Q07.FR.02); the suite does not check that there is only one | `v2x.central_push` |
| `set_v2x_external_setpoint` | SetChargingProfile with a `TxProfile` for `OCPP_TRANSACTION_ID` on `OCPP_EVSE_ID`, or a `TxDefaultProfile` with `evseId` set to `OCPP_EVSE_ID` or 0 and no `transactionId`, with a period at `startPeriod` 0 of `operationMode` `ExternalSetpoint`. Any kind passes. A `ChargingStationExternalConstraints` profile is not the CSMS's to send. The setpoint itself is left to the external system; the suite does not check that your CSMS leaves it out | `v2x.external_setpoint` |
| `set_v2x_external_limit` | SetChargingProfile with a `TxProfile` for `OCPP_TRANSACTION_ID` on `OCPP_EVSE_ID`, or a `TxDefaultProfile` with `evseId` set to `OCPP_EVSE_ID` or 0 and no `transactionId`, with a period at `startPeriod` 0 of `operationMode` `ExternalLimits`. Any kind passes. The limit itself is left to the external system; the suite does not check that your CSMS leaves it out | `v2x.external_limit` |
| `set_v2x_idle` | SetChargingProfile with a `TxProfile` for `OCPP_TRANSACTION_ID` on `OCPP_EVSE_ID`, or a `TxDefaultProfile` with `evseId` set to `OCPP_EVSE_ID` or 0 and no `transactionId`, with a period at `startPeriod` 0 of `operationMode` `Idle` and no `limit`, `dischargeLimit`, `setpoint` or `setpointReactive`, per phase or not. Any kind passes | `v2x.idle` |
| `set_v2x_load_balancing` | SetChargingProfile with a `TxProfile` for `OCPP_TRANSACTION_ID` on `OCPP_EVSE_ID`, or a `TxDefaultProfile` with `evseId` set to `OCPP_EVSE_ID` or 0 and no `transactionId`, with a period at `startPeriod` 0 of `operationMode` `LocalLoadBalancing`. Any kind passes | `v2x.load_balancing` |
| `set_v2x_central_schedule` | SetChargingProfile with a `TxProfile` for `OCPP_TRANSACTION_ID` on `OCPP_EVSE_ID`, or a `TxDefaultProfile` with `evseId` set to `OCPP_EVSE_ID` or 0 and no `transactionId`, with a period at `startPeriod` 0 of `operationMode` `CentralSetpoint` and a `setpoint`. Any kind passes | `v2x.central_schedule` |
| `set_v2x_central_frequency` | SetChargingProfile with a `TxProfile` for `OCPP_TRANSACTION_ID` on `OCPP_EVSE_ID`, or a `TxDefaultProfile` with `evseId` set to `OCPP_EVSE_ID` or 0 and no `transactionId`, of kind `Dynamic`, with a period at `startPeriod` 0 of `operationMode` `CentralFrequency`, a `setpoint` and no `limit` or `dischargeLimit`, per phase or not. The schedule has one period (K28.FR.01, Q07.FR.02); the suite does not check that there is only one | `v2x.frequency_push` |
| `set_v2x_frequency` | SetChargingProfile with a `TxProfile` for `OCPP_TRANSACTION_ID` on `OCPP_EVSE_ID`, or a `TxDefaultProfile` with `evseId` set to `OCPP_EVSE_ID` or 0 and no `transactionId`, in a schedule of `chargingRateUnit` `W`, with a period at `startPeriod` 0 of `operationMode` `LocalFrequency`, a `v2xBaseline`, a `v2xFreqWattCurve` of two or more points and no `limit`, `dischargeLimit`, `setpoint` or `setpointReactive`, per phase or not. If you also define `afrr_signal`, the period needs a `v2xSignalWattCurve` of two or more points. Any kind passes | `v2x.frequency_local`, `v2x.frequency_signal` |
| `update_dynamic_schedule` | UpdateDynamicSchedule with `chargingProfileId` `OCPP_CHARGING_PROFILE_ID` and a `setpoint` in `scheduleUpdate`. An update of the limits alone is valid OCPP and does not pass | `v2x.central_push`, `v2x.frequency_push` |
| `afrr_signal` | AFRRSignal with `signal` 1 and a `timestamp` of now (Q08.FR.12). Another signal does not pass; the time is not checked | `v2x.frequency_signal` |
| `set_der_control` | SetDERControl with `isDefault` `true`, `controlType` `FreqDroop` and a `freqDroop` without `startTime` or `duration`, and no other control object | `der.control_set` |
| `get_der_control` | GetDERControl that matches the control `set_der_control` set: `isDefault` absent or `true`, `controlType` absent or `FreqDroop`, `controlId` absent or the id you sent | `der.control_set` |
| `clear_der_control` | ClearDERControl with `isDefault` `true`, `controlType` absent or `FreqDroop`, `controlId` absent or the id you sent | `der.control_set` |
| `request_battery_swap` | RequestBatterySwap for the token `OCPP_ID_TOKEN` | `battery_swap.refused`, `battery_swap.completed` |

In the two network profile scenarios the station only pretends to store the profile. Your CSMS may still record it for this station, so use a test station, a spare configuration slot and a URL whose host is under `.invalid`.

Some hook names are used for OCPP 1.6 and for OCPP 2.0.1 and 2.1, `clear_cache` among them, and your CSMS may need a different command for each. `get_security_log`, `trigger_meter_values`, `trigger_firmware_status`, `update_firmware`, `install_manufacturer_root` and `delete_certificate` were OCPP 1.6 names that 2.0.1 and 2.1 scenarios did not use before. Now they do, so a profile that sets them for 1.6 also runs the 2.0.1 and 2.1 scenarios that need them. The suite does not tell a hook which version it runs. If one profile serves several versions, the command has to find the version out itself, for example by asking your CSMS about the station. Otherwise keep one profile for each version. The `update_firmware` command differs in more than the message name. For 1.6 it sends a location and a retrieve date. For 2.0.1 and 2.1 it must send an UpdateFirmware with a `requestId` and a `firmware` object that holds `location`, `retrieveDateTime`, `signingCertificate` and `signature`. `install_manufacturer_root` sends a type and a certificate in every version. `delete_certificate` differs in the data: the station reports another hash algorithm and other hashes in each version, so a hook that writes the hash data itself needs a profile per version.

The names `send_local_list_full`, `send_local_list_differential`, `reserve_now`, `reserve_now_short`, `reserve_now_station`, `reserve_now_parent` and `cancel_reservation` are shared too: they were OCPP 1.6 names that 2.0.1 and 2.1 scenarios did not use before. `cancel_reservation` sends a reservation id in both versions. The 2.0.1 commands for the others differ from the 1.6 ones. A reservation carries its own `id` and an `expiryDateTime`, names an EVSE with `evseId` where 1.6 names a connector (and leaves it out where 1.6 uses connector 0), and names a group with `groupIdToken` where 1.6 has a parent id. A local list entry is an `idToken` object with a type, and its status is in `idTokenInfo`.

`set_default_profile`, `set_transaction_profile` and `clear_charging_profile` are shared as well, so a profile that sets them for 1.6 now also runs the 2.0.1 and 2.1 scenarios that need them. 1.6 sends SetChargingProfile with a `connectorId` and a `csChargingProfiles` object. 2.0.1 sends an `evseId` and a `chargingProfile` object whose schedules are a list and carry ids of their own. The 1.6 `set_default_profile` may name connector 0; the 2.0.1 one names the EVSE, and every EVSE has its own hook, `set_default_profile_all`. The transaction id is a number in 1.6 and a string in 2.0.1. `clear_charging_profile` has to name the profile by `chargingProfileId` in 2.0.1, set to `OCPP_CHARGING_PROFILE_ID`; the 1.6 request calls that field `id`, and the 1.6 scenario also accepts other ways to select the profile.

The OCPP 2.0.1 and 2.1 `reset_with_transaction` hook may send either reset type. `reset_on_idle` may too for `v201.provisioning.reset_on_idle` and its 2.1 twin, but `v201.provisioning.reset_waits_for_transaction` needs the hook to send `OnIdle`, so make it send that, and without an `evseId`, because the station restarts as a whole. Neither hook means the `ImmediateAndResume` type that OCPP 2.1 adds; that is the `reset_and_resume` hook. The OCPP 1.6 reset hooks send the type their name says.

The remote start scenarios use the token your CSMS puts in RequestStartTransaction and expect the CSMS to accept it afterwards. It does not have to be `id_tokens.valid`. `v201.remote_control.request_start_authorize` has the station send Authorize for it, and `v201.remote_control.request_start_no_plug` does so after the attempt, which a station does not do for a token of type `Central` or `NoAuthorization`, so send another type.

`v201.remote_control.request_start` and its 2.1 twin need a CSMS that sends RequestStartTransaction for an EVSE where a transaction started by the cable is already running.

`v201.remote_control.trigger_status_occupied` fails if the `trigger_status_notification` hook sends no connector id.

`v201.diagnostics.log_replaced` needs a CSMS that sends a second GetLog while an upload is running. It runs `get_log` twice in one scenario, a little over a second apart.

### Tariffs, limits and payment in OCPP 2.1

`network_profile_by_variables` writes a configuration slot that is not in the station's `NetworkConfigurationPriority`; use a spare slot, and a URL whose host is under `.invalid`. The station keeps its connection. The scenario does not check that all the variables name the same `instance`. `trigger_custom` assumes a station that lists `OcppTestSuite` in `CustomizationCtrlr.CustomTriggers`; a CSMS that only sends triggers it has seen there needs that value set first.

In `reset_and_resume` the station starts a transaction, accepts the Reset, reports `ResetCommand`, drops the connection, boots with the reason `RemoteReset` and reports `TxResumed` for the same transaction.

The station of `transactions.limits` reports a `maxEnergy`, a `maxTime` and a `maxCost` of 0. A CSMS may answer such a report with no higher limit of that kind (E16.FR.08); repeating the 0 is fine. `transactions.resumed` and `tariff.cost_details` send no token and check only that every message gets a valid answer. All three need nothing from the profile.

The tariff scenarios follow use cases I07, I10 and I11. The station accepts or refuses as the scenario tells it. In `tariff.default_refused` it answers `Rejected` and then `DuplicateTariffId`, and in `tariff.change_refused` `TxNotFound` and then `NoCurrencyChange`; each runs its hook twice, a little over a second apart. A CSMS may ask for the tariffs with GetTariffs after it has set one, and the station then reports it until it is cleared. The currency is your choice. The tariff that `set_default_tariff` sends needs an energy price: one priced only by time or by a fixed fee is valid OCPP and does not pass here. The station never reports the one its transaction is priced in, so in `tariff.transaction_changed` and `tariff.change_refused` the suite only checks that the new tariff names a currency.

The payment scenarios follow use cases C17 to C25. The station makes up a payment reference for each run and sends it as an `idToken` of type `DirectPayment`, with a `CardBin` in `additionalInfo`. The `cacheExpiryDateTime` of `authorization.no_credit` only has to be there; its value is not checked. `payment.vat_number` sends `NOT-A-VAT-NUMBER`, which has to be answered `Rejected`. The suite does not check how the CSMS settles a payment, only what it answers to the station.

### Smart charging, monitoring and display messages in OCPP 2.1

A profile that a smart charging hook sends follows the [charging profile rules](#charging-profiles-in-ocpp-201-and-21) above. The numbers in the hook table have to be exact: another delay, state of charge or offline duration is valid OCPP and does not pass. The checks of these profiles do not notice more than one `chargingSchedule`, or later periods with other start times or per-phase limits. The simulated station reports no device model variable that declares support for `limitAtSoC`, `randomizedDelay` or priority charging. Your CSMS has to send the request all the same.

In `priority_requested` the station reports the priority charging on and off with NotifyPriorityCharging, and your CSMS has to answer both.

`monitoring.event_stream_opened` has the station open a stream with the parameters your CSMS asked for, send one NotifyPeriodicEventStream and close the stream. Your CSMS has to answer OpenPeriodicEventStream with `Accepted` (N11.FR.06) and answer the close. `Rejected` is valid OCPP and does not pass. OCPP says a CSMS does not answer that SEND message. The suite fails a CSMS that answers it with a CallError or closes the connection; a CallResult goes unnoticed. `monitoring.event_streams` can only check the request, because the CSMS shows nothing of what it does with the answer. `display.message_refused` has a fifth refusal in 2.1, `LanguageNotSupported`.

### Local lists and reservations in OCPP 2.0.1 and 2.1

A hook gets only `id_tokens.valid`, in `OCPP_ID_TOKEN`. `send_local_list_group`, `send_local_list_blocked` and `reserve_now_parent` also need another token or the group, which your command names itself. Every token in a list or a reservation is compared as written, with the type in `id_token_type`.

`send_local_list_blocked` must send an entry for `id_tokens.blocked` with a status other than `Accepted`. A CSMS may otherwise leave refused tokens out of its list. Leave the hook out for such a CSMS.

The CSMS chooses the `versionNumber`. It MUST be above 0 (D01.FR.18), and higher than the last one for a `Differential` update, but the scenarios do not check the number. The station says its list is at version 1 when asked.

A reservation hook uses `OCPP_RESERVATION_ID` when it is set, and a new id when it is empty. `reservation.expired` waits 60 seconds in real time. It also fails when the clock of your CSMS is more than about 50 seconds behind that of the machine that runs the suite, because the expiry date then does not lie in the future. A failed reservation scenario can leave a reservation open on your CSMS, as in 1.6 ([reservations](#reservations-and-charging-profiles)). Leave out `reserve_now_station` or `reserve_now_connector_type` if your CSMS does not send such a reservation.

### Charging profiles in OCPP 2.0.1 and 2.1

The `v201.smart_charging.` scenarios cover use cases K01, K05, K08 to K13 and K15 to K17. The simulator accepts or refuses a profile as the scenario tells it and charges nothing differently, so the limits in a profile are yours to choose. Every profile a hook sends must meet these. The `set_v2x_` hooks are exempt from the rules about periods only, and their rows in [hook names](#hook-names) say what their periods hold. The rules on `startSchedule` and `transactionId` hold for them too.

- Each schedule has a period with `startPeriod` 0.
- That period has no `operationMode`, or `ChargingOnly`, which is the same thing. The field is new in 2.1.
- That period has a `limit`, which may be 0. The 2.1 schema leaves the field optional, but the simulated station declares no operation mode besides the default, `ChargingOnly`, and that mode needs it.
- A profile of kind `Absolute` or `Recurring` has a `startSchedule`. A `Relative` one has none.
- Only a `TxProfile` has a `transactionId`.

The `id` of the profile is `OCPP_CHARGING_PROFILE_ID` when that is set. `smart_charging.profile_replaced` runs `set_default_profile` and then `replace_default_profile`, which gets the id of the first profile, so the second takes its place (K01.FR.05). Leave out `replace_default_profile` if your CSMS cannot send a profile again under an id it has used; only that scenario is then skipped.

Only `smart_charging.cleared_by_id` removes the profile it sets. The other default profiles and the maximum profile stay. Later scenarios and runs send profiles for the same EVSE and purpose again.

While a default or maximum profile is valid, your CSMS must not send a second one with the same stack level and purpose on the same EVSE under another id (K01.FR.06). A station also refuses a default profile whose stack level is already taken on EVSE 0 (K01.FR.53). For EVSE 0 it refuses a stack level that is taken on another EVSE (K01.FR.52).

So when `OCPP_CHARGING_PROFILE_ID` is empty, the hook does one of these:

- Use the same id every time for the same EVSE and purpose, so that the new profile replaces the old one.
- Pick a stack level that is still free.
- Have your CSMS drop the older profile first.

Give the default profile for EVSE 0 another stack level than the one for a single EVSE. `clear_charging_profile_criteria` names the stack level of the profile for one EVSE.

A schedule has an `id` of its own. Use ids that your CSMS accepts in a new request. A CSMS that stores schedules by id may refuse one it has used before, so the CitrineOS hooks take a new random number each time.

The check of a profile is loose. It passes when one schedule of the profile and one period of that schedule meet the rules above. A second schedule that breaks them is not noticed, and neither is a period at `startPeriod` 0 that is not the first one. In particular, the operation mode of the later periods is not checked. No scenario checks the stack level of a profile it has your CSMS set.

The `get_charging_profiles_` hooks have your CSMS ask what is installed. The station answers `Accepted` and reports profiles it makes up to match the request, so no profile has to exist first. `smart_charging.profiles_of_evse` gets two reports, the first with `tbc` `true`. Your CSMS has to answer each. A `requestId` is yours to choose.

`smart_charging.composite_schedule` runs the hook `get_composite_schedule`, and `smart_charging.composite_schedule_station` runs `get_composite_schedule_station`. In both the station answers `Accepted` with a one-hour schedule in amperes.

`clear_charging_profile_criteria` and `clear_charging_profile` must send their request even when your CSMS has no profile on record for the station.

After a profile is set or cleared, a CSMS may ask the station for its profiles with GetChargingProfiles; the station answers `NoProfiles`, and a CSMS that does not ask passes too. It may also send ClearChargingProfile before it sets a profile; the station accepts that.

### Monitoring and custom reports in OCPP 2.0.1 and 2.1

The `get_monitoring_report_` hooks and `get_report_custom` send what the table above says. Names of components and variables may be in any letter case. Give a component no `instance`, give `ChargingStation` no `evse`, and give `EVSE` no `connectorId`. The variables have no `instance`. Name no other variables: the station's report is made up for these only. The suite cannot tell that a request has an entry too many.

The station answers `Accepted`. It then sends NotifyMonitoringReport, or NotifyReport for `get_report_custom`, with the `requestId` of your request: three parts in `monitoring.report_all`, two in `report_by_criteria`, `report_by_both` and `provisioning.report_custom`, and one in `report_by_variable`. Your CSMS has to answer each part. The monitors in the reports are invented, so no monitor has to exist first.

In the monitor settings the station's answer names the `type` and `severity` of the table, so send those. The set hooks send no `id`, even if your CSMS already knows a monitor on that variable, from a report for instance. The station also answers for `Power` only, and for as many entries as the table says. Give the components and variables no `instance`, `ChargingStation` no `evse` and `EVSE` no `connectorId`. As with the reports, the suite cannot tell that a request has an entry too many. In `monitoring.set_many` the station accepts the monitor of `ChargingStation` and rejects the one of `EVSE`, whatever their order in your request.

In `monitoring.periodic` the station accepts the monitor under the id 301 and then sends two NotifyEvent messages for it at once, without waiting for the interval. Your CSMS has to answer each with an empty NotifyEventResponse.

`monitoring.alert_without_value` and `monitoring.alert_cleared_after_reboot` need no hook. The station reports events of preconfigured monitors that your CSMS never set: a change of `SecurityCtrlr` `BasicAuthPassword` with an empty `actualValue` (monitor 12), and a `Power` alert of `ChargingStation` (monitor 13) that it clears after a reboot. Your CSMS has to answer every NotifyEvent with an empty response, and to accept the BootNotification after the reboot with `expected_boot_status`.

In `monitoring.clear_refused` and `monitoring.clear_error` your CSMS has not set the monitor it is told to remove. The id is the `evse_id` of your profile (1 unless you set it), which the scenario hands to the hook in `OCPP_MONITOR_ID`. Your CSMS has to send ClearVariableMonitoring for it even though it has no record of it. The suite cannot tell that the request holds an id too many. The station rejects the request in the first scenario and answers it with a CallError on purpose in the second. Some admin APIs then answer the hook with an HTTP error although the request reached the station. Your hook must still exit 0 in that case: see the rule on exit codes under [how a hook runs](#how-a-hook-runs).

In `monitoring.base`, `set_one`, `set_many`, `periodic` and the two clearing scenarios a CSMS may send GetMonitoringReport by itself afterwards, and in `monitoring.alert_cleared_after_reboot` after the reboot. The station rejects it, and a CSMS that sends none passes too.

### Bidirectional power transfer, DER control and battery swapping in OCPP 2.1

The `v2x.` scenarios follow use cases Q03 to Q05 and Q07 to Q10. Each needs only its hooks and `id_tokens.valid`. Your CSMS picks the control mode itself, so each hook asks for one mode. The station has a transaction running, and `OCPP_TRANSACTION_ID` holds its id: send a `TxProfile` for it, or a `TxDefaultProfile`, which stays on the station afterwards. The station accepts every profile and declares no operation mode, so send the request even if you would first ask the station what it supports. The checks look at the period at `startPeriod` 0 of one schedule. Later periods, a second schedule, the stack level and a `duration` are not checked. A profile of kind `Dynamic`, from any of these hooks, has one schedule with one period (K28.FR.01); the suite does not check that there is only one. A CSMS may ask for the profiles, the composite schedule or clear a profile on its own.

In `v2x.central_push` and `v2x.frequency_push` the id of your profile is in `OCPP_CHARGING_PROFILE_ID` when `update_dynamic_schedule` runs. In `v2x.central_schedule` the station then reports the changed operation mode with a TransactionEvent, which your CSMS has to answer.

`der.control_set` sets a default frequency droop, reads it back and clears it. The station accepts each request and reports the control as you sent it. A DER control of another type, or a scheduled one, is valid OCPP and does not pass here. The station does not report which control types it supports. Your CSMS has to send the request all the same.

In `battery_swap.refused` the station answers `Rejected` with the reason `NoBatteryAvailable`.

### Vehicle schedules

The five scenarios that need `features.ev_schedules` follow use cases K15 to K17. Each also needs `id_tokens.valid`. The station starts a transaction with that token and then sends NotifyEVChargingNeeds for `evse_id`: `requestedEnergyTransfer` `AC_three_phase`, and `acChargingParameters` with `energyAmount` 22000, `evMinCurrent` 6, `evMaxCurrent` 32 and `evMaxVoltage` 400. It sends no `departureTime` and no `maxScheduleTuples`. It ends the transaction at the close of each scenario, and your CSMS has to accept the token on the events that start and end it.

Your CSMS then has to:

1. Answer `Accepted` or `Processing` within `default_timeout` seconds.
2. Send SetChargingProfile within 60 seconds, before or after that answer: `evseId` `evse_id` and a `TxProfile` that names the transaction and meets the [charging profiles](#charging-profiles-in-ocpp-201-and-21) rules. It may hold up to three schedules. A profile sent before the station's message does not count.

The station accepts every profile, answers `NoProfiles` to GetChargingProfiles and accepts ClearChargingProfile. What it does next depends on the scenario. It takes the unit and the first limit from the first schedule of your profile. Once that profile is there, it sends a TransactionEvent `Updated` with `chargingState` `Charging` and `triggerReason` `ChargingStateChanged`; an empty answer is enough.

| Scenario (`v201.smart_charging.`) | The station | Your CSMS |
| --- | --- | --- |
| `ev_schedule` | sends NotifyEVChargingSchedule with one period at your first limit | answers `Accepted` or `Rejected` |
| `ev_schedule_over_limit` | sends NotifyEVChargingSchedule with one period at a limit of 1000000 | answers `Accepted` or `Rejected`, and sends another `TxProfile` within 60 seconds |
| `ev_renegotiates` | sends NotifyEVChargingNeeds again, with `energyAmount` 8000 and `evMaxCurrent` 16 | answers `Accepted` or `Processing`, and sends another `TxProfile` within 60 seconds |
| `csms_renegotiates` | waits for the hook `set_transaction_profile`, then sends the vehicle's schedule at the first limit of that profile | sends the `TxProfile` within 30 seconds of the hook, and answers `Accepted` or `Rejected` |
| `csms_renegotiates_needs` | waits for the same hook, then sends its NotifyEVChargingNeeds again, with `energyAmount` 20000 | sends the hook's `TxProfile`, answers the needs with any status and sends one more `TxProfile` within 60 seconds (K16.FR.12) |

The status of a NotifyEVChargingSchedule answer says that the message was processed, so both values pass. `ev_schedule_over_limit` does not compare the limits of the new profile with those of the vehicle or of the earlier profile.

In the last two scenarios `OCPP_CHARGING_PROFILE_ID` holds the id of the profile your CSMS sent for the vehicle. `set_transaction_profile` should use it, so that its profile replaces that one. Under another id it needs a stack level of its own, because two `TxProfile`s of one transaction may not share a stack level (K01.FR.39).

### Certificates and signed firmware

These scenarios use the messages of the OCPP 1.6 security extension. The simulator does no cryptography: it reads no certificate and verifies no signature or chain. The scenarios check the messages your CSMS sends and how it answers the station. A certificate or a key that your CSMS needs for a hook is yours to make; a test root made for the occasion is enough.

Once a scenario is about to run `get_installed_certificates`, the station reports these two for whatever type is asked for. Before that it answers `NotFound`:

| Field | First | Second |
| --- | --- | --- |
| `hashAlgorithm` | `SHA256` | `SHA256` |
| `issuerNameHash` | `1234567890123456789012345678901234567890123456789012345678901234` | `2468246824682468246824682468246824682468246824682468246824682468` |
| `issuerKeyHash` | `9876543210987654321098765432109876543210987654321098765432109876` | `1357135713571357135713571357135713571357135713571357135713571357` |
| `serialNumber` | `1001` | `1002` |

The `delete_certificate` hook may name either one. All four fields must come from the same entry. A CSMS that only deletes what it has stored from a report gets the report in the same scenario, because `get_installed_certificates` runs first. A CSMS that keeps a record of deleted certificates must accept them again when the station reports them in a later run. A CSMS that asks on its own after the hook has run, for the central system roots too, gets the same two entries under that type and may then decline the delete. A CSMS that deletes only certificates it installed itself will not accept the two reported ones: leave the `delete_certificate` hook out for it, and the scenario is skipped.

Ask for the manufacturer roots only in `get_installed_certificates`. A request for the central system roots as well would get the same two entries back under that type, and your CSMS may then decline to delete one of them. `v16.security.install_central_root` accepts either type in this request.

`v16.security.signed_firmware` and `v16.security.signed_firmware_bad_signature` report the download as scheduled and start it three seconds after the request. Send no install date, or one that is just as close: a station waits for a later one.

### Firmware updates in OCPP 2.0.1 and 2.1

The `v201.firmware.` scenarios follow the signed update of use case L01. The simulator does no cryptography: it reads no certificate, verifies no signature and downloads nothing. The certificate and the signature your CSMS sends can be made for the test, over any stand-in file. Every scenario that has the station judge the signature checks that both fields are filled in. `firmware.certificate_revoked` and `firmware.certificate_invalid` check the certificate only, because the station refuses the request before it looks at a signature. A request with neither a certificate nor a signature fails all of these scenarios, the two certificate ones included. A request with a certificate and no signature passes those two and fails the ones that judge the signature. `firmware.download_failed` and `firmware.download_scheduled` check neither.

A date "in the future" is compared with the clock of the machine that runs the suite. Give it a few minutes, so that a difference between the two clocks does not matter. The two scenarios with a later date end once the station has reported that it waits. They leave an update open on the CSMS, so a CSMS that refuses a new update while one is pending can fail later firmware scenarios for that station. For such a CSMS, keep `update_firmware_install_later` and `update_firmware_download_later` out of the main profile. Run `firmware.install_scheduled` and `firmware.download_scheduled` from a second profile that has them, after everything else or under another station id (`--cp-id`).

`firmware.replaced` and `firmware.not_replaced` run `update_firmware` twice, a little over a second apart, and need a CSMS that sends a second UpdateFirmware while the first is still running. Give the two requests different `requestId`s.

`firmware.waits_for_transaction` needs a CSMS that sends UpdateFirmware while a transaction is running.

### Local firmware publishing in OCPP 2.0.1 and 2.1

The hooks `publish_firmware` and `unpublish_firmware` follow use cases L03 and L04. The station plays a local controller. It downloads nothing and reads no file, so the `location` may point anywhere (the CitrineOS hooks use a name under `example.invalid`), and the `checksum` is the MD5 of any stand-in file: 32 hexadecimal characters. Your CSMS chooses both, and the `requestId`, which the station sends back in every status report. Several of these scenarios publish the same file, and `firmware.published` leaves it published, so `publish_firmware` has to send the request even if your CSMS already lists the file as published. The suite checks that `location` and `checksum` are filled in. It cannot tell that a checksum is not an MD5 value.

The station accepts PublishFirmware and reports how the publishing goes with PublishFirmwareStatusNotification, ending in `Published` (with two locations of its own), `InvalidChecksum`, `PublishFailed` or `DownloadFailed`. Your CSMS has to answer each report with an empty response and the Heartbeat at the end.

`firmware.unpublished` and `firmware.unpublish_refused` need both hooks. Each runs `publish_firmware`, reports up to `Published` and then runs `unpublish_firmware`, whose `checksum` has to be the one in your PublishFirmware. A hook command receives no checksum from the suite, so both hooks have to know which file they mean.

`firmware.unpublish_refused` runs `unpublish_firmware` twice. The station answers `DownloadOngoing` to the first request, because a charging station is fetching the file, and `NoFirmware` to the second, because the file is gone by then. It sends no status report after either, and expects an answer to a Heartbeat after each. Your CSMS has to send the second request although the first was refused.

### Display messages in OCPP 2.0.1 and 2.1

The `v201.display.` scenarios follow use cases O01 to O06. The station shows nothing: it accepts or refuses a request as the scenario tells it. Your CSMS has to answer a Heartbeat after a refusal.

Every message a set hook sends has a `priority` of `NormalCycle`, a `content` of your choice and an `id`. Use `OCPP_DISPLAY_MESSAGE_ID` when it is set. When it is empty, pick an id that no other message has, a number from 0 up. `display.message_replaced` runs `set_display_message` twice and gives the second run the id of the first message, so your CSMS has to send SetDisplayMessage again under an id it has already used (O06). `display.message_refused` needs `set_display_message` and `set_display_message_state`. It has your CSMS send four messages, and the station answers `NotSupportedPriority`, `NotSupportedMessageFormat`, `NotSupportedState` and `Rejected`. The third comes from `set_display_message_state`, the others from `set_display_message`. Your CSMS has to send each of the four requests. In 2.1 it sends five: the fifth comes from `set_display_message`, and the station answers it `LanguageNotSupported`. The station does so whatever language the message has; the suite does not look at the language there.

The `language` of a message is optional and yours to choose, as an RFC 5646 tag. The CitrineOS hooks send `en-US`. The suite checks it only in `v21.display.driver_language`, which needs a `language` on the message and on an extra one. A message that belongs to no transaction must have no `transactionId` (O01.FR.04), and every set scenario without a transaction checks that. The suite checks that the two times of a scheduled message lie in the future. It cannot tell that the end is after the start, so send it that way. It does not look at `display` or `format`.

In the three scenarios with a transaction the station starts one with `id_tokens.valid` and ends it at the close, and your CSMS has to accept the token on both events. In `display.transaction_unknown` the transaction has already stopped on the station, and the station has not yet sent the event that ends it. Your CSMS cannot know this and sends the message as for a running transaction. The station answers `UnknownTransaction` and then sends the `Ended` event with the time of the stop.

Some scenarios have your CSMS set a message before they list or remove one, so they need a set hook too. `display.list_all`, `list_by_id`, `list_by_priority` and `message_cleared` need `set_display_message`. `display.list_by_state` needs `set_display_message_state`.

The station has no messages of its own to report. In the four `display.list_` scenarios that set a message, it reports that message, as your CSMS sent it. In `list_all` and `list_by_priority` it adds messages that it makes up, under the ids 900001 and 900002. It answers `Accepted` and sends NotifyDisplayMessages with the `requestId` of your request: three parts in `list_all`, two in `list_by_priority` and one in the other two. Your CSMS has to answer each. The suite cannot tell that a request has an `id` too many.

In `display.list_none` and `display.list_no_match` the station answers `Unknown`. In `display.list_no_match` and `display.clear_unknown` the scenario does not have your CSMS set the message it is asked about. The id is the `evse_id` of your profile (1 unless you set it), which the scenario hands to the hook in `OCPP_DISPLAY_MESSAGE_ID`. Your CSMS has to send the request even though it has no record of that message. If it gave that id to a message in an earlier scenario, the station answers `Unknown` all the same. In `display.clear_unknown` the station answers `Unknown`. Some admin APIs then answer the hook with an HTTP error although the request reached the station, and your hook must still exit 0: see the rule on exit codes under [how a hook runs](#how-a-hook-runs).

After a message is set or cleared, a CSMS may ask the station for its messages with GetDisplayMessages. The station accepts and reports nothing, and a CSMS that does not ask passes too. During a transaction it may also send CostUpdated, which the station accepts.

### Running cost in OCPP 2.0.1 and 2.1

`v201.cost.running_total` follows use case I02. It needs `id_tokens.valid`. The station starts a transaction, reports 6000 Wh against 1000 Wh at the start, and then the hook `cost_updated` runs. Your CSMS has to send CostUpdated for that transaction, also if it has no tariff for the station. The suite does not check the amount. A CSMS may instead give the running cost in its answers to TransactionEvent (I02.FR.01). Leave the hook out for such a CSMS, and the scenario is skipped. A CSMS that sends CostUpdated by itself passes too, and then the suite cannot tell which of the two calls came from the hook.

### Certificates in OCPP 2.0.1 and 2.1

The `v201.certificates.` scenarios follow use cases M03 to M05. The simulator does no cryptography and reads no certificate. A certificate that a hook needs is yours to make; a test root made for the occasion is enough.

The scenarios that install or list certificates wait two seconds after registration before they run the hook. A request your CSMS makes by itself after registration then does not stand in for the one of the hook.

A GetInstalledCertificateIds is checked for the types its `certificateType` has to name. The suite cannot check that it names no further type, so a hook that asks for more than the one in the table also passes.

In `certificates.delete` and `certificates.delete_failed` the station answers `NotFound` until the hook `list_manufacturer_root` is about to run. From then on it reports these two:

| Field | First | Second |
| --- | --- | --- |
| Type | `ManufacturerRootCertificate` | `ManufacturerRootCertificate` |
| `hashAlgorithm` | `SHA384` | `SHA384` |
| `issuerNameHash` | `12345678`, twelve times in a row | `24682468`, twelve times in a row |
| `issuerKeyHash` | `98765432`, twelve times in a row | `13571357`, twelve times in a row |
| `serialNumber` | `1001` | `1002` |

The `delete_certificate` hook may name either one. All four fields of the DeleteCertificate must come from the same entry, the hash algorithm included. A CSMS that only deletes what it has stored from a report gets the report in the same scenario. A CSMS that keeps a record of deleted certificates must accept them again when the station reports them in a later run. A CSMS that deletes only certificates it installed itself will not accept these: leave the `delete_certificate` hook out for it, and the two scenarios are skipped.

### Customer data in OCPP 2.0.1 and 2.1

The `v201.customer_data.` scenarios follow use cases N09 and N10. A CustomerInformation request names its customer by exactly one of a token, a customer certificate or a customer identifier. The protocol leaves the choice to the CSMS, but the scenarios need to know which customer the hook asks about, so each hook has one:

| Hook | Customer it names |
| --- | --- |
| `report_customer`, `clear_and_report_customer`, `clear_customer` | `idToken` with `id_tokens.valid` (`OCPP_ID_TOKEN`) and any token type, such as the profile's `id_token_type` |
| `clear_and_report_customer_id` | `customerIdentifier` `OTS-CUSTOMER-0001`, an invented customer |
| `clear_and_report_customer_certificate` | `customerCertificate` with the hash data below, which belongs to no real certificate |

The hook `clear_and_report_customer_certificate` sends these four fields:

| Field | Value |
| --- | --- |
| `hashAlgorithm` | `SHA256` |
| `issuerNameHash` | `24683579`, eight times in a row |
| `issuerKeyHash` | `97531864`, eight times in a row |
| `serialNumber` | `7001` |

A CSMS that sends CustomerInformation only for certificates it already holds will not name this one: leave the hook out for it, and the scenario is skipped.

The `requestId` is yours to choose. The data the station reports is invented. A CSMS may act on a clear request, for example by removing the token from its own records, so use a test CSMS and a test token.

`clear_customer` and `clear_and_report_customer` name `id_tokens.valid`, which most other scenarios use too. A CSMS that drops the token on a clear request can then fail every later scenario that needs it. To avoid that, leave these two hooks out, so that the scenarios that need them are skipped. Or put them in a profile of their own, run `--select v201.customer_data.` with it on its own and restore the token in your CSMS afterwards.

### Unlock during a transaction

`v16.unlock.unlock_during_session` is for a CSMS that lets an operator unlock a connector while a transaction runs. OCPP 1.6 section 5.18 advises against using UnlockConnector to stop a transaction, so a CSMS may refuse to send it, and the scenario then fails. No option leaves out a single scenario: `--select` and `--tag` only name what to run, and a profile without the `unlock_connector` hook skips every OCPP 1.6 scenario that uses it.

### Unlock a connector the station does not have

`v16.unlock.unlock_unknown_connector` needs a CSMS that sends UnlockConnector for a connector number it has never heard from. A CSMS may check the number itself and send nothing, and the scenario would then fail. Leave out the `unlock_unknown_connector` hook for such a CSMS, and the scenario is skipped.

### Remote stop

The OCPP 1.6 `remote_stop` hook and the OCPP 2.0.1 and 2.1 `request_stop` hook must use `OCPP_TRANSACTION_ID`. The scenario checks that the CSMS asks to stop the transaction the suite started, so a hook that stops "the latest transaction" or a hard-coded id fails it.

```yaml
hooks:
  remote_stop: curl -fsS -X POST "https://csms.example.com/admin/remote-stop?cp=$OCPP_CP_ID&tx=$OCPP_TRANSACTION_ID"
```

A scenario that fails in the middle of a transaction does not end it, so the transaction can stay open on your CSMS. A failed remote stop or stop request is one example, and a missing vehicle profile is another. A CSMS that allows one transaction per token will then refuse a later scenario that starts another one with the same token. Close the open transaction in the CSMS, or use a fresh `id_tokens.valid`, before you run again.
