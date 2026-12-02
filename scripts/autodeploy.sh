#!/usr/bin/env bash
# Auto-deploy: pull + rebuild when the tracked branch has new commits on origin.
# Meant to run on the Pi on a 1-minute cron (guarded by flock so a long build
# never overlaps the next tick). It rebuilds ONLY when origin is ahead, so an
# idle minute costs just a `git fetch`.
#
# One-time install on the Pi (as the ubuntu user):
#   crontab -e      # add the line below, then save:
#   * * * * * flock -n /tmp/customcomms-deploy.lock /home/ubuntu/customcomms/scripts/autodeploy.sh >> /home/ubuntu/customcomms/deploy.log 2>&1
#
# Watch it:   tail -f ~/customcomms/deploy.log
set -euo pipefail
export PATH="/usr/local/bin:/usr/bin:/bin"

BRANCH="claude/communication-hub-setup-i5jb8q"
cd "$(cd "$(dirname "$0")/.." && pwd)"   # repo root

git fetch --quiet origin "$BRANCH"
LOCAL="$(git rev-parse HEAD)"
REMOTE="$(git rev-parse "origin/$BRANCH")"
[ "$LOCAL" = "$REMOTE" ] && exit 0   # already up to date — nothing to do

echo "$(date -Is) deploying ${LOCAL:0:7} -> ${REMOTE:0:7}"
git checkout --quiet "$BRANCH"
git pull --ff-only --quiet origin "$BRANCH"
docker compose up -d --build
echo "$(date -Is) deploy done"

# auto-deploy pipeline test: 2026-12-02T20:44Z
