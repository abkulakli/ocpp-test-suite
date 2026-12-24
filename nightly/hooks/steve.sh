#!/bin/sh
# Trigger hooks for SteVe (OCPP 1.6J). Each hook asks SteVe's REST API to send one CSMS
# request to the charge point; the profile in nightly/profiles/steve.yaml calls this script.
#
#   nightly/hooks/steve.sh <hook name>
#
# Inputs from ocpp-test: OCPP_CP_ID, OCPP_CONNECTOR_ID, OCPP_ID_TOKEN, OCPP_TRANSACTION_ID,
# OCPP_RESERVATION_ID.
# Inputs from you: STEVE_PASSWORD (required; the password you started the stack with) and
# STEVE_URL (default http://127.0.0.1:18180/steve). The charging profile hooks send the profiles
# nightly/steve/seed.sh stored; STEVE_DEFAULT_PROFILE_PK and STEVE_TX_PROFILE_PK name others.
#
# SteVe's API answers after the station has replied, so this script returns once the station
# answered or the 20 second limit ran out. It exits 1 when SteVe could not send the request
# (station not connected) or the station answered with an error.
set -eu
hook=${1:?usage: steve.sh <hook name>}
base=${STEVE_URL:-http://127.0.0.1:18180/steve}
: "${STEVE_PASSWORD:?export STEVE_PASSWORD (the password the SteVe stack was started with)}"
cp=${OCPP_CP_ID:?OCPP_CP_ID is set by ocpp-test}
connector=${OCPP_CONNECTOR_ID:-1}

# Under dash the EXIT trap does not run when a signal ends the shell, so a signal becomes an exit.
# A subshell does not inherit these: call this wherever a temporary file is made.
exit_on_signals() {
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
}

# Signs in to the admin page, for the things SteVe has no REST call for. The session is kept in
# a new folder, $work, which goes when the calling subshell ends.
sign_in() {
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  exit_on_signals
  curl -sS -m 10 -c "$work/jar" -b "$work/jar" -o "$work/page" "$base/manager/signin" || {
    echo "steve.sh: no answer from $base" >&2
    return 1
  }
  token=$(sed -n 's/.*name="_csrf" value="\([^"]*\)".*/\1/p' "$work/page" | head -n 1)
  # A good sign-in redirects to the start page; a bad one redirects back to the sign-in page.
  where=$(curl -sS -m 10 -c "$work/jar" -b "$work/jar" -o /dev/null -w '%{redirect_url}' \
    --data-urlencode "username=admin" --data-urlencode "password=$STEVE_PASSWORD" \
    --data-urlencode "_csrf=$token" "$base/manager/signin") || where=
  case $where in
    */manager/signin* | '')
      echo "steve.sh: sign-in to $base was refused (wrong STEVE_PASSWORD?)" >&2
      return 1 ;;
  esac
}

# The key of the stored charging profile with this description, read from the profile list.
profile_pk() { # description
  sign_in || return 1
  curl -sS -f -m 10 -c "$work/jar" -b "$work/jar" -o "$work/page" \
    "$base/manager/chargingProfiles/query?description=$1" || {
    echo "steve.sh: could not read the charging profiles from $base" >&2
    return 1
  }
  pk=$(sed -n 's/.*chargingProfiles\/details\/\([0-9]*\).*/\1/p' "$work/page" | head -n 1)
  if [ -z "$pk" ]; then
    echo "steve.sh: no charging profile $1 in SteVe (run nightly/steve/seed.sh)" >&2
    return 1
  fi
  printf '%s' "$pk"
}

# SteVe deletes by the key it gave the certificate when the station reported it: the newest row
# of this charge point with the serial number 1001, the first one the suite's station reports.
installed_pk() (
  sign_in
  curl -sS -f -m 10 -c "$work/jar" -b "$work/jar" -o "$work/page" \
    -G --data-urlencode "chargeBoxId=$cp" "$base/manager/certificates/installed" || {
    echo "steve.sh: could not read the installed certificates from $base" >&2
    exit 1
  }
  python3 -I - "$work/page" "$cp" <<'PY'
import re, sys

page, cp = sys.argv[1:3]
rows = re.findall(r"<tr>(.*?)</tr>", open(page, encoding="utf-8").read(), re.DOTALL)
keys = [
    int(key)
    for row in rows
    if re.search(r"<td>\s*1001\s*</td>", row)
    for key in re.findall(rf"/certificates/installed/{re.escape(cp)}/delete/(\d+)", row)
]
if not keys:
    sys.exit("steve.sh: SteVe holds no reported certificate 1001 (run get_installed_certificates first)")
print(max(keys))
PY
)

