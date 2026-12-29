#!/bin/sh
# Trigger hooks for CitrineOS (OCPP 2.0.1 and 2.1). Each hook asks CitrineOS's REST API to send one
# CSMS request to the charge point; the profile in nightly/profiles/citrineos.yaml calls this
# script.
#
#   nightly/hooks/citrineos.sh <hook name>
#
# Inputs from ocpp-test: OCPP_CP_ID, OCPP_EVSE_ID, OCPP_CONNECTOR_ID, OCPP_ID_TOKEN,
# OCPP_TRANSACTION_ID, OCPP_RESERVATION_ID, OCPP_CHARGING_PROFILE_ID, OCPP_DISPLAY_MESSAGE_ID,
# OCPP_MONITOR_ID. Optional input from you: CITRINEOS_API (default
# http://127.0.0.1:18080) and CITRINEOS_OCPP, the OCPP version whose REST routes are called: 2.0.1
# (default) or 2.1. The 2.1 profile sets it on every hook.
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

# Runs openssl and keeps what it says, to show when it fails. Keys and signatures go to files
# (-keyout, -out), so none of them is in that output.
quiet_openssl() {
  openssl "$@" 2>"$work/openssl.log" || {
    echo "citrineos.sh: openssl could not run $1:" >&2
    tail -n 5 "$work/openssl.log" >&2
    return 1
  }
}

# A self-signed certificate and its key in a new folder, made for this one request, so no key or
# certificate is kept anywhere. The argument is the common name. The caller is a subshell, so the
# folder goes when it ends.
throwaway_certificate() {
  command -v openssl >/dev/null 2>&1 || {
    echo "citrineos.sh: openssl is not installed, and this hook needs it to make a certificate" >&2
    exit 1
  }
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  quiet_openssl req -x509 -newkey rsa:2048 -nodes -days 2 \
    -subj "/O=OpenOCPPTest/CN=$1" -keyout "$work/key" -out "$work/cert"
}

# An InstallCertificate request that carries a throwaway root as the type in the argument.
install_certificate() (
  throwaway_certificate "OCPP test root"
  python3 -I - "$1" "$work/cert" <<'PY'
import json, sys

kind, cert = sys.argv[1:3]
print(json.dumps({"certificateType": kind, "certificate": open(cert).read()}))
PY
)

# A token as the JSON object the requests carry.
id_token() {
  printf '{"idToken":"%s","type":"ISO14443"}' "$1"
}

# The MD5 of a stand-in image. unpublish_firmware has to name the file publish_firmware
# announced, so both send this value. Nothing downloads it.
firmware_md5=e5f2ee65b8ce56c6d92b79b3ae976994

# The three kinds of monitor a monitoring report can be asked for, and one monitored variable.
every_criterion='["ThresholdMonitoring","DeltaMonitoring","PeriodicMonitoring"]'
station_power='{"component":{"name":"ChargingStation"},"variable":{"name":"Power"}}'

# A new upper threshold monitor of severity 4 on the Power of the component in the argument.
upper_threshold() {
  printf '{"value":11000,"type":"UpperThreshold","severity":4,"component":%s,"variable":{"name":"Power"}}' "$1"
}

# The group of the valid and the sibling token, as nightly/citrineos/seed.sh adds it.
group_token='{"idToken":"C0DE0001","type":"Central"}'

# A SendLocalList request. The arguments are the update type and, unless the list is to be left
# out, its entries. The version number is the clock, so it grows from one request to the next.
local_list() {
  sleep 1 # two requests in the same second would get the same number, which CitrineOS refuses
  version=$(date +%s) || return 1
  if [ -n "${2:-}" ]; then
    printf '{"versionNumber":%s,"updateType":"%s","localAuthorizationList":[%s]}' "$version" "$1" "$2"
  else
    printf '{"versionNumber":%s,"updateType":"%s"}' "$version" "$1"
  fi
}

# A list entry: the token, its status and, with a third argument, the group.
list_entry() {
  holder=$(id_token "$1") || return 1
  printf '{"idToken":%s,"idTokenInfo":{"status":"%s"%s}}' "$holder" "$2" \
    "${3:+,\"groupIdToken\":$group_token}"
}

