#!/bin/sh
# Add the identifier tokens of the profiles to a running CitrineOS database. CitrineOS has no REST
# call for authorizations (its operator UI uses a GraphQL layer that this rig leaves out), so the
# rows go in with SQL. Charge points need no seeding: the OCPP port accepts unknown stations and
# creates them on first connect.
#
#   nightly/citrineos/seed.sh [valid token]
#
# It adds records for EVSE 1 and 2, without which CitrineOS stores no reservation for an EVSE, and:
#   the valid token (default A1B2C3D4) and A1B2C3D5 (sibling), Accepted, in the group C0DE0001
#   A1B2C3D6 (master), Accepted, in a group of its own, C0DE0002: a token of the master pass group
#   may not start a transaction, so the valid token cannot be in it
#   DEADBEE1 (expired), answered as Expired
#   B10CBEEF (blocked), answered as Blocked
#   C0DE0001 and C0DE0002, the group id tokens that CitrineOS returns for the group members
#   C0DE000F (no_credit, OCPP 2.1), a prepaid account with a balance of 0, answered as NoCredit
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
  C0DE000F) role=no_credit ;;
  *) role= ;;
esac
if [ -n "$role" ]; then
  echo "seed.sh: $token is already the $role token; choose another valid token" >&2
  exit 1
fi
cd "$(dirname "$0")"
docker compose -f docker-compose.yml exec -T ocpp-db psql -U citrine -d citrine -v ON_ERROR_STOP=1 <<SQL
INSERT INTO "Authorizations" ("idToken", "idTokenType", status, "tenantId", "createdAt", "updatedAt")
VALUES ('C0DE0001', 'Central', 'Accepted', 1, now(), now()),
       ('C0DE0002', 'Central', 'Accepted', 1, now(), now())
ON CONFLICT ("tenantId", "idToken", "idTokenType") DO NOTHING;

INSERT INTO "Authorizations"
  ("idToken", "idTokenType", status, "groupAuthorizationId", "tenantId", "createdAt", "updatedAt")
SELECT t.token, 'ISO14443', t.status, g.id, 1, now(), now()
FROM (VALUES ('$token', 'Accepted', 'C0DE0001'),
             ('A1B2C3D5', 'Accepted', 'C0DE0001'),
             ('A1B2C3D6', 'Accepted', 'C0DE0002'),
             ('DEADBEE1', 'Expired', NULL),
             ('B10CBEEF', 'Blocked', NULL)) AS t(token, status, group_token)
LEFT JOIN "Authorizations" AS g
  ON g."tenantId" = 1 AND g."idTokenType" = 'Central' AND g."idToken" = t.group_token
ON CONFLICT ("tenantId", "idToken", "idTokenType") DO UPDATE
SET status = EXCLUDED.status,
    "groupAuthorizationId" = EXCLUDED."groupAuthorizationId",
    "updatedAt" = now();

INSERT INTO "Authorizations"
  ("idToken", "idTokenType", status, "tenantId", "isPrepaid", "prepaidBalance", "createdAt", "updatedAt")
VALUES ('C0DE000F', 'ISO14443', 'Accepted', 1, true, 0, now(), now())
ON CONFLICT ("tenantId", "idToken", "idTokenType") DO UPDATE
SET status = EXCLUDED.status,
    "isPrepaid" = EXCLUDED."isPrepaid",
    "prepaidBalance" = EXCLUDED."prepaidBalance",
    "updatedAt" = now();

-- A reservation for an EVSE is stored only when CitrineOS has a record of that EVSE.
INSERT INTO "EvseTypes" (id, "tenantId", "createdAt", "updatedAt")
SELECT e.id, 1, now(), now()
FROM (VALUES (1), (2)) AS e(id)
WHERE NOT EXISTS (
  SELECT 1 FROM "EvseTypes" x
  WHERE x."tenantId" = 1 AND x.id = e.id AND x."connectorId" IS NULL
);
SQL
