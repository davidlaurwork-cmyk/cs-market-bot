#!/usr/bin/env bash
# Auto-updater: run every 2 minutes by the cs-market-bot-update systemd timer.
# Pulls new code from GitHub, rebuilds, checks the dashboard answers, and rolls
# back to the last working version if it doesn't. Never touches data/ or config.yaml.
set -uo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DIR"
STATE="$DIR/deploy/.state"; mkdir -p "$STATE"
LOG="$STATE/update.log"
BRANCH="${BRANCH:-main}"
exec 9>"$STATE/lock"; flock -n 9 || exit 0          # one run at a time

log() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; tail -n 400 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"; }

healthy() {
  for _ in $(seq 1 40); do
    curl -fs --max-time 5 http://127.0.0.1:8080/api/status >/dev/null 2>&1 && return 0
    sleep 3
  done
  return 1
}

if ! git fetch -q origin "$BRANCH" 2>>"$LOG"; then
  log "fetch failed (no internet or token expired?)"
  python3 deploy/report.py "fetch_failed" || true
  exit 0
fi
LOCAL=$(git rev-parse HEAD)
REMOTE=$(git rev-parse "origin/$BRANCH")
BAD=$(cat "$STATE/bad_commit" 2>/dev/null || true)

if [ "$LOCAL" != "$REMOTE" ] && [ "$REMOTE" != "$BAD" ]; then
  log "update $LOCAL -> $REMOTE"
  git reset -q --hard "$REMOTE"
  if docker compose up -d --build >>"$LOG" 2>&1 && healthy; then
    echo "$REMOTE" > "$STATE/good_commit"
    log "updated OK to $(git log -1 --format='%h %s')"
    python3 deploy/report.py "updated" || true
  else
    log "new version failed its health check – rolling back to $LOCAL"
    docker compose logs --tail 120 >"$STATE/failed_version.log" 2>&1 || true
    echo "$REMOTE" > "$STATE/bad_commit"
    git reset -q --hard "$LOCAL"
    docker compose up -d --build >>"$LOG" 2>&1
    if healthy; then log "rollback OK"; else log "rollback also unhealthy!"; fi
    python3 deploy/report.py "rolled_back" || true
  fi
  exit 0
fi

# keep the bot running even without updates (e.g. after a reboot or crash)
if ! healthy; then
  log "bot not answering – restarting"
  docker compose up -d >>"$LOG" 2>&1
  healthy && log "restart OK" || log "restart failed"
  python3 deploy/report.py "restarted" || true
  exit 0
fi

# routine health report every 15 minutes
LAST=$(cat "$STATE/last_report" 2>/dev/null || echo 0)
if [ $(( $(date +%s) - LAST )) -ge 900 ]; then
  python3 deploy/report.py "ok" || true
fi
