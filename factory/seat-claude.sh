#!/bin/sh
# Launches a factory seat's Claude Code runtime.
# - Loads only project/local settings: no user-level CLAUDE.md, hooks, plugins or memory.
# - SEAT_PROVIDER_ENV names a file (outside the workspace) holding an Anthropic-compatible
#   endpoint, model and token for the seat's model provider.
# - Refuses to start without a token, so a seat never falls back to another login.
set -eu
SEAT_PROVIDER_ENV="${SEAT_PROVIDER_ENV:-$HOME/.config/df-seat/minimax.env}"
[ -r "$SEAT_PROVIDER_ENV" ] || { echo "seat-claude: $SEAT_PROVIDER_ENV not readable" >&2; exit 78; }
set -a; . "$SEAT_PROVIDER_ENV"; set +a
[ -n "${ANTHROPIC_AUTH_TOKEN:-}" ] || { echo "seat-claude: no ANTHROPIC_AUTH_TOKEN in $SEAT_PROVIDER_ENV" >&2; exit 78; }
unset CLAUDE_CODE_OAUTH_TOKEN
# Route the seat through the local wait-proxy, which holds requests while the provider
# answers 429 (quota exhausted) and retries until it recovers, so turns never end early.
HERE=$(cd "$(dirname "$0")" && pwd)
PROXY_PORT="${SEAT_PROXY_PORT:-18080}"
if ! curl -sf -m 3 "http://127.0.0.1:$PROXY_PORT/_proxy/health" >/dev/null 2>&1; then
  mkdir -p "${SEAT_LOG_DIR:-/Volumes/Work/dark-factory/logs}"
  nohup /opt/homebrew/bin/python3 -u "$HERE/wait-proxy.py" --port "$PROXY_PORT" --upstream "$ANTHROPIC_BASE_URL" \
    >> "${SEAT_LOG_DIR:-/Volumes/Work/dark-factory/logs}/wait-proxy.log" 2>&1 &
  sleep 1
fi
export ANTHROPIC_BASE_URL="http://127.0.0.1:$PROXY_PORT"
export API_TIMEOUT_MS="${SEAT_API_TIMEOUT_MS:-43200000}"
# The proxy may hold a request for hours; keep the stream idle timeout at least as long.
export CLAUDE_STREAM_IDLE_TIMEOUT_MS="${SEAT_STREAM_IDLE_TIMEOUT_MS:-43200000}"
export API_FORCE_IDLE_TIMEOUT=0
export CLAUDE_STREAM_FIRST_BYTE_TIMEOUT_MS="${SEAT_STREAM_IDLE_TIMEOUT_MS:-43200000}"
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-/Volumes/Work/dark-factory/ms-playwright}"
export ANTHROPIC_API_KEY="$ANTHROPIC_AUTH_TOKEN"
# Ride out provider rate limits (429) with backoff instead of ending the turn.
export CLAUDE_CODE_MAX_RETRIES="${CLAUDE_CODE_MAX_RETRIES:-1000}"
exec "${SEAT_CLAUDE_BIN:-$HOME/.local/bin/claude}" --setting-sources project,local "$@"
