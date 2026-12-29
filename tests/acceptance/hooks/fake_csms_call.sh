#!/bin/sh
# Trigger hook used with the fake adapter. It asks the fake CSMS side to send one call to
# the station, by appending a JSON line to a file queue. It is not an OCPP connection.
#
# usage: fake_csms_call.sh <Action> [param]
# env:   FAKE_CSMS_QUEUE (directory of the queue), OCPP_CP_ID and the other OCPP_* values
#        the suite passes to every hook.
set -eu
: "${FAKE_CSMS_QUEUE:?FAKE_CSMS_QUEUE is not set}"
: "${OCPP_CP_ID:?OCPP_CP_ID is not set}"
printf '{"action":"%s","param":"%s","id_token":"%s","connector_id":"%s","evse_id":"%s","transaction_id":"%s","reservation_id":"%s","charging_profile_id":"%s","monitor_id":"%s","display_message_id":"%s","tariff_id":"%s"}\n' \
  "$1" "${2:-}" "${OCPP_ID_TOKEN:-}" "${OCPP_CONNECTOR_ID:-}" "${OCPP_EVSE_ID:-}" "${OCPP_TRANSACTION_ID:-}" \
  "${OCPP_RESERVATION_ID:-}" "${OCPP_CHARGING_PROFILE_ID:-}" \
  "${OCPP_MONITOR_ID:-}" "${OCPP_DISPLAY_MESSAGE_ID:-}" "${OCPP_TARIFF_ID:-}" \
  >> "$FAKE_CSMS_QUEUE/$OCPP_CP_ID.jsonl"