# The time this many seconds from now, in UTC. date(1) has no portable way to say it.
seconds_ahead() {
  python3 -I -c 'import sys
from datetime import datetime, timedelta, timezone
when = datetime.now(timezone.utc) + timedelta(seconds=int(sys.argv[1]))
print(when.strftime("%Y-%m-%dT%H:%M:%S.000Z"))' "$1"
}

# A ReserveNow request for the valid token. The arguments are the seconds until it expires and
# further JSON members, each with its leading comma.
# A value is assigned before it is used: a failure inside an argument of printf would be lost.
reserve() {
  : "${OCPP_ID_TOKEN:?no id token}"
  number=${OCPP_RESERVATION_ID:-}
  [ -n "$number" ] || number=$(date +%s) || return 1
  expiry=$(seconds_ahead "$1") || return 1
  holder=$(id_token "$OCPP_ID_TOKEN") || return 1
  printf '{"id":%s,"expiryDateTime":"%s","idToken":%s%s}' "$number" "$expiry" "$holder" "${2:-}"
}

# A number for a new charging schedule. CitrineOS keeps the ones it has sent, so it is random.
new_number() {
  python3 -I -c 'import secrets; print(1 + secrets.randbelow(2**31 - 1))'
}

# A SetChargingProfile request. The arguments are the EVSE, the purpose, the kind, the limit in
# amperes, further members of the profile and further members of its schedule, each with its
# leading comma. An Absolute or Recurring schedule starts now; the others have no start.
# The profile keeps OCPP_CHARGING_PROFILE_ID when it is set. Else there is one id for each EVSE
# and purpose, so a later send replaces the earlier profile instead of adding a second one at the
# same stack level (K01.FR.05, K01.FR.06). The default for EVSE 0 takes another stack level than
# the one for a single EVSE, which a station would refuse otherwise (K01.FR.52, K01.FR.53).
charging_profile() {
  number=${OCPP_CHARGING_PROFILE_ID:-}
  if [ -z "$number" ]; then
    case "$2" in
      TxDefaultProfile) number=$((1000 + $1)) ;;
      ChargingStationMaxProfile) number=$((2000 + $1)) ;;
      *) number=$((3000 + $1)) ;;
    esac
  fi
  level=0
  if [ "$2" = TxDefaultProfile ] && [ "$1" = 0 ]; then
    level=1
  fi
  schedule=$(new_number) || return 1
  start=
  case "$3" in
    Absolute|Recurring)
      begins=$(seconds_ahead 0) || return 1
      start="\"startSchedule\":\"$begins\"," ;;
  esac
  printf '{"evseId":%s,"chargingProfile":{"id":%s,"stackLevel":%s,"chargingProfilePurpose":"%s","chargingProfileKind":"%s"%s,"chargingSchedule":[{"id":%s,%s"chargingRateUnit":"A"%s,"chargingSchedulePeriod":[{"startPeriod":0,"limit":%s}]}]}}' \
    "$1" "$number" "$level" "$2" "$3" "${5:-}" "$schedule" "$start" "${6:-}" "$4"
}

# A SetChargingProfile request for a V2X operation mode, in watts. The arguments are the operation
# mode and, when the one schedule period holds more, those members with their leading comma. It is
# a TxProfile when OCPP_TRANSACTION_ID names a running transaction, else a TxDefaultProfile. The
# profile is Relative and its period has a limit: CitrineOS refuses the kind Dynamic and a period
# without a limit.
v2x_profile() {
  number=${OCPP_CHARGING_PROFILE_ID:-$((4000 + evse))}
  schedule=$(new_number) || return 1
  purpose=TxDefaultProfile
  running=
  if [ -n "${OCPP_TRANSACTION_ID:-}" ]; then
    purpose=TxProfile
    running=",\"transactionId\":\"$OCPP_TRANSACTION_ID\""
  fi
  printf '{"evseId":%s,"chargingProfile":{"id":%s,"stackLevel":0,"chargingProfilePurpose":"%s","chargingProfileKind":"Relative"%s,"chargingSchedule":[{"id":%s,"chargingRateUnit":"W","chargingSchedulePeriod":[{"startPeriod":0,"limit":11000,"operationMode":"%s"%s}]}]}}' \
    "$evse" "$number" "$purpose" "$running" "$schedule" "$1" "${2:-}"
}