# ReserveNow for a connector until the time `date` makes of the second argument.
reserve() { # connector lifetime
  op=ReserveNow
  expiry=$(date -u -d "$2" +%Y-%m-%dT%H:%M:%S.000Z)
  body=$(printf '{"chargeBoxIdList":["%s"],"connectorId":%s,"expiry":"%s","idTag":"%s"}' "$cp" "$1" "$expiry" "${OCPP_ID_TOKEN:?no id token}")
}

# Runs openssl and keeps what it says, to show when it fails. Keys and signatures go to files
# (-keyout, -out), so none of them is in that output.
quiet_openssl() { # what-it-makes openssl-arguments...
  made=$1
  shift
  openssl "$@" 2>"$work/openssl.log" || {
    echo "steve.sh: openssl could not $made:" >&2
    tail -n 5 "$work/openssl.log" >&2
    return 1
  }
}

# A self-signed root and its key in a new folder, made for this one request. The caller is a
# subshell, so the folder goes when it ends.
throwaway_root() {
  command -v openssl >/dev/null 2>&1 || {
    echo "steve.sh: openssl is not installed, and this hook needs it to make a root" >&2
    return 1
  }
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  exit_on_signals
  quiet_openssl "make a root" req -x509 -newkey rsa:2048 -nodes -days 2 \
    -subj "/O=OpenOCPPTest/CN=OCPP test root" -keyout "$work/key" -out "$work/root"
}

# The InstallCertificate request that carries a throwaway root as this type.
install_root() ( # type
  throwaway_root
  python3 -I - "$cp" "$1" "$work/root" <<'PY'
import json, sys

cp, kind, root = sys.argv[1:4]
print(json.dumps({"chargeBoxIdList": [cp], "certificateType": kind, "certificate": open(root).read()}))
PY
)

# The SignedUpdateFirmware request: the throwaway root signs a stand-in image and goes along as
# the signing certificate. The station downloads nothing and verifies nothing.
signed_update() (
  throwaway_root
  printf 'stand-in firmware image\n' >"$work/image"
  quiet_openssl "sign" dgst -sha256 -sigopt rsa_padding_mode:pss -sign "$work/key" \
    -out "$work/signature" "$work/image"
  python3 -I - "$cp" "$work/root" "$work/signature" "$(date -u -d '+2 seconds' +%Y-%m-%dT%H:%M:%S.000Z)" <<'PY'
import base64, json, sys

cp, root, signature, retrieve = sys.argv[1:5]
print(json.dumps({
    "chargeBoxIdList": [cp],
    "location": "https://download.example.invalid/firmware.bin",
    "retrieveDateTime": retrieve,
    "signingCertificate": open(root).read(),
    "signature": base64.b64encode(open(signature, "rb").read()).decode(),
}))
PY
)

