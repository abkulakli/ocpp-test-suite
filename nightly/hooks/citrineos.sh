#!/bin/sh
# Trigger hooks for CitrineOS (OCPP 2.0.1 and 2.1). Each hook asks CitrineOS's REST API to send one
# CSMS request to the charge point; the profile in nightly/profiles/citrineos.yaml calls this
# script.
#
#   nightly/hooks/citrineos.sh <hook name>
#
# Inputs from ocpp-test: OCPP_CP_ID, OCPP_EVSE_ID, OCPP_CONNECTOR_ID, OCPP_ID_TOKEN,
# OCPP_TRANSACTION_ID. Optional input from you: CITRINEOS_API (default http://127.0.0.1:18080)
# and CITRINEOS_OCPP, the OCPP version whose REST routes are called: 2.0.1 (default) or 2.1.
# The 2.1 profile sets it on every hook.
#
# CitrineOS answers "sent" as soon as it has written the call to the station's socket, not when
# the station replied, so this script returns at that point; the suite then waits for the call
# to show up in the frame log. It exits 1 when CitrineOS refused the request or says the call
# was not sent (for example the station is not connected).
set -eu
hook=${1:?usage: citrineos.sh <hook name>}
base=${CITRINEOS_API:-http://127.0.0.1:18080}
cp=${OCPP_CP_ID:?OCPP_CP_ID is set by ocpp-test}
evse=${OCPP_EVSE_ID:-1}
connector=${OCPP_CONNECTOR_ID:-1}
tenant=1
ocpp=${CITRINEOS_OCPP:-2.0.1}
case "$ocpp" in
  2.0.1|2.1) ;;
  *) echo "citrineos.sh: CITRINEOS_OCPP must be 2.0.1 or 2.1, got '$ocpp'" >&2; exit 2 ;;
esac

