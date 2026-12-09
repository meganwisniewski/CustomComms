#!/usr/bin/env bash
# Runs on the MAC MINI (not the Pi). Relaunches BlueBubbles if it has died, so the
# iMessage bridge self-heals without you noticing. Pair it with the LaunchAgent
# plist in this folder (scripts/com.customcomms.bbwatchdog.plist).
#
# One-time install on the mini:
#   mkdir -p ~/Library/LaunchAgents
#   cp /path/to/mini-watchdog.sh ~/mini-watchdog.sh && chmod +x ~/mini-watchdog.sh
#   # edit the plist's script path to /Users/<you>/mini-watchdog.sh, then:
#   cp /path/to/com.customcomms.bbwatchdog.plist ~/Library/LaunchAgents/
#   launchctl load ~/Library/LaunchAgents/com.customcomms.bbwatchdog.plist
if ! pgrep -xq "BlueBubbles"; then
  echo "$(date) BlueBubbles not running — relaunching"
  open -a "BlueBubbles"
fi
