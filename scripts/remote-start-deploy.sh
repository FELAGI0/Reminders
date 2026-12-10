#!/usr/bin/env bash
# Start the deploy in the background so a dropped ssh connection doesn't kill
# the build halfway through. The status lands in $STATUS when it is over.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/reminders}"
LOG="${LOG:-/tmp/reminders-deploy.log}"
STATUS="${STATUS:-/tmp/reminders-deploy.status}"

cd "$APP_DIR"
rm -f "$LOG" "$STATUS"

nohup bash -c "APP_DIR='$APP_DIR' bash '$APP_DIR/scripts/remote-deploy.sh' > '$LOG' 2>&1; code=\$?; if [ \$code -eq 0 ]; then echo ok > '$STATUS'; else echo failed > '$STATUS'; fi" >/dev/null 2>&1 &
echo started
