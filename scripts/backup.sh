#!/usr/bin/env bash
# Nightly encrypted backup of the hub's SQLite DB (people/circles, notification
# settings, passkeys, send log; messages themselves live on the Mac/BlueBubbles).
#
# The snapshot is taken with SQLite's online backup API (consistent while the hub
# writes), streamed out of the container, compressed and encrypted with `age` to
# a PUBLIC key. No plaintext copy is ever written to the Pi's disk, and the Pi
# cannot decrypt its own backups: the private key lives only with the owner.
# Keeps the 30 most recent.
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
cd "$(cd "$(dirname "$0")/.." && pwd)"   # repo root (has docker-compose.yml)

DEST="${BACKUP_DIR:-$HOME/customcomms-backups}"   # outside the repo, so auto-deploy never touches it
RECIPIENT_FILE="$DEST/recipient.txt"
KEEP=30
mkdir -p "$DEST"

if [ ! -s "$RECIPIENT_FILE" ]; then
  echo "$(date -Is) backup SKIPPED: no key yet. Run scripts/backup-keygen.sh" >&2
  exit 1
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$DEST/hub-$STAMP.db.gz.age"
TMP="$OUT.partial"
trap 'rm -f "$TMP"' EXIT

# Snapshot inside the container, print it to stdout and delete it there, all in
# one exec so the plaintext copy never leaves the container's tmp for long.
docker compose exec -T hub python -c "
import os, sqlite3, sys
p = '/tmp/hubbak.db'
s = sqlite3.connect('/data/hub.db'); d = sqlite3.connect(p)
s.backup(d); d.close(); s.close()
try:
    with open(p, 'rb') as f:
        sys.stdout.buffer.write(f.read())
finally:
    os.remove(p)
" | gzip -9 | age -R "$RECIPIENT_FILE" > "$TMP"

[ -s "$TMP" ] || { echo "$(date -Is) backup FAILED: empty output" >&2; exit 1; }
mv "$TMP" "$OUT"
trap - EXIT

# Retain the most recent $KEEP backups.
ls -1t "$DEST"/hub-*.db.gz.age 2>/dev/null | tail -n +$((KEEP + 1)) | xargs -r rm -f
echo "$(date -Is) backup -> $OUT ($(du -h "$OUT" | cut -f1))"

# Off-device copy to Dropbox (an app-folder-only app; see scripts/dropbox-auth.sh).
# `copy`, not `sync`: anything missing remotely is uploaded, but losing the local
# folder never deletes the Dropbox copies. Then keep the $KEEP newest there too
# (names sort by timestamp).
REMOTE="${BACKUP_REMOTE:-dropbox-backup}"
if rclone listremotes 2>/dev/null | grep -qx "$REMOTE:"; then
  if rclone copy "$DEST" "$REMOTE:" --include 'hub-*.db.gz.age' --retries 3; then
    rclone lsf "$REMOTE:" --files-only --include 'hub-*.db.gz.age' | sort | head -n -"$KEEP" \
      | while read -r f; do rclone deletefile "$REMOTE:$f"; done
    echo "$(date -Is) offsite -> $REMOTE: ($(rclone lsf "$REMOTE:" --files-only --include 'hub-*.db.gz.age' | wc -l) copies)"
  else
    echo "$(date -Is) offsite FAILED: could not upload to $REMOTE:" >&2
    exit 1
  fi
else
  echo "$(date -Is) offsite skipped: no '$REMOTE' remote. Run scripts/dropbox-auth.sh" >&2
fi
