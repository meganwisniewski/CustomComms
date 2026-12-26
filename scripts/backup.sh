#!/usr/bin/env bash
# Nightly encrypted backup of the hub's SQLite DB (people/circles, notification
# settings, passkeys, send log; messages themselves live on the Mac/BlueBubbles).
#
# The snapshot is a consistent plain export (decrypted from SQLCipher if the
# database is encrypted on the Pi), streamed out of the container, compressed and encrypted with `age` to
# a PUBLIC key. No plaintext copy is ever written to the Pi's disk, and the Pi
# cannot decrypt its own backups: the private key lives only with the owner.
# Keeps the 30 most recent. Any failure sends a push via Home Assistant.
#
# One-time setup on the Pi:
#   sudo apt install age
#   scripts/backup-keygen.sh        # creates the key; save the printed secret
#   scripts/dropbox-auth.sh         # optional: off-device copies to a Dropbox app folder
#   crontab -e                      # add:
#   17 3 * * * flock -n /tmp/customcomms-backup.lock /home/ubuntu/customcomms/scripts/backup.sh >> /home/ubuntu/customcomms-backups/backup.log 2>&1
#
# Restore: scripts/backup-restore.sh <file.db.gz.age>
set -euo pipefail
export PATH="/usr/local/bin:/usr/bin:/bin"
cd "$(cd "$(dirname "$0")/.." && pwd)"   # repo root (has docker-compose.yml and .env)

DEST="${BACKUP_DIR:-$HOME/customcomms-backups}"   # outside the repo, so auto-deploy never touches it
RECIPIENT_FILE="$DEST/recipient.txt"
KEEP=30
TMP=""
FAIL_REASON="unexpected error (see backup.log)"

# --- Failure alerts ----------------------------------------------------------
# Settings come from the environment, else the hub's .env. The token reaches
# curl on stdin, so it never shows in the process list.
envval() {
  if [ -n "${!1:-}" ]; then printf '%s' "${!1}"; else sed -n "s/^$1=//p" .env 2>/dev/null | tail -n 1; fi
}

notify_failure() {
  local url token target body
  url="$(envval HA_URL)"; token="$(envval HA_TOKEN)"; target="$(envval HA_NOTIFY_TARGET)"
  if [ -z "$url" ] || [ -z "$token" ] || [ -z "$target" ]; then
    echo "$(date -Is) (no alert sent: Home Assistant not configured)" >&2
    return 0
  fi
  body="$(python3 -c 'import json, sys; print(json.dumps({"title": "CustomComms backup failed", "message": sys.argv[1], "data": {"group": "customcomms"}}))' "$1")"
  printf 'header = "Authorization: Bearer %s"\n' "$token" \
    | curl -sS -m 15 -o /dev/null -K - -H 'Content-Type: application/json' \
        --data-binary "$body" "${url%/}/api/services/notify/$target" \
    || echo "$(date -Is) (alert could not be sent to Home Assistant)" >&2
}

on_exit() {
  local code=$?
  [ -n "$TMP" ] && rm -f "$TMP"
  if [ "$code" -ne 0 ]; then
    echo "$(date -Is) backup FAILED: $FAIL_REASON" >&2
    notify_failure "$FAIL_REASON"
  fi
}
trap on_exit EXIT

mkdir -p "$DEST"

# --- Local encrypted backup --------------------------------------------------
FAIL_REASON="no backup key on the Pi. Run scripts/backup-keygen.sh"
[ -s "$RECIPIENT_FILE" ]

STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$DEST/hub-$STAMP.db.gz.age"
TMP="$OUT.partial"

# Snapshot inside the container, print it to stdout and delete it there, all in
# one exec so the plaintext copy never leaves the container's tmp for long.
FAIL_REASON="could not snapshot and encrypt the hub database (is the hub running?)"
# The database may be encrypted on the Pi (HUB_DB_KEY); export a plain copy so a
# restore never depends on that key — the backup is protected by age instead.
docker compose exec -T hub python -c "
import os, sys
from app import dbcrypt
p = '/tmp/hubbak.db'
dbcrypt.export_plain(p)
try:
    with open(p, 'rb') as f:
        sys.stdout.buffer.write(f.read())
finally:
    os.remove(p)
" | gzip -9 | age -R "$RECIPIENT_FILE" > "$TMP"

FAIL_REASON="backup came out empty"
[ -s "$TMP" ]
mv "$TMP" "$OUT"
TMP=""

# Retain the most recent $KEEP backups.
ls -1t "$DEST"/hub-*.db.gz.age 2>/dev/null | tail -n +$((KEEP + 1)) | xargs -r rm -f
echo "$(date -Is) backup -> $OUT ($(du -h "$OUT" | cut -f1))"

# --- Off-device copy to Dropbox ------------------------------------------------
# An app-folder-only app (see scripts/dropbox-auth.sh). `copy`, not `sync`:
# anything missing remotely is uploaded, but losing the local folder never
# deletes the Dropbox copies. Then keep the $KEEP newest there too (names sort
# by timestamp).
REMOTE="${BACKUP_REMOTE:-dropbox-backup}"
if ! rclone listremotes 2>/dev/null | grep -qx "$REMOTE:"; then
  echo "$(date -Is) offsite skipped: no '$REMOTE' remote. Run scripts/dropbox-auth.sh" >&2
  exit 0
fi
FAIL_REASON="saved on the Pi, but the upload to Dropbox failed"
rclone copy "$DEST" "$REMOTE:" --include 'hub-*.db.gz.age' --retries 3
rclone lsf "$REMOTE:" --files-only --include 'hub-*.db.gz.age' | sort | head -n -"$KEEP" \
  | while read -r f; do rclone deletefile "$REMOTE:$f"; done
echo "$(date -Is) offsite -> $REMOTE: ($(rclone lsf "$REMOTE:" --files-only --include 'hub-*.db.gz.age' | wc -l) copies)"
