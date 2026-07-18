#!/bin/bash
# Deploy Claude Diary to the JP server → https://studyhuyu.com/diary/ (basic-auth)
#
# Architecture on the server:
#   - systemd unit `claude-diary` runs serve.py as user cc, bound to 172.18.0.1:8489
#     (the docker bridge IP — reachable only by the gateway containers + the host,
#     never from the internet; ufw additionally scopes 8489 to 172.18.0.0/16)
#   - the gateway nginx (/home/cc/gateway) proxies /diary/ → 172.18.0.1:8489
#     behind HTTP basic auth (credentials in gateway/diary.htpasswd)
#
# Sync is ONE-WAY (Mac → server): ⭐ favourites starred remotely are overwritten
# on the next deploy.
#
#   deploy.sh              full deploy: sync + (re)install systemd unit + restart
#   deploy.sh --sync-only  refresh + rsync only (what the hourly launchd job runs;
#                          the server reads files from disk, no restart needed)

set -e

SERVER="huyu-jp"                      # ssh alias in ~/.ssh/config
REMOTE_PATH="/home/cc/claude-diary"
LOCAL_PATH="$(cd "$(dirname "$0")" && pwd)"

[ "$1" = "--sync-only" ] || echo "🚀 Deploying Claude Diary to the JP server…"

# 0. Refresh the diary from local transcripts first
python3 "$LOCAL_PATH/extract.py" --quiet || true

# 1. Sync files (state.json and the .app are local-only)
rsync -az --delete --delete-excluded \
  --exclude='.git' \
  --exclude='.DS_Store' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='Claude Diary.app' \
  --exclude='state.json' \
  "$LOCAL_PATH/" "$SERVER:$REMOTE_PATH/"

if [ "$1" = "--sync-only" ]; then
    echo "[$(date '+%F %T')] synced"
    exit 0
fi

# 2. (Re)install the systemd unit — idempotent — and restart
ssh "$SERVER" 'sudo tee /etc/systemd/system/claude-diary.service > /dev/null << "UNIT"
[Unit]
Description=Claude Diary viewer (proxied at https://studyhuyu.com/diary/)
# Binds the docker bridge IP, so the bridge must exist first
After=network.target docker.service
Wants=docker.service

[Service]
Type=simple
User=cc
WorkingDirectory=/home/cc/claude-diary
Environment="DIARY_BIND=172.18.0.1"
ExecStart=/usr/bin/python3 /home/cc/claude-diary/serve.py --daemon 8489
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload && sudo systemctl enable --quiet claude-diary && sudo systemctl restart claude-diary'

echo "✅ Deployed — https://studyhuyu.com/diary/"
