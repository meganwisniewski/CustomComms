#!/usr/bin/env bash
# Back up the hub's SQLite DB (queue + people/contacts source-of-truth) out of the
# Docker volume to ~/customcomms-backups, keeping the 30 most recent. Uses SQLite's
# online backup API so the copy is consistent even while the hub is writing.
#
# One-time install on the Pi (daily at 3am):
#   crontab -e      # add:
#   0 3 * * * mkdir -p ~/customcomms-backups && flock -n /tmp/customcomms-backup.lock /home/ubuntu/customcomms/scripts/backup.sh >> ~/customcomms-backups/backup.log 2>&1
set -euo pipefail
export PATH="/usr/local/bin:/usr/bin:/bin"
cd "$(cd "$(dirname "$0")/.." && pwd)"   # repo root (has docker-compose.yml)

DEST="$HOME/customcomms-backups"         # outside the repo, so auto-deploy never touches it
mkdir -p "$DEST"
STAMP="$(date +%Y%m%d-%H%M%S)"

# Consistent snapshot via sqlite3's backup API inside the container, then copy out.
docker compose exec -T hub python -c "import sqlite3; s=sqlite3.connect('/data/hub.db'); d=sqlite3.connect('/tmp/hubbak.db'); s.backup(d); d.close(); s.close()"
docker compose cp hub:/tmp/hubbak.db "$DEST/hub-$STAMP.db"
docker compose exec -T hub rm -f /tmp/hubbak.db || true

# Retain the 30 most recent backups.
ls -1t "$DEST"/hub-*.db 2>/dev/null | tail -n +31 | xargs -r rm -f
echo "$(date -Is) backup -> $DEST/hub-$STAMP.db"
