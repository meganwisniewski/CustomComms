#!/usr/bin/env bash
# Connect the Pi to a Dropbox "App folder" app for off-device backup copies.
# Run this YOURSELF on the Pi. Uses Dropbox's no-redirect sign-in: you open a
# link, click Allow, and paste back the code Dropbox shows. No redirect URI or
# port forwarding needed.
#
# Before running: create a Dropbox app at https://www.dropbox.com/developers/apps
# (Scoped access, App folder) and on its Permissions tab tick
# files.metadata.read, files.content.read, files.content.write, then Submit.
#
# The app key/secret and the resulting token are written only to rclone's
# config file (mode 600) as remote "dropbox-backup"; nothing is printed.
set -euo pipefail
REMOTE="dropbox-backup"

read -rp  "App key: " KEY
read -rsp "App secret (hidden): " SECRET; echo
[ -n "$KEY" ] && [ -n "$SECRET" ] || { echo "Both are required." >&2; exit 1; }

echo
echo "1. Open this link in your browser and click Allow:"
echo "   https://www.dropbox.com/oauth2/authorize?client_id=${KEY}&response_type=code&token_access_type=offline"
echo
read -rsp "2. Paste the code Dropbox shows you (hidden): " CODE; echo

# Exchange the code for a long-lived refresh token. Credentials go via stdin,
# not the command line, so they never show up in the process list.
RESP="$(printf 'user = "%s:%s"\n' "$KEY" "$SECRET" | curl -sS -K - \
  https://api.dropboxapi.com/oauth2/token \
  --data-urlencode "code=$CODE" -d grant_type=authorization_code)"

CONF="$(rclone config file | tail -n 1)"
mkdir -p "$(dirname "$CONF")"
umask 077
RESP="$RESP" KEY="$KEY" SECRET="$SECRET" python3 - "$CONF" "$REMOTE" <<'PY'
import configparser, datetime, json, os, sys
conf, remote = sys.argv[1], sys.argv[2]
r = json.loads(os.environ["RESP"])
if "refresh_token" not in r:
    sys.exit("Dropbox refused the code: " + (r.get("error_description") or r.get("error") or "unknown error")
             + "\nCheck the app key/secret and the Permissions tab, then run this again for a fresh code.")
expiry = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=int(r.get("expires_in", 0)) - 60)
token = {"access_token": r["access_token"], "token_type": "bearer",
         "refresh_token": r["refresh_token"], "expiry": expiry.isoformat().replace("+00:00", "Z")}
c = configparser.ConfigParser(interpolation=None)
c.read(conf)
c[remote] = {"type": "dropbox", "client_id": os.environ["KEY"],
             "client_secret": os.environ["SECRET"], "token": json.dumps(token)}
with open(conf, "w") as f:
    c.write(f)
os.chmod(conf, 0o600)
PY
unset SECRET CODE RESP

# Prove it works: write, list and remove a test file in the app folder.
echo ok | rclone rcat "$REMOTE:.connection-test"
rclone lsf "$REMOTE:" | grep -q '^.connection-test$'
rclone deletefile "$REMOTE:.connection-test"
echo
echo "Connected. Backups will be copied to your Dropbox app folder (Apps/<your app name>)."