# A GetChargingProfiles request. The arguments are the criteria and further members, each with
# its trailing comma.
charging_profiles_request() {
  asked=$(date +%s) || return 1
  printf '{"requestId":%s,%s"chargingProfile":{%s}}' "$asked" "${2:-}" "$1"
}

# A CustomerInformation request. The arguments are the report flag, the clear flag and the JSON
# member that names the customer.
customer_information() {
  printf '{"requestId":%s,"report":%s,"clear":%s,%s}' "$(date +%s)" "$1" "$2" "$3"
}

token_reference() {
  printf '"idToken":{"idToken":"%s","type":"ISO14443"}' "${OCPP_ID_TOKEN:?no id token}"
}

# An UpdateFirmware request. The signature is made over a stand-in image with the key of a
# throwaway certificate. The station of the rig downloads and verifies nothing. The first
# argument is how many seconds ahead the retrieve date is, the second the same for the install
# date (none: no install date).
update_firmware() (
  throwaway_certificate "OCPP test signing"
  printf 'stand-in firmware image\n' >"$work/image"
  quiet_openssl dgst -sha256 -sigopt rsa_padding_mode:pss -sign "$work/key" \
    -out "$work/signature" "$work/image"
  python3 -I - "$(date +%s)" "$work/cert" "$work/signature" "$1" "${2:-}" <<'PY'
import base64, json, sys
from datetime import datetime, timedelta, timezone

request_id, cert, signature, retrieve_in, install_in = sys.argv[1:6]


def ahead(seconds):
    when = datetime.now(timezone.utc) + timedelta(seconds=int(seconds))
    return when.strftime("%Y-%m-%dT%H:%M:%S.000Z")


firmware = {
    "location": "https://download.example.invalid/firmware.bin",
    "retrieveDateTime": ahead(retrieve_in),
    "signingCertificate": open(cert).read(),
    "signature": base64.b64encode(open(signature, "rb").read()).decode(),
}
if install_in:
    firmware["installDateTime"] = ahead(install_in)
print(json.dumps({"requestId": int(request_id), "firmware": firmware}))
PY
)

# A SetDisplayMessage request: a message of normal priority in US English. The argument holds
# further members of the message, each with its leading comma. The message keeps
# OCPP_DISPLAY_MESSAGE_ID when it is set, so a second send replaces the first.
display_message() {
  number=${OCPP_DISPLAY_MESSAGE_ID:-}
  [ -n "$number" ] || number=$(new_number) || return 1
  printf '{"message":{"id":%s,"priority":"NormalCycle"%s,"message":{"format":"UTF8","language":"en-US","content":"OCPP test message"}}}' \
    "$number" "${1:-}"
}

# A GetDisplayMessages request. The argument holds the filters, each with its leading comma.
display_messages_request() {
  asked=$(date +%s) || return 1
  printf '{"requestId":%s%s}' "$asked" "${1:-}"
}

