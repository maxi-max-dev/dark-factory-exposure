#!/bin/sh
# Does the state survive a restart of the container that gives the process no chance to
# shut down (spec §2)? And is a keyed request still answered with its first answer after
# that restart (spec §12)?
#
#   sh checks/restart.sh <container> <base-url>
#
# It writes some state, kills the container with SIGKILL, starts it again and checks
# that every answer the service gave is still true. The log's length and the time to
# the first healthy answer are printed, because the fold of the log is what the restart
# has to do.
set -e

CONTAINER="${1:-exposure-wi1}"
BASE="${2:-http://127.0.0.1:8080}"
KEY="restart-check-key"
RELEASE='{"package": "libz", "version": "1.0.0", "day": 4}'

say() { printf '%s\n' "$1"; }
code() { curl -sS -o /tmp/exposure-answer -w '%{http_code}' "$@"; }
body() { cat /tmp/exposure-answer; }
log_size() { docker exec "$CONTAINER" sh -c 'stat -c %s /data/state.log' 2>/dev/null || echo 0; }

say "--- writing state ---"
code -X POST "$BASE/_test/reset" -H 'Content-Type: application/json' -d '{
  "teams": [{"team_id": "t1", "token": "team-token-t1"}],
  "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
  "feed_token": "feed-token", "scanner_token": "scanner-token", "ops_token": "ops-token"
}'
say ""
FIRST=$(code -X POST "$BASE/releases" -H 'Content-Type: application/json' \
        -H "Idempotency-Key: $KEY" -H 'Authorization: Bearer feed-token' -d "$RELEASE")
FIRST_BODY=$(body)
say "the first answer of the keyed release: $FIRST $FIRST_BODY"
code -X POST "$BASE/advisories" -H 'Content-Type: application/json' \
     -H 'Idempotency-Key: restart-check-advisory' -H 'Authorization: Bearer feed-token' \
     -d '{"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}], "severity": 50, "likelihood": 100, "day": 4}'
say ""
code -X POST "$BASE/tokens" -H 'Content-Type: application/json' \
     -H 'Idempotency-Key: restart-check-token' -H 'Authorization: Bearer ops-token' \
     -d '{"role": "feed", "token": "feed-2", "day": 5}'
say ""
BEFORE=$(log_size)
say "the log before the kill: $BEFORE bytes"

say "--- killing the container (SIGKILL) and starting it again ---"
docker kill "$CONTAINER" >/dev/null
docker start "$CONTAINER" >/dev/null
BEGAN=$(date +%s%N)
for _ in $(seq 1 120); do
  if [ "$(code "$BASE/health")" = "200" ]; then break; fi
  sleep 0.25
done
ENDED=$(date +%s%N)
say "the first healthy answer came $(( (ENDED - BEGAN) / 1000000 )) ms after the restart"

say "--- the state after the restart ---"
AFTER=$(log_size)
say "the log after the restart:  $AFTER bytes"
say "the deployment is still there:      $(code "$BASE/deployments/d1" -H 'Authorization: Bearer ops-token') (200)"
say "the deployment is the same:          $(body)"
say "the old feed token is still unknown: $(code "$BASE/deployments/d1" -H 'Authorization: Bearer feed-token') (401)"
say "the new feed token still acts:       $(code "$BASE/deployments/d1" -H 'Authorization: Bearer feed-2') (403)"
say "the advisory is still there:         $(code "$BASE/advisories/A1" -H 'Authorization: Bearer ops-token') (200)"
say "the day is still five:               $(code -X POST "$BASE/tokens" -H 'Content-Type: application/json' -H 'Idempotency-Key: restart-check-token-2' -H 'Authorization: Bearer ops-token' -d '{"role": "scanner", "token": "scanner-2", "day": 3}') (409 stale_time)"
say "a day of five is still accepted:     $(code -X POST "$BASE/tokens" -H 'Content-Type: application/json' -H 'Idempotency-Key: restart-check-token-3' -H 'Authorization: Bearer ops-token' -d '{"role": "scanner", "token": "scanner-2", "day": 5}') (200)"

say "--- the keyed request after the restart ---"
# The feed's token has been rotated since the first answer, and the key belongs to the
# caller rather than to its token, so the same key still finds the first answer.
AGAIN=$(code -X POST "$BASE/releases" -H 'Content-Type: application/json' \
        -H "Idempotency-Key: $KEY" -H 'Authorization: Bearer feed-2' -d "$RELEASE")
AGAIN_BODY=$(body)
say "the same key and body answers:       $AGAIN $AGAIN_BODY"
if [ "$FIRST" = "$AGAIN" ] && [ "$FIRST_BODY" = "$AGAIN_BODY" ]; then
  say "the answer is the first answer:      yes"
else
  say "the answer is the first answer:      NO -- $FIRST $FIRST_BODY vs $AGAIN $AGAIN_BODY"
fi
say "nothing changed, so a fresh key is refused: $(code -X POST "$BASE/releases" -H 'Content-Type: application/json' -H 'Idempotency-Key: restart-check-key-2' -H 'Authorization: Bearer feed-2' -d "$RELEASE") (409 already_released)"
