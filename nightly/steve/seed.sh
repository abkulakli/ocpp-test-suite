#!/bin/sh
# Register the test charge point, the identifier tokens and the charging profiles in a running SteVe.
# SteVe refuses a charge point it does not know, and it has no REST call to add one, so the
# charge point goes in through the admin page's own form (sign in, read the form's CSRF token,
# post it). The tokens go in through the REST API: the valid one, OTS-EXPIRED-01 (its expiry
# date passes a few seconds after it is added) and OTS-BLOCKED-01 (allowed no transaction).
# The valid token and OTS-SIBLING-01 get the parent OTS-PARENT-01, for the group reservation.
# The two charging profiles the hooks send (SteVe has no REST call for them either) go in
# through the admin page's form.
#
#   STEVE_PASSWORD=... nightly/steve/seed.sh [charge point id] [valid token]
#
# Defaults: charge point OTSTEVE01, token OTS-VALID-01. Safe to run twice: an existing
# charge point, token or profile is left alone. The one exception: when the valid token or the
# sibling does not have the parent OTS-PARENT-01, its whole record is replaced with that parent,
# maxActiveTransactionCount 100, this script's note and no expiry date.
# STEVE_URL defaults to http://127.0.0.1:18180/steve.
set -eu
cp=${1:-OTSTEVE01}
token=${2:-OTS-VALID-01}
base=${STEVE_URL:-http://127.0.0.1:18180/steve}
: "${STEVE_PASSWORD:?export STEVE_PASSWORD (the password the SteVe stack was started with)}"

dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
jar="$dir/jar"

# The CSRF token of the form with the given id, or the first token on the page when the id is
# empty.
csrf() { # file form-id
  python3 -I - "$1" "$2" <<'PY'
import re, sys

html = open(sys.argv[1], encoding="utf-8").read()
start = html.index(f'id="{sys.argv[2]}"') if sys.argv[2] else 0
print(re.search(r'name="_csrf" value="([^"]*)"', html[start:]).group(1))
PY
}

curl -sS -m 15 -c "$jar" -b "$jar" -o "$dir/signin.html" "$base/manager/signin"
# A good sign-in redirects to the start page; a bad one redirects back to the sign-in page.
where=$(curl -sS -m 15 -c "$jar" -b "$jar" -o /dev/null -w '%{redirect_url}' \
  --data-urlencode "username=admin" --data-urlencode "password=$STEVE_PASSWORD" \
  --data-urlencode "_csrf=$(csrf "$dir/signin.html" '')" "$base/manager/signin")
case "$where" in
  */manager/signin*|"") echo "seed.sh: sign-in was refused (wrong STEVE_PASSWORD?)" >&2; exit 1 ;;
esac

curl -sS -m 15 -c "$jar" -b "$jar" -o "$dir/add.html" "$base/manager/chargepoints/add"
# 302 = added. 200 = the form came back with an error (for example "already exists").
code=$(curl -sS -m 15 -c "$jar" -b "$jar" -o "$dir/add-result.html" -w '%{http_code} %{redirect_url}' \
  --data-urlencode "chargeBoxId=$cp" --data-urlencode "registrationStatus=ACCEPTED" \
  --data-urlencode "securityProfile=Profile_0" \
  --data-urlencode "insertConnectorStatusAfterTransactionMsg=true" \
  --data-urlencode "address.city=" --data-urlencode "add=Add" \
  --data-urlencode "_csrf=$(csrf "$dir/add.html" chargePointForm)" \
  "$base/manager/chargepoints/add/single")
case "$code" in
  "302 "*/manager/chargepoints) echo "charge point $cp added" ;;
  "200 "*) echo "charge point $cp not added (it may exist already)" ;;
  *) echo "seed.sh: adding the charge point answered: $code" >&2; exit 1 ;;
esac

# A refused add is harmless only when the token is already there, which SteVe's token list
# tells. Anything else stops the script with the answer SteVe gave.
add_tag() { # token json-fields
  code=$(curl -sS -m 15 -o "$dir/tag.json" -w '%{http_code}' -u "admin:$STEVE_PASSWORD" \
    -H 'Content-Type: application/json' \
    -d "{\"idTag\":\"$1\",$2,\"note\":\"ocpp-test-suite end-to-end run\"}" \
    "$base/api/v1/ocppTags")
  case "$code" in
    201) echo "token $1 added"; return ;;
    4??)
      if curl -sS -f -m 15 -u "admin:$STEVE_PASSWORD" "$base/api/v1/ocppTags?idTag=$1" |
        grep -Eq "\"idTag\"[[:space:]]*:[[:space:]]*\"$1\""; then
        echo "token $1 exists already"
        return
      fi ;;
  esac
  echo "seed.sh: adding the token $1 answered $code:" >&2
  cat "$dir/tag.json" >&2
  echo >&2
  exit 1
}