case "$hook" in
  remote_start)
    op=RemoteStartTransaction
    body=$(printf '{"chargeBoxIdList":["%s"],"idTag":"%s","connectorId":%s}' "$cp" "${OCPP_ID_TOKEN:?no id token}" "$connector") ;;
  remote_stop)
    op=RemoteStopTransaction
    body=$(printf '{"chargeBoxIdList":["%s"],"transactionId":%s}' "$cp" "${OCPP_TRANSACTION_ID:?no transaction is running}") ;;
  reset_soft)
    op=Reset
    body=$(printf '{"chargeBoxIdList":["%s"],"resetType":"Soft"}' "$cp") ;;
  reset_hard)
    op=Reset
    body=$(printf '{"chargeBoxIdList":["%s"],"resetType":"Hard"}' "$cp") ;;
  get_configuration)
    op=GetConfiguration
    body=$(printf '{"chargeBoxIdList":["%s"]}' "$cp") ;;
  change_configuration)
    op=ChangeConfiguration
    body=$(printf '{"chargeBoxIdList":["%s"],"keyType":"PREDEFINED","confKey":"HeartbeatInterval","value":"300"}' "$cp") ;;
  trigger_status_notification)
    op=TriggerMessage
    body=$(printf '{"chargeBoxIdList":["%s"],"triggerMessage":"StatusNotification","connectorId":%s}' "$cp" "$connector") ;;
  change_availability_inoperative)
    op=ChangeAvailability
    body=$(printf '{"chargeBoxIdList":["%s"],"availType":"Inoperative","connectorId":%s}' "$cp" "$connector") ;;
  change_availability_operative)
    op=ChangeAvailability
    body=$(printf '{"chargeBoxIdList":["%s"],"availType":"Operative","connectorId":%s}' "$cp" "$connector") ;;
  clear_cache)
    op=ClearCache
    body=$(printf '{"chargeBoxIdList":["%s"]}' "$cp") ;;
  unlock_connector)
    op=UnlockConnector
    body=$(printf '{"chargeBoxIdList":["%s"],"connectorId":%s}' "$cp" "$connector") ;;
  data_transfer)
    op=DataTransfer
    body=$(printf '{"chargeBoxIdList":["%s"],"vendorId":"org.example.ocpp-test-suite","messageId":"Ping","data":"hello"}' "$cp") ;;
  get_local_list_version)
    op=GetLocalListVersion
    body=$(printf '{"chargeBoxIdList":["%s"]}' "$cp") ;;
  trigger_heartbeat)
    op=TriggerMessage
    body=$(printf '{"chargeBoxIdList":["%s"],"triggerMessage":"Heartbeat"}' "$cp") ;;
  reserve_now)
    reserve "$connector" '+1 hour' ;;
  reserve_now_short)
    reserve "$connector" '+50 seconds' ;;
  reserve_now_station)
    reserve 0 '+1 hour' ;;
  reserve_now_parent)
    # SteVe puts the parent of the token into the request by itself.
    reserve "$connector" '+1 hour' ;;
  cancel_reservation)
    op=CancelReservation
    body=$(printf '{"chargeBoxIdList":["%s"],"reservationId":%s}' "$cp" "${OCPP_RESERVATION_ID:?no reservation was made}") ;;
  set_default_profile)
    op=SetChargingProfile
    pk=${STEVE_DEFAULT_PROFILE_PK:-$(profile_pk ots-default-profile)}
    body=$(printf '{"chargeBoxIdList":["%s"],"chargingProfilePk":%s,"connectorId":%s}' "$cp" "$pk" "$connector") ;;
  set_transaction_profile)
    op=SetChargingProfile
    pk=${STEVE_TX_PROFILE_PK:-$(profile_pk ots-transaction-profile)}
    body=$(printf '{"chargeBoxIdList":["%s"],"chargingProfilePk":%s,"connectorId":%s,"transactionId":%s}' "$cp" "$pk" "$connector" "${OCPP_TRANSACTION_ID:?no transaction is running}") ;;
  remote_start_with_profile)
    op=RemoteStartTransaction
    pk=${STEVE_TX_PROFILE_PK:-$(profile_pk ots-transaction-profile)}
    body=$(printf '{"chargeBoxIdList":["%s"],"idTag":"%s","connectorId":%s,"chargingProfilePk":%s}' "$cp" "${OCPP_ID_TOKEN:?no id token}" "$connector" "$pk") ;;
  clear_charging_profile)
    op=ClearChargingProfile
    pk=${STEVE_DEFAULT_PROFILE_PK:-$(profile_pk ots-default-profile)}
    body=$(printf '{"chargeBoxIdList":["%s"],"filterType":"ChargingProfileId","chargingProfilePk":%s}' "$cp" "$pk") ;;
  get_composite_schedule)
    op=GetCompositeSchedule
    body=$(printf '{"chargeBoxIdList":["%s"],"connectorId":%s,"durationInSeconds":3600}' "$cp" "$connector") ;;
  get_diagnostics)
    op=GetDiagnostics
    body=$(printf '{"chargeBoxIdList":["%s"],"location":"ftp://upload.example.invalid/diagnostics"}' "$cp") ;;
  get_configuration_all)
    op=GetConfiguration
    body=$(printf '{"chargeBoxIdList":["%s"]}' "$cp") ;;
  get_configuration_key)
    op=GetConfiguration
    body=$(printf '{"chargeBoxIdList":["%s"],"confKeyList":["HeartbeatInterval"]}' "$cp") ;;
  unlock_unknown_connector)
    op=UnlockConnector
    body=$(printf '{"chargeBoxIdList":["%s"],"connectorId":99}' "$cp") ;;
  send_local_list_full)
    op=SendLocalList
    body=$(printf '{"chargeBoxIdList":["%s"],"listVersion":1,"updateType":"Full","addUpdateList":["%s"]}' "$cp" "${OCPP_ID_TOKEN:?no id token}") ;;
  send_local_list_differential)
    op=SendLocalList
    body=$(printf '{"chargeBoxIdList":["%s"],"listVersion":2,"updateType":"Differential","addUpdateList":["%s"]}' "$cp" "${OCPP_ID_TOKEN:?no id token}") ;;
  update_firmware)
    op=UpdateFirmware
    retrieve=$(date -u -d '+2 seconds' +%Y-%m-%dT%H:%M:%S.000Z)
    body=$(printf '{"chargeBoxIdList":["%s"],"location":"ftp://download.example.invalid/firmware.bin","retrieveDateTime":"%s"}' "$cp" "$retrieve") ;;
  trigger_meter_values)
    op=TriggerMessage
    body=$(printf '{"chargeBoxIdList":["%s"],"triggerMessage":"MeterValues","connectorId":%s}' "$cp" "$connector") ;;
  trigger_diagnostics_status)
    op=TriggerMessage
    body=$(printf '{"chargeBoxIdList":["%s"],"triggerMessage":"DiagnosticsStatusNotification"}' "$cp") ;;
  trigger_firmware_status)
    op=TriggerMessage
    body=$(printf '{"chargeBoxIdList":["%s"],"triggerMessage":"FirmwareStatusNotification"}' "$cp") ;;
  install_manufacturer_root)
    op=InstallCertificate
    body=$(install_root ManufacturerRootCertificate) ;;
  install_central_root)
    op=InstallCertificate
    body=$(install_root CentralSystemRootCertificate) ;;
  get_installed_certificates)
    op=GetInstalledCertificateIds
    body=$(printf '{"chargeBoxIdList":["%s"],"certificateType":"ManufacturerRootCertificate"}' "$cp") ;;
  delete_certificate)
    op=DeleteCertificate
    pk=$(installed_pk)
    body=$(printf '{"chargeBoxIdList":["%s"],"installedCertificateId":%s}' "$cp" "$pk") ;;
  get_security_log)
    op=GetLog
    body=$(printf '{"chargeBoxIdList":["%s"],"logType":"SecurityLog","location":"ftp://upload.example.invalid/logs"}' "$cp") ;;
  signed_update_firmware)
    op=SignedUpdateFirmware
    body=$(signed_update) ;;
  *)
    echo "steve.sh: unknown hook '$hook'" >&2
    exit 2 ;;
esac

out=$(mktemp)
trap 'rm -f "$out"' EXIT
exit_on_signals
code=$(curl -sS -m 20 -o "$out" -w '%{http_code}' -u "admin:$STEVE_PASSWORD" \
  -H 'Content-Type: application/json' -d "$body" "$base/api/v1/operations/$op") || {
  echo "steve.sh: $op: no answer from $base" >&2
  exit 1
}
if [ "$code" -lt 200 ] || [ "$code" -ge 300 ]; then
  echo "steve.sh: $op: HTTP $code: $(head -c 300 "$out")" >&2
  exit 1
fi
# A 200 can still carry "the station was not reachable" or "the station answered with an error".
python3 -I - "$out" "$op" <<'PY'
import json, sys

path, op = sys.argv[1:3]
reply = json.load(open(path))
problems = (reply.get("exceptions") or []) + (reply.get("errorResponses") or [])
if problems or not reply.get("successResponses"):
    print(f"steve.sh: {op}: {json.dumps(reply)[:300]}", file=sys.stderr)
    sys.exit(1)
PY
