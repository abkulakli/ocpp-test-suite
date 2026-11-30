#!/bin/sh
# Count the OCPP frames CitrineOS stored for a charge point id, in both directions, or for all
# ids that start with a prefix. Use it after a run as a second count next to the simulator
# account's own counter.
#
#   nightly/citrineos/count_messages.sh <charge point id or prefix>
#
# One row per frame: a call, its reply, or an error. A run opens one station per scenario, all
# under the same charge point id, so the total is the whole run. Start from a clean database
# (down -v, up) so no earlier run is mixed in.
set -eu
id=${1:?usage: count_messages.sh <charge point id or prefix>}
case "$id" in
  *[!A-Za-z0-9._-]*) echo "count_messages.sh: use letters, digits, dot, dash and underscore only" >&2; exit 1 ;;
esac
cd "$(dirname "$0")"
docker compose -f docker-compose.yml exec -T ocpp-db psql -U citrine -d citrine -At -c \
  "SELECT m.origin || ' ' || CASE m.type WHEN 2 THEN 'call' WHEN 3 THEN 'result' ELSE 'error' END,
          count(*)
     FROM \"OCPPMessages\" m
     JOIN \"ChargingStations\" cs ON cs.id = m.\"stationId\"
    WHERE cs.\"ocppConnectionName\" LIKE '$id%'
    GROUP BY 1 ORDER BY 1;" \
  -c "SELECT 'total', count(*)
        FROM \"OCPPMessages\" m
        JOIN \"ChargingStations\" cs ON cs.id = m.\"stationId\"
       WHERE cs.\"ocppConnectionName\" LIKE '$id%';"
