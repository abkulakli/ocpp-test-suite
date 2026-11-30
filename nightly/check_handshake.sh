#!/bin/sh
# Check that a WebSocket endpoint completes the OCPP handshake (HTTP status 101 and the
# subprotocol echoed back). It opens no OCPP session: it sends the Upgrade request and reads
# the answer headers, nothing more.
#
#   nightly/check_handshake.sh <ws-url-with-charge-point-id> <subprotocol>
#   nightly/check_handshake.sh ws://127.0.0.1:18180/steve/websocket/CentralSystemService/OTSTEVE01 ocpp1.6
#
# Exit 0 when the endpoint answers 101 with the requested subprotocol, 1 otherwise.
set -u
url=${1:?usage: check_handshake.sh <ws-url-with-charge-point-id> <subprotocol>}
proto=${2:?usage: check_handshake.sh <ws-url-with-charge-point-id> <subprotocol>}
http_url=$(printf '%s' "$url" | sed -e 's|^wss://|https://|' -e 's|^ws://|http://|')

# The server keeps the socket open after the 101, so curl is stopped by its own timeout.
answer=$(curl -s -i -m 4 --http1.1 \
  -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
  -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' \
  -H "Sec-WebSocket-Protocol: $proto" "$http_url" 2>/dev/null | tr -d '\r')

status=$(printf '%s\n' "$answer" | sed -n '1s/^HTTP\/[0-9.]* \([0-9]*\).*/\1/p')
echoed=$(printf '%s\n' "$answer" | sed -n 's/^[Ss]ec-[Ww]eb[Ss]ocket-[Pp]rotocol: *//p' | head -n 1)
echo "status=${status:-none} subprotocol=${echoed:-none}"
[ "$status" = 101 ] && [ "$echoed" = "$proto" ]
