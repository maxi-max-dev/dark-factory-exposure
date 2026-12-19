#!/bin/sh
# Does the state survive a restart of the container that gives the process no chance to
# shut down (spec §2)?
#
#   sh checks/restart.sh <container> <base-url>
#
# It writes some state, kills the container with SIGKILL, starts it again and checks
# that every answer the service gave is still true.
set -e

CONTAINER="${1:-exposure-wi1}"
BASE="${2:-http://127.0.0.1:8080}"

say() { printf '%s\n' "$1"; }
code() { curl -sS -o /tmp/exposure-answer -w '%{http_code}' "$@"; }

say "--- writing state ---"
code -X POST "$BASE/_test/reset" -H 'Content-Type: application/json' -d '{
  "teams": [{"team_id": "t1", "token": "team-token-t1"}],
  "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
  "feed_token": "feed-token", "scanner_token": "scanner-token", "ops_token": "ops-token"
}'
say ""
code -X POST "$BASE/tokens" -H 'Content-Type: application/json' \
     -H 'Authorization: Bearer ops-token' -d '{"role": "feed", "token": "feed-2", "day": 5}'
say ""

say "--- killing the container (SIGKILL) and starting it again ---"
docker kill "$CONTAINER" >/dev/null
docker start "$CONTAINER" >/dev/null
for _ in $(seq 1 60); do
  if [ "$(code "$BASE/health")" = "200" ]; then break; fi
  sleep 0.5
done

say "--- the state after the restart ---"
say "the deployment is still there:      $(code "$BASE/deployments/d1" -H 'Authorization: Bearer ops-token') (200)"
say "the old feed token is still unknown: $(code "$BASE/deployments/d1" -H 'Authorization: Bearer feed-token') (401)"
say "the new feed token still acts:       $(code "$BASE/deployments/d1" -H 'Authorization: Bearer feed-2') (403)"
say "the day is still five:               $(code -X POST "$BASE/tokens" -H 'Content-Type: application/json' -H 'Authorization: Bearer ops-token' -d '{"role": "scanner", "token": "scanner-2", "day": 3}') (409 stale_time)"
say "a day of five is still accepted:     $(code -X POST "$BASE/tokens" -H 'Content-Type: application/json' -H 'Authorization: Bearer ops-token' -d '{"role": "scanner", "token": "scanner-2", "day": 5}') (200)"
