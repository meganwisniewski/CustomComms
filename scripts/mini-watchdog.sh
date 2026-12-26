#!/usr/bin/env bash
# Runs on the MAC MINI (not the Pi), every 2 minutes via the LaunchAgent in this
# folder (scripts/com.customcomms.bbwatchdog.plist). Keeps the iMessage bridge
# self-healing:
#   1. relaunches BlueBubbles if it has quit;
#   2. if the router stops answering on two checks in a row (Wi-Fi dropped or
#      stuck), turns Wi-Fi off and on to force a reconnect.
#
# One-time install on the mini:
#   mkdir -p ~/Library/LaunchAgents
#   cp /path/to/mini-watchdog.sh ~/mini-watchdog.sh && chmod +x ~/mini-watchdog.sh
#   # edit the plist's script path to /Users/<you>/mini-watchdog.sh, then:
#   cp /path/to/com.customcomms.bbwatchdog.plist ~/Library/LaunchAgents/
#   launchctl load ~/Library/LaunchAgents/com.customcomms.bbwatchdog.plist
# Log: /tmp/bb-watchdog.log
set -u
export PATH="/usr/sbin:/usr/bin:/bin:/sbin"
STATE=/tmp/bb-watchdog.misses

# 1) BlueBubbles running?
if ! pgrep -xq "BlueBubbles"; then
  echo "$(date) BlueBubbles not running: relaunching"
  open -a "BlueBubbles"
fi

# 2) Wi-Fi healthy? Ping the router (the default gateway).
GW="$(route -n get default 2>/dev/null | awk '/gateway:/{print $2}')"
WIFI="$(networksetup -listallhardwareports | awk '/Wi-Fi|AirPort/{getline; print $2; exit}')"
[ -n "$WIFI" ] || exit 0   # no Wi-Fi interface (e.g. on Ethernet): nothing to do

if [ -n "$GW" ] && ping -c 2 -t 4 "$GW" >/dev/null 2>&1; then
  rm -f "$STATE"
  exit 0
fi

misses=$(( $(cat "$STATE" 2>/dev/null || echo 0) + 1 ))
echo "$misses" > "$STATE"
echo "$(date) router ${GW:-(no gateway)} not answering (miss $misses)"
if [ "$misses" -ge 2 ]; then
  echo "$(date) cycling Wi-Fi on $WIFI"
  networksetup -setairportpower "$WIFI" off
  sleep 5
  networksetup -setairportpower "$WIFI" on
  rm -f "$STATE"
fi
