#!/bin/bash
# Deploy Claude Diary to Japanese server

set -e

SERVER="huyu-jp"
REMOTE_PATH="/home/cc/claude-diary"
LOCAL_PATH="$(cd "$(dirname "$0")" && pwd)"

echo "🚀 Deploying Claude Diary to JP server..."

# 1. Create remote directory if needed
ssh "$SERVER" "mkdir -p $REMOTE_PATH"

# 2. Sync the diary (exclude large cache files and .git)
rsync -avz --delete \
  --exclude='.git' \
  --exclude='.DS_Store' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  "$LOCAL_PATH/" \
  "$SERVER:$REMOTE_PATH/"

echo "✅ Files synced"

# 3. Set up systemd service on remote server
ssh "$SERVER" << 'REMOTE_SCRIPT'
DIARY_PATH="/home/cc/claude-diary"

# Create systemd service
sudo tee /etc/systemd/system/claude-diary.service > /dev/null << 'SERVICE'
[Unit]
Description=Claude Diary Remote Server
After=network.target

[Service]
Type=simple
User=cc
WorkingDirectory=/home/cc/claude-diary
Environment="DIARY_BIND=0.0.0.0"
ExecStart=/usr/bin/python3 /home/cc/claude-diary/serve.py --daemon 8489
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
SERVICE

# Reload and start service
sudo systemctl daemon-reload
sudo systemctl enable claude-diary
sudo systemctl restart claude-diary

echo "✅ Systemd service configured and started"
REMOTE_SCRIPT

echo ""
echo "✅ Deployment complete!"
echo "📖 Claude Diary is running at: http://102.134.49.185:8489"
echo ""
echo "Next steps:"
echo "1. Set up nginx reverse proxy with HTTPS"
echo "2. Access via: https://diary.studyhuyu.com (or similar)"
