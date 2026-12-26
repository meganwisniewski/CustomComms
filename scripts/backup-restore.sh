#!/usr/bin/env bash
# Restore the hub's database from an encrypted backup.
#
#   scripts/backup-restore.sh ~/customcomms-backups/hub-YYYYMMDD-HHMMSS.db.gz.age
#
# Asks for the secret key (from your password manager; typing is hidden), checks
# the decrypted file is a healthy SQLite DB, keeps a copy of the current DB, then
# swaps the backup in and restarts the hub. The key is never written to disk.
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
SRC="${1:?usage: $0 <backup.db.gz.age>}"
[ -f "$SRC" ] || { echo "No such file: $SRC" >&2; exit 1; }

read -rsp "Paste the backup secret key (AGE-SECRET-KEY-...): " KEY; echo
WORK="$(mktemp -d)"; chmod 700 "$WORK"
trap 'rm -rf "$WORK"' EXIT

if ! age -d -i <(printf '%s\n' "$KEY") -o "$WORK/hub.db.gz" "$SRC" 2>/dev/null; then
  echo "Could not decrypt: wrong key, or the file isn't one of these backups. Nothing changed." >&2
  exit 1
fi
unset KEY
gunzip "$WORK/hub.db.gz"
python3 -c "
import sqlite3, sys
r = sqlite3.connect(sys.argv[1]).execute('pragma integrity_check').fetchone()[0]
sys.exit(0 if r == 'ok' else 'integrity check failed: ' + r)
" "$WORK/hub.db"
echo "Backup decrypted and verified."

read -rp "Replace the live hub database with this backup? [y/N] " OK
[ "$OK" = "y" ] || [ "$OK" = "Y" ] || { echo "Cancelled; nothing changed."; exit 0; }

docker compose stop hub
VOL="$(docker volume inspect -f '{{.Mountpoint}}' customcomms_hub-data)"
STAMP="$(date +%Y%m%d-%H%M%S)"
sudo cp -p "$VOL/hub.db" "$VOL/hub.db.before-restore-$STAMP"
sudo rm -f "$VOL/hub.db-wal" "$VOL/hub.db-shm"
sudo cp "$WORK/hub.db" "$VOL/hub.db"
docker compose up -d hub
echo "Restored. The previous database is kept as hub.db.before-restore-$STAMP in the hub's volume."
echo "If HUB_DB_KEY is set, the hub re-encrypts the restored database as it starts."
