#!/usr/bin/env bash
# Create the backup encryption key. Run this YOURSELF in your own terminal.
#
# The secret key is printed once and never written to disk: save it in your
# password manager. Only the public half is kept on the Pi, so the Pi can
# encrypt backups but never read them.
set -euo pipefail
DEST="${BACKUP_DIR:-$HOME/customcomms-backups}"
RECIPIENT_FILE="$DEST/recipient.txt"
mkdir -p "$DEST"

if [ -s "$RECIPIENT_FILE" ] && [ "${1:-}" != "--replace" ]; then
  echo "A backup key already exists ($RECIPIENT_FILE)."
  echo "Re-run with --replace to make a new one. Older backups still need the OLD secret key."
  exit 1
fi

KEY="$(age-keygen 2>/dev/null)"
printf '%s\n' "$KEY" | age-keygen -y > "$RECIPIENT_FILE"

cat <<EOF

================ SAVE THIS SECRET KEY NOW ================
$(printf '%s\n' "$KEY" | grep '^AGE-SECRET-KEY-')
===========================================================

Store it in your password manager (e.g. "CustomComms backup key").
It is NOT saved anywhere on the Pi. Without it, backups cannot be restored.

Public key saved to $RECIPIENT_FILE
Clear this from your screen afterwards:  clear && printf '\e[3J'
EOF