# The start and the end of a message shown from one hour ahead for one hour.
display_times() {
  begins=$(seconds_ahead 3600) || return 1
  ends=$(seconds_ahead 7200) || return 1
  printf ',"startDateTime":"%s","endDateTime":"%s"' "$begins" "$ends"
}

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
  set_network_variables)
    # Slot 2 is not in the priority list of the rig's station. One request writes the whole
    # connection, without APN or VPN.
    path=monitoring/setVariables
    body=
    for pair in OcppCsmsUrl=wss://csms.example.invalid/ocpp OcppTransport=JSON OcppInterface=Wired0 \
      MessageTimeout=30 SecurityProfile=2 ApnEnabled=false VpnEnabled=false; do
      body="$body${body:+,}$(printf '{"attributeValue":"%s","component":{"name":"NetworkConfiguration","instance":"2"},"variable":{"name":"%s"}}' \
        "${pair#*=}" "${pair%%=*}")"
    done
    body="{\"setVariableData\":[$body]}" ;;
  set_default_tariff)
    # A new tariff id on every call, as the station refuses one it already holds.
    path=transactions/setDefaultTariff
    number=$(new_number)
    body=$(printf '{"evseId":%s,"tariff":{"tariffId":"OTS-%s","currency":"EUR","energy":{"prices":[{"priceKwh":0.25}]}}}' "$evse" "$number") ;;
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
  update_firmware)
    path=configuration/updateFirmware
    body=$(update_firmware 0) ;;
  update_firmware_install_later)
    path=configuration/updateFirmware
    body=$(update_firmware 0 600) ;;
  update_firmware_download_later)
    path=configuration/updateFirmware
    body=$(update_firmware 600) ;;
  publish_firmware)
    path=configuration/publishFirmware
    number=$(date +%s)
    body=$(printf '{"requestId":%s,"location":"https://download.example.invalid/firmware.bin","checksum":"%s"}' "$number" "$firmware_md5") ;;
  unpublish_firmware)
    path=configuration/unpublishFirmware
    body=$(printf '{"checksum":"%s"}' "$firmware_md5") ;;
  install_csms_root)
    path=certificates/installCertificate
    body=$(install_certificate CSMSRootCertificate) ;;
  install_manufacturer_root)
    path=certificates/installCertificate
    body=$(install_certificate ManufacturerRootCertificate) ;;
  install_v2g_root)
    path=certificates/installCertificate
    body=$(install_certificate V2GRootCertificate) ;;
  install_mo_root)
    path=certificates/installCertificate
    body=$(install_certificate MORootCertificate) ;;
  list_v2g_root)
    path=certificates/getInstalledCertificateIds
    body='{"certificateType":["V2GRootCertificate"]}' ;;
  list_v2g_chain)
    path=certificates/getInstalledCertificateIds
    body='{"certificateType":["V2GCertificateChain"]}' ;;
  list_mo_root)
    path=certificates/getInstalledCertificateIds
    body='{"certificateType":["MORootCertificate"]}' ;;
  list_csms_root)
    path=certificates/getInstalledCertificateIds
    body='{"certificateType":["CSMSRootCertificate"]}' ;;
  list_manufacturer_root)
    path=certificates/getInstalledCertificateIds
    body='{"certificateType":["ManufacturerRootCertificate"]}' ;;
  list_two_certificate_types)
    path=certificates/getInstalledCertificateIds
    body='{"certificateType":["CSMSRootCertificate","ManufacturerRootCertificate"]}' ;;
  list_all_certificates)
    path=certificates/getInstalledCertificateIds
    body='{}' ;;
  delete_certificate)
    # The first of the two certificates the station reports (docs/profile.md).
    path=certificates/deleteCertificate
    name_hash=$(printf '12345678%.0s' 1 2 3 4 5 6 7 8 9 10 11 12)
    key_hash=$(printf '98765432%.0s' 1 2 3 4 5 6 7 8 9 10 11 12)
    body=$(printf '{"certificateHashData":{"hashAlgorithm":"SHA384","issuerNameHash":"%s","issuerKeyHash":"%s","serialNumber":"1001"}}' "$name_hash" "$key_hash") ;;
  send_local_list_full)
    path=evdriver/sendLocalList
    entry=$(list_entry "${OCPP_ID_TOKEN:?no id token}" Accepted)
    body=$(local_list Full "$entry") ;;
  send_local_list_differential)
    path=evdriver/sendLocalList
    entry=$(list_entry "${OCPP_ID_TOKEN:?no id token}" Accepted)
    body=$(local_list Differential "$entry") ;;
  send_local_list_remove)
    path=evdriver/sendLocalList
    holder=$(id_token "${OCPP_ID_TOKEN:?no id token}")
    entry=$(printf '{"idToken":%s}' "$holder")
    body=$(local_list Differential "$entry") ;;
  send_local_list_empty)
    path=evdriver/sendLocalList
    body=$(local_list Full) ;;
  send_local_list_group)
    path=evdriver/sendLocalList
    entry=$(list_entry "${OCPP_ID_TOKEN:?no id token}" Accepted group)
    sibling=$(list_entry A1B2C3D5 Accepted group)
    body=$(local_list Full "$entry,$sibling") ;;
  send_local_list_blocked)
    path=evdriver/sendLocalList
    entry=$(list_entry B10CBEEF Blocked)
    body=$(local_list Full "$entry") ;;
  reserve_now)
    path=evdriver/reserveNow
    body=$(reserve 3600 ",\"evseId\":$evse") ;;
  reserve_now_short)
    path=evdriver/reserveNow
    body=$(reserve 50 ",\"evseId\":$evse") ;;
  reserve_now_station)
    path=evdriver/reserveNow
    body=$(reserve 3600) ;;
  reserve_now_connector_type)
    path=evdriver/reserveNow
    body=$(reserve 3600 ',"connectorType":"cType2"') ;;
  reserve_now_parent)
    path=evdriver/reserveNow
    body=$(reserve 3600 ",\"evseId\":$evse,\"groupIdToken\":$group_token") ;;
  cancel_reservation)
    path=evdriver/cancelReservation
    body=$(printf '{"reservationId":%s}' "${OCPP_RESERVATION_ID:?no reservation id}") ;;
  set_default_profile)
    path=smartcharging/setChargingProfile
    body=$(charging_profile "$evse" TxDefaultProfile Relative 16) ;;
  replace_default_profile)
    path=smartcharging/setChargingProfile
    : "${OCPP_CHARGING_PROFILE_ID:?no charging profile id}"
    body=$(charging_profile "$evse" TxDefaultProfile Relative 16) ;;
  set_default_profile_all)
    path=smartcharging/setChargingProfile
    body=$(charging_profile 0 TxDefaultProfile Relative 16) ;;
  set_station_max_profile)
    path=smartcharging/setChargingProfile
    body=$(charging_profile 0 ChargingStationMaxProfile Absolute 32) ;;
  set_recurring_profile)
    path=smartcharging/setChargingProfile
    body=$(charging_profile "$evse" TxDefaultProfile Recurring 10 ',"recurrencyKind":"Daily"') ;;
  set_transaction_profile)
    path=smartcharging/setChargingProfile
    running=${OCPP_TRANSACTION_ID:?no transaction is running}
    body=$(charging_profile "$evse" TxProfile Relative 12 ",\"transactionId\":\"$running\"") ;;
  clear_charging_profile)
    path=smartcharging/clearChargingProfile
    body=$(printf '{"chargingProfileId":%s}' "${OCPP_CHARGING_PROFILE_ID:?no charging profile id}") ;;
  clear_charging_profile_criteria)
    path=smartcharging/clearChargingProfile
    body='{"chargingProfileCriteria":{"chargingProfilePurpose":"TxDefaultProfile","stackLevel":0}}' ;;
  get_charging_profiles_station)
    path=smartcharging/getChargingProfiles
    body=$(charging_profiles_request '"chargingProfilePurpose":"ChargingStationMaxProfile"' '"evseId":0,') ;;
  get_charging_profiles_evse)
    path=smartcharging/getChargingProfiles
    body=$(charging_profiles_request '"chargingProfilePurpose":"TxDefaultProfile"' "\"evseId\":$evse,") ;;
  get_charging_profiles_evse_level)
    path=smartcharging/getChargingProfiles
    body=$(charging_profiles_request '"chargingProfilePurpose":"TxDefaultProfile","stackLevel":0' "\"evseId\":$evse,") ;;
  get_charging_profiles_by_id)
    path=smartcharging/getChargingProfiles
    # The id set_default_profile uses for this EVSE.
    number=${OCPP_CHARGING_PROFILE_ID:-$((1000 + evse))}
    body=$(charging_profiles_request "\"chargingProfileId\":[$number]") ;;
  get_charging_profiles_by_source)
    path=smartcharging/getChargingProfiles
    body=$(charging_profiles_request '"chargingLimitSource":["EMS"]') ;;
  request_start_with_profile)
    path=evdriver/requestStartTransaction
    holder=$(id_token "${OCPP_ID_TOKEN:?no id token}")
    started=$(date +%s)
    profile=$(charging_profile "$evse" TxProfile Relative 12)
    # The profile builder's object, with the start request's members put in front.
    body=$(printf '{"remoteStartId":%s,"idToken":%s,%s' "$started" "$holder" "${profile#?}") ;;
  get_composite_schedule_station)
    path=smartcharging/getCompositeSchedule
    body='{"duration":3600,"evseId":0}' ;;
  report_customer)
    path=reporting/customerInformation
    reference=$(token_reference)
    body=$(customer_information true false "$reference") ;;
  clear_customer)
    path=reporting/customerInformation
    reference=$(token_reference)
    body=$(customer_information false true "$reference") ;;
  clear_and_report_customer)
    path=reporting/customerInformation
    reference=$(token_reference)
    body=$(customer_information true true "$reference") ;;
  clear_and_report_customer_id)
    path=reporting/customerInformation
    body=$(customer_information true true '"customerIdentifier":"OTS-CUSTOMER-0001"') ;;
  clear_and_report_customer_certificate)
    # The invented certificate docs/profile.md gives.
    path=reporting/customerInformation
    name_hash=$(printf '24683579%.0s' 1 2 3 4 5 6 7 8)
    key_hash=$(printf '97531864%.0s' 1 2 3 4 5 6 7 8)
    reference=$(printf '"customerCertificate":{"hashAlgorithm":"SHA256","issuerNameHash":"%s","issuerKeyHash":"%s","serialNumber":"7001"}' "$name_hash" "$key_hash")
    body=$(customer_information true true "$reference") ;;
  get_monitoring_report_all)
    path=reporting/getMonitoringReport
    number=$(date +%s)
    body=$(printf '{"requestId":%s}' "$number") ;;
  get_monitoring_report_criteria)
    path=reporting/getMonitoringReport
    number=$(date +%s)
    body=$(printf '{"requestId":%s,"monitoringCriteria":%s}' "$number" "$every_criterion") ;;
  get_monitoring_report_variable)
    path=reporting/getMonitoringReport
    number=$(date +%s)
    body=$(printf '{"requestId":%s,"componentVariable":[%s]}' "$number" "$station_power") ;;
  get_monitoring_report_both)
    path=reporting/getMonitoringReport
    number=$(date +%s)
    evse_power=$(printf '{"component":{"name":"EVSE","evse":{"id":%s}},"variable":{"name":"Power"}}' "$evse")
    body=$(printf '{"requestId":%s,"monitoringCriteria":%s,"componentVariable":[%s,%s]}' "$number" "$every_criterion" "$station_power" "$evse_power") ;;
  get_report_custom)
    path=reporting/getReport
    number=$(date +%s)
    station_state='{"component":{"name":"ChargingStation"},"variable":{"name":"AvailabilityState"}}'
    evse_state=$(printf '{"component":{"name":"EVSE","evse":{"id":%s}},"variable":{"name":"AvailabilityState"}}' "$evse")
    body=$(printf '{"requestId":%s,"componentCriteria":["Active","Available","Enabled","Problem"],"componentVariable":[%s,%s]}' "$number" "$station_state" "$evse_state") ;;
  set_monitoring_base)
    path=monitoring/setMonitoringBase
    body='{"monitoringBase":"All"}' ;;
  set_variable_monitoring)
    path=monitoring/setVariableMonitoring
    monitor=$(upper_threshold '{"name":"ChargingStation"}')
    body=$(printf '{"setMonitoringData":[%s]}' "$monitor") ;;
  set_variable_monitoring_many)
    path=monitoring/setVariableMonitoring
    station_monitor=$(upper_threshold '{"name":"ChargingStation"}')
    component=$(printf '{"name":"EVSE","evse":{"id":%s}}' "$evse")
    evse_monitor=$(upper_threshold "$component")
    body=$(printf '{"setMonitoringData":[%s,%s]}' "$station_monitor" "$evse_monitor") ;;
  set_variable_monitoring_periodic)
    path=monitoring/setVariableMonitoring
    body='{"setMonitoringData":[{"value":900,"type":"Periodic","severity":8,"component":{"name":"ChargingStation"},"variable":{"name":"Power"}}]}' ;;
  set_monitoring_level)
    path=monitoring/setMonitoringLevel
    body='{"severity":4}' ;;
  clear_variable_monitoring)
    path=monitoring/clearVariableMonitoring
    : "${OCPP_MONITOR_ID:?no monitor id}"
    body=$(printf '{"id":[%s]}' "$OCPP_MONITOR_ID") ;;
  set_display_message)
    path=configuration/setDisplayMessage
    body=$(display_message) ;;
  set_display_message_state)
    path=configuration/setDisplayMessage
    body=$(display_message ',"state":"Idle"') ;;
  set_display_message_transaction)
    path=configuration/setDisplayMessage
    running=${OCPP_TRANSACTION_ID:?no transaction is running}
    body=$(display_message ",\"transactionId\":\"$running\"") ;;
  set_display_message_scheduled)
    path=configuration/setDisplayMessage
    times=$(display_times)
    body=$(display_message "$times") ;;
  set_display_message_scheduled_transaction)
    path=configuration/setDisplayMessage
    running=${OCPP_TRANSACTION_ID:?no transaction is running}
    times=$(display_times)
    body=$(display_message ",\"transactionId\":\"$running\"$times") ;;
  get_display_messages_all)
    path=configuration/getDisplayMessages
    body=$(display_messages_request) ;;
  get_display_messages_by_id)
    path=configuration/getDisplayMessages
    number=${OCPP_DISPLAY_MESSAGE_ID:?no display message id}
    body=$(display_messages_request ",\"id\":[$number]") ;;
  get_display_messages_by_priority)
    path=configuration/getDisplayMessages
    body=$(display_messages_request ',"priority":"NormalCycle"') ;;
  get_display_messages_by_state)
    path=configuration/getDisplayMessages
    body=$(display_messages_request ',"state":"Idle"') ;;
  clear_display_message)
    path=configuration/clearDisplayMessage
    number=${OCPP_DISPLAY_MESSAGE_ID:?no display message id}
    body=$(printf '{"id":%s}' "$number") ;;
  cost_updated)
    path=transactions/costUpdated
    running=${OCPP_TRANSACTION_ID:?no transaction is running}
    body=$(printf '{"totalCost":4.5,"transactionId":"%s"}' "$running") ;;
  set_profile_offline_duration)
    path=smartcharging/setChargingProfile
    body=$(charging_profile "$evse" TxDefaultProfile Relative 16 ',"maxOfflineDuration":600,"invalidAfterOfflineDuration":true') ;;
  set_profile_limit_at_soc)
    path=smartcharging/setChargingProfile
    body=$(charging_profile "$evse" TxDefaultProfile Relative 16 '' ',"limitAtSoC":{"soc":80,"limit":6}') ;;
  set_profile_randomized_delay)
    path=smartcharging/setChargingProfile
    body=$(charging_profile "$evse" TxDefaultProfile Relative 16 '' ',"randomizedDelay":600') ;;
  set_variable_monitoring_stream)
    path=monitoring/setVariableMonitoring
    body='{"setMonitoringData":[{"value":60,"type":"Periodic","severity":8,"periodicEventStream":{"interval":60},"component":{"name":"ChargingStation"},"variable":{"name":"Power"}}]}' ;;
  set_display_message_languages)
    path=configuration/setDisplayMessage
    body=$(display_message ',"messageExtra":[{"format":"UTF8","language":"tr-TR","content":"OCPP deneme iletisi"}]') ;;
  set_v2x_external_setpoint)
    path=smartcharging/setChargingProfile
    body=$(v2x_profile ExternalSetpoint) ;;
  set_v2x_external_limit)
    path=smartcharging/setChargingProfile
    body=$(v2x_profile ExternalLimits) ;;
  set_v2x_load_balancing)
    path=smartcharging/setChargingProfile
    body=$(v2x_profile LocalLoadBalancing) ;;
  set_v2x_central_schedule)
    path=smartcharging/setChargingProfile
    body=$(v2x_profile CentralSetpoint ',"setpoint":-5000') ;;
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
