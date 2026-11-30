#!/bin/sh
# Add the valid identifier token to a running CitrineOS database. CitrineOS has no REST call for
# authorizations (its operator UI uses a GraphQL layer that this rig leaves out), so the row goes
# in with SQL. Charge points need no seeding: the OCPP port accepts unknown stations and creates
# them on first connect.
#
#   nightly/citrineos/seed.sh [valid token]
#
# CitrineOS checks the format of an ISO14443 token: 8 or 14 hexadecimal characters. The default
# A1B2C3D4 is one. Safe to run twice.
set -eu
token=${1:-A1B2C3D4}
case "$token" in
  *[!0-9A-Fa-f]*) echo "seed.sh: the token must be hexadecimal" >&2; exit 1 ;;
esac
cd "$(dirname "$0")"
docker compose -f docker-compose.yml exec -T ocpp-db psql -U citrine -d citrine -v ON_ERROR_STOP=1 -c \
  "INSERT INTO \"Authorizations\" (\"idToken\", \"idTokenType\", status, \"tenantId\", \"createdAt\", \"updatedAt\")
   VALUES ('$token', 'ISO14443', 'Accepted', 1, now(), now())
   ON CONFLICT DO NOTHING;"
