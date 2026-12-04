#!/usr/bin/env bash
# family-budget — VPS-side deploy, run ON the VPS by the deploy workflow
# (.github/workflows/deploy.yml, runs-on: slate-vps). Mirrors DataWatch's
# deploy-remote.sh: every step fails loudly; a failure aborts the run.
#
# Usage: deploy-remote.sh <expected-sha>
#   0. Preflight: docker + compose, /srv/family-budget writable, RAM gate
#      (>= 512 MB free), host port 127.0.0.1:5006 free of foreign listeners.
#   1. Ensure FAMILY_BUDGET_SECRET in /srv/family-budget/.env.
#   2. docker compose build && up -d.
#   3. Poll /healthz on 127.0.0.1:5006 up to 5 minutes.
#   4. Smoke: deploy/smoke-test.py (demo login, key pages 200).
#   5. Disk guard: refuse to finish if / drops below 5 GB free.
# The Caddy route (family-budget.40.160.149.104.nip.io) is a one-time
# manual append — see deploy/caddy-snippet.

set -euo pipefail

APP_DIR="/srv/family-budget"
REPO_DIR="$APP_DIR/repo"
COMPOSE_FILE="$APP_DIR/docker-compose.yml"
ENV_FILE="$APP_DIR/.env"
EXPECTED_SHA="${1:-}"
PORT=5006

log() { echo "[family-budget-deploy $(date -u +%FT%TZ)] $*"; }

[ -n "$EXPECTED_SHA" ] || { log "ERROR: expected SHA not given"; exit 1; }
command -v docker >/dev/null || { log "ERROR: docker missing"; exit 1; }
docker compose version >/dev/null || { log "ERROR: compose missing"; exit 1; }
[ -w "$APP_DIR" ] || { log "ERROR: $APP_DIR not writable"; exit 1; }

FREE_MB=$(free -m | awk '/^Mem:/ {print $7}')
log "RAM gate: ${FREE_MB} MB available"
[ "$FREE_MB" -ge 512 ] || { log "ERROR: under 512 MB free — aborting"; exit 1; }

if ss -ltn "sport = :$PORT" | grep -q LISTEN; then
  if ! docker ps --format '{{.Names}} {{.Ports}}' | grep -q "family-budget-web.*:$PORT"; then
    log "ERROR: port $PORT held by a foreign listener"; exit 1
  fi
fi

ACTUAL_SHA=$(git -C "$REPO_DIR" rev-parse HEAD)
[ "$ACTUAL_SHA" = "$EXPECTED_SHA" ] || { log "ERROR: checkout $ACTUAL_SHA != $EXPECTED_SHA"; exit 1; }

if [ ! -f "$ENV_FILE" ] || ! grep -q '^FAMILY_BUDGET_SECRET=' "$ENV_FILE"; then
  SECRET=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
  printf 'FAMILY_BUDGET_SECRET=%s\n' "$SECRET" > "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  log "generated FAMILY_BUDGET_SECRET into .env (value not printed)"
fi

cd "$APP_DIR"
docker compose -f "$COMPOSE_FILE" build
docker compose -f "$COMPOSE_FILE" up -d

log "polling /healthz on 127.0.0.1:$PORT"
for i in $(seq 1 60); do
  if curl -fs "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then
    log "healthz ok after ${i} tries"
    break
  fi
  [ "$i" = 60 ] && { log "ERROR: healthz never came up"; docker compose -f "$COMPOSE_FILE" logs --tail 50; exit 1; }
  sleep 5
done

python3 "$REPO_DIR/deploy/smoke-test.py" "http://127.0.0.1:$PORT"

FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
log "disk guard: ${FREE_GB} GB free on /"
[ "$FREE_GB" -ge 5 ] || { log "ERROR: under 5 GB free on /"; exit 1; }

log "deploy complete at $EXPECTED_SHA"
