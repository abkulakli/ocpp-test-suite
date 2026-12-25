#!/bin/sh
# Add the identifier tokens of the profiles to a running CitrineOS database. CitrineOS has no REST
# call for authorizations (its operator UI uses a GraphQL layer that this rig leaves out), so the
# rows go in with SQL. Charge points need no seeding: the OCPP port accepts unknown stations and
# creates them on first connect.
#
#   nightly/citrineos/seed.sh [valid token]
#
# It adds:
#   the valid token (default A1B2C3D4), Accepted, in the group
#   A1B2C3D5 (sibling) and A1B2C3D6 (master), Accepted, in the same group
#   DEADBEE1 (expired), answered as Expired
#   B10CBEEF (blocked), answered as Blocked
#   C0DE0001, the group id token that CitrineOS returns for the three group members
#
# CitrineOS checks the format of an ISO14443 token: 8 or 14 hexadecimal characters.
# Safe to run twice; a second run also restores the status and the group of each row.
set -eu
token=${1:-A1B2C3D4}
case "$token" in
  *[!0-9A-Fa-f]*) echo "seed.sh: the token must be hexadecimal" >&2; exit 1 ;;
esac
# CitrineOS compares tokens without case, so the valid token must differ from the fixed ones.
case "$(printf %s "$token" | tr a-f A-F)" in
  A1B2C3D5) role=sibling ;;
  A1B2C3D6) role=master ;;
  DEADBEE1) role=expired ;;
  B10CBEEF) role=blocked ;;
  *) role= ;;
esac
if [ -n "$role" ]; then
  echo "seed.sh: $token is already the $role token; choose another valid token" >&2
  exit 1
fi
cd "$(dirname "$0")"
docker compose -f docker-compose.yml exec -T ocpp-db psql -U citrine -d citrine -v ON_ERROR_STOP=1 <<SQL
INSERT INTO "Authorizations" ("idToken", "idTokenType", status, "tenantId", "createdAt", "updatedAt")
VALUES ('C0DE0001', 'Central', 'Accepted', 1, now(), now())
ON CONFLICT ("tenantId", "idToken", "idTokenType") DO NOTHING;

INSERT INTO "Authorizations"
  ("idToken", "idTokenType", status, "groupAuthorizationId", "tenantId", "createdAt", "updatedAt")
SELECT t.token, 'ISO14443', t.status,
       CASE WHEN t.grouped THEN g.id END, 1, now(), now()
FROM (VALUES ('$token', 'Accepted', true),
             ('A1B2C3D5', 'Accepted', true),
             ('A1B2C3D6', 'Accepted', true),
             ('DEADBEE1', 'Expired', false),
             ('B10CBEEF', 'Blocked', false)) AS t(token, status, grouped)
CROSS JOIN (SELECT id FROM "Authorizations"
            WHERE "tenantId" = 1 AND "idToken" = 'C0DE0001' AND "idTokenType" = 'Central') AS g
ON CONFLICT ("tenantId", "idToken", "idTokenType") DO UPDATE
SET status = EXCLUDED.status,
    "groupAuthorizationId" = EXCLUDED."groupAuthorizationId",
    "updatedAt" = now();
SQL
