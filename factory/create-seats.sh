#!/bin/sh
# Creates the factory's three Band Desktop seats. Usage: create-seats.sh [--dry-run]
# Every seat: Claude Code harness via seat-claude.sh (project/local settings only),
# dontAsk permissions from <workspace>/.claude/settings.json, no web tools.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
WORKSPACE=${WORKSPACE:-$HOME/code/band-work}
MODEL=${SEAT_MODEL:-MiniMax-M3}
DRY=${1:-}
for seat in ${SEATS:-lead builder reviewer}; do
  name=$(printf '%s' "$seat" | awk '{print toupper(substr($0,1,1)) substr($0,2)}')
  set -- --name "$name" --handle "$seat" --cwd "$WORKSPACE" \
    --transport claude-code-cli --runtime-auth inherit --runtime-model "$MODEL" \
    --runtime-effort high --spawn-command "$HERE/seat-claude.sh" \
    --claude-context-mode local_config --claude-permission-mode dontAsk \
    --claude-strict-mcp-config --claude-disallowed-tool WebFetch \
    --claude-disallowed-tool WebSearch --no-spawn-sandbox \
    --git-author-name "$name (factory seat)" --git-author-email "$seat@factory.invalid" \
    --tag dark-factory
  if [ "$DRY" = "--dry-run" ]; then
    band --session "seat-$seat" agent create --dry-run --json "$@"
  else
    band --session "seat-$seat" agent create --json "$@" --instructions-file "$HERE/mandates/$seat.md"
  fi
done
