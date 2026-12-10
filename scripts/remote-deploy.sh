#!/usr/bin/env bash
# Runs on the server, inside the deployed directory.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/reminders}"
cd "$APP_DIR"

if [ ! -f .env ]; then
    echo "no .env in $APP_DIR, refusing to start" >&2
    exit 1
fi

docker compose build
docker compose up -d --remove-orphans
docker image prune -f >/dev/null 2>&1 || true

status="unknown"
for _ in $(seq 1 30); do
    status=$(docker inspect -f '{{.State.Health.Status}}' reminders-bot 2>/dev/null || echo missing)
    [ "$status" = "healthy" ] && break
    sleep 2
done

echo "health: $status"
docker compose ps
docker compose logs --tail 15

[ "$status" = "healthy" ] || exit 1