# The primary key and the parent of a token, as "<key> <parent>".
tag_record() { # token
  curl -sS -f -m 15 -u "admin:$STEVE_PASSWORD" "$base/api/v1/ocppTags?idTag=$1" |
    python3 -I -c 'import json, sys
for tag in json.load(sys.stdin):
    if tag["idTag"] == sys.argv[1]:
        print(tag["ocppTagPk"], tag.get("parentIdTag") or "")' "$1"
}

set_parent() { # token parent
  record=$(tag_record "$1")
  pk=${record%% *}
  if [ "${record#* }" = "$2" ]; then
    echo "token $1 has the parent $2 already"
    return
  fi
  code=$(curl -sS -m 15 -o "$dir/tag.json" -w '%{http_code}' -u "admin:$STEVE_PASSWORD" -X PUT \
    -H 'Content-Type: application/json' \
    -d "{\"idTag\":\"$1\",\"parentIdTag\":\"$2\",\"maxActiveTransactionCount\":100,\"note\":\"ocpp-test-suite end-to-end run\"}" \
    "$base/api/v1/ocppTags/$pk")
  if [ "$code" != 200 ]; then
    echo "seed.sh: giving the token $1 a parent answered $code:" >&2
    cat "$dir/tag.json" >&2
    echo >&2
    exit 1
  fi
  echo "token $1 given the parent $2"
}

# maxActiveTransactionCount is raised so a transaction left open by a failed run does not
# make SteVe refuse the token in the next one.
add_tag "$token" '"maxActiveTransactionCount":100'
# A date that is still ahead when the tag is added and past when the scenarios run.
expiry=$(python3 -I -c 'from datetime import datetime, timedelta, timezone
print((datetime.now(timezone.utc) + timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%S"))')
add_tag OTS-EXPIRED-01 "\"maxActiveTransactionCount\":100,\"expiryDate\":\"$expiry\""
add_tag OTS-BLOCKED-01 '"maxActiveTransactionCount":0'
add_tag OTS-PARENT-01 '"maxActiveTransactionCount":100'
add_tag OTS-SIBLING-01 '"maxActiveTransactionCount":100'
set_parent "$token" OTS-PARENT-01
set_parent OTS-SIBLING-01 OTS-PARENT-01

# A profile is found again by its description, which steve.sh looks up too.
add_profile() { # description purpose
  curl -sS -f -m 15 -c "$jar" -b "$jar" -o "$dir/profiles.html" \
    "$base/manager/chargingProfiles/query?description=$1"
  if grep -q 'chargingProfiles/details/' "$dir/profiles.html"; then
    echo "charging profile $1 exists already"
    return
  fi
  curl -sS -f -m 15 -c "$jar" -b "$jar" -o "$dir/profile.html" "$base/manager/chargingProfiles/add"
  code=$(curl -sS -m 15 -c "$jar" -b "$jar" -o "$dir/profile-result.html" -w '%{http_code}' \
    --data-urlencode "description=$1" --data-urlencode "stackLevel=0" \
    --data-urlencode "chargingProfilePurpose=$2" --data-urlencode "chargingProfileKind=RELATIVE" \
    --data-urlencode "chargingRateUnit=A" \
    --data-urlencode "schedulePeriods[0].startPeriodInSeconds=0" \
    --data-urlencode "schedulePeriods[0].powerLimit=16" \
    --data-urlencode "add=Add" \
    --data-urlencode "_csrf=$(csrf "$dir/profile.html" '')" "$base/manager/chargingProfiles/add")
  if [ "$code" != 302 ]; then
    echo "seed.sh: adding the charging profile $1 answered $code" >&2
    exit 1
  fi
  echo "charging profile $1 added"
}

add_profile ots-default-profile TX_DEFAULT_PROFILE
add_profile ots-transaction-profile TX_PROFILE
# Wait until the expiry date above has passed, so the run can start right away.
sleep 6