case "$hook" in
  request_start)
    path=evdriver/requestStartTransaction
    body=$(printf '{"remoteStartId":%s,"evseId":%s,"idToken":{"idToken":"%s","type":"ISO14443"}}' \
      "$(date +%s)" "$evse" "${OCPP_ID_TOKEN:?no id token}") ;;
  request_stop)
    path=evdriver/requestStopTransaction
    body=$(printf '{"transactionId":"%s"}' "${OCPP_TRANSACTION_ID:?no transaction is running}") ;;
  reset_on_idle)
    path=configuration/reset
    body='{"type":"OnIdle"}' ;;
  reset_with_transaction)
    path=configuration/reset
    body='{"type":"Immediate"}' ;;
  get_variables)
    path=monitoring/getVariables
    body='{"getVariableData":[{"component":{"name":"OCPPCommCtrlr"},"variable":{"name":"HeartbeatInterval"}}]}' ;;
  set_variables)
    path=monitoring/setVariables
    body='{"setVariableData":[{"attributeValue":"300","component":{"name":"OCPPCommCtrlr"},"variable":{"name":"HeartbeatInterval"}}]}' ;;
  trigger_status_notification)
    path=configuration/triggerMessage
    body=$(printf '{"requestedMessage":"StatusNotification","evse":{"id":%s,"connectorId":%s}}' "$evse" "$connector") ;;
  change_availability_inoperative)
    path=configuration/changeAvailability
    body=$(printf '{"operationalStatus":"Inoperative","evse":{"id":%s}}' "$evse") ;;
  change_availability_operative)
    path=configuration/changeAvailability
    body=$(printf '{"operationalStatus":"Operative","evse":{"id":%s}}' "$evse") ;;
  clear_cache)
    path=evdriver/clearCache
    body='{}' ;;
  unlock_connector)
    path=evdriver/unlockConnector
    body=$(printf '{"evseId":%s,"connectorId":%s}' "$evse" "$connector") ;;
  data_transfer)
    path=configuration/dataTransfer
    body='{"vendorId":"org.example.ocpp-test-suite","messageId":"Ping","data":"hello"}' ;;
  get_local_list_version)
    path=evdriver/getLocalListVersion
    body='{}' ;;
  trigger_heartbeat)
    path=configuration/triggerMessage
    body='{"requestedMessage":"Heartbeat"}' ;;
  get_base_report)
    path=reporting/getBaseReport
    body=$(printf '{"requestId":%s,"reportBase":"SummaryInventory"}' "$(date +%s)") ;;
  get_composite_schedule)
    path=smartcharging/getCompositeSchedule
    body=$(printf '{"duration":3600,"evseId":%s}' "$evse") ;;
  get_log)
    path=reporting/getLog
    body=$(printf '{"logType":"DiagnosticsLog","requestId":%s,"log":{"remoteLocation":"ftp://upload.example.invalid/logs"}}' "$(date +%s)") ;;
  get_variables_many)
    path=monitoring/getVariables
    body='{"getVariableData":[{"component":{"name":"OCPPCommCtrlr"},"variable":{"name":"HeartbeatInterval"}},{"component":{"name":"AuthCtrlr"},"variable":{"name":"Enabled"}}]}' ;;
  set_variables_many)
    path=monitoring/setVariables
    body='{"setVariableData":[{"attributeValue":"300","component":{"name":"OCPPCommCtrlr"},"variable":{"name":"HeartbeatInterval"}},{"attributeValue":"60","component":{"name":"SampledDataCtrlr"},"variable":{"name":"TxUpdatedInterval"}}]}' ;;
  get_report_configuration)
    path=reporting/getBaseReport
    body=$(printf '{"requestId":%s,"reportBase":"ConfigurationInventory"}' "$(date +%s)") ;;
  get_report_full)
    path=reporting/getBaseReport
    body=$(printf '{"requestId":%s,"reportBase":"FullInventory"}' "$(date +%s)") ;;
  reset_evse_on_idle)
    path=configuration/reset
    body=$(printf '{"type":"OnIdle","evseId":%s}' "$evse") ;;
  reset_evse_immediate)
    path=configuration/reset
    body=$(printf '{"type":"Immediate","evseId":%s}' "$evse") ;;
  set_network_profile)
    path=configuration/setNetworkProfile
    body='{"configurationSlot":1,"connectionData":{"ocppVersion":"OCPP20","ocppTransport":"JSON","ocppCsmsUrl":"wss://csms.example.invalid/ocpp","messageTimeout":30,"securityProfile":2,"ocppInterface":"Wired0"}}' ;;
  get_security_log)
    path=reporting/getLog
    body=$(printf '{"logType":"SecurityLog","requestId":%s,"log":{"remoteLocation":"ftp://upload.example.invalid/logs"}}' "$(date +%s)") ;;
  trigger_meter_values)
    path=configuration/triggerMessage
    body=$(printf '{"requestedMessage":"MeterValues","evse":{"id":%s}}' "$evse") ;;
  trigger_meter_values_all)
    path=configuration/triggerMessage
    body='{"requestedMessage":"MeterValues"}' ;;
  trigger_transaction_event)
    path=configuration/triggerMessage
    body=$(printf '{"requestedMessage":"TransactionEvent","evse":{"id":%s}}' "$evse") ;;
  trigger_transaction_event_all)
    path=configuration/triggerMessage
    body='{"requestedMessage":"TransactionEvent"}' ;;
  trigger_log_status)
    path=configuration/triggerMessage
    body='{"requestedMessage":"LogStatusNotification"}' ;;
  trigger_firmware_status)
    path=configuration/triggerMessage
    body='{"requestedMessage":"FirmwareStatusNotification"}' ;;
  change_connector_inoperative)
    path=configuration/changeAvailability
    body=$(printf '{"operationalStatus":"Inoperative","evse":{"id":%s,"connectorId":%s}}' "$evse" "$connector") ;;
  change_connector_operative)
    path=configuration/changeAvailability
    body=$(printf '{"operationalStatus":"Operative","evse":{"id":%s,"connectorId":%s}}' "$evse" "$connector") ;;
  change_station_inoperative)
    path=configuration/changeAvailability
    body='{"operationalStatus":"Inoperative"}' ;;
  change_station_operative)
    path=configuration/changeAvailability
    body='{"operationalStatus":"Operative"}' ;;
  get_transaction_status)
    path=transactions/getTransactionStatus
    body=$(printf '{"transactionId":"%s"}' "${OCPP_TRANSACTION_ID:?no transaction is running}") ;;
  get_transaction_status_all)
    path=transactions/getTransactionStatus
    body='{}' ;;
  *)
    echo "citrineos.sh: unknown hook '$hook'" >&2
    exit 2 ;;
esac

out=$(mktemp)
trap 'rm -f "$out"' EXIT
code=$(curl -sS -m 20 -o "$out" -w '%{http_code}' -H 'Content-Type: application/json' -d "$body" \
  "$base/ocpp/$ocpp/$path?identifier=$cp&tenantId=$tenant") || {
  echo "citrineos.sh: $path: no answer from $base" >&2
  exit 1
}
if [ "$code" -lt 200 ] || [ "$code" -ge 300 ]; then
  echo "citrineos.sh: $path: HTTP $code: $(head -c 300 "$out")" >&2
  exit 1
fi
python3 -I - "$out" "$path" <<'PY'
import json, sys

path, name = sys.argv[1:3]
reply = json.load(open(path))
if not reply or not all(item.get("success") for item in reply):
    print(f"citrineos.sh: {name}: {json.dumps(reply)[:300]}", file=sys.stderr)
    sys.exit(1)
PY
