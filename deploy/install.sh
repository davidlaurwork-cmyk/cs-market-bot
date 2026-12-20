#!/usr/bin/env bash
# One-time setup on the Ubuntu server. Run as your normal user (not root):
#   bash <(curl -fsSL https://raw.githubusercontent.com/davidlaurwork-cmyk/cs-market-bot/main/deploy/install.sh)
# (the repo is private, so the README shows the exact command with your token)
set -euo pipefail
REPO="${REPO:-davidlaurwork-cmyk/cs-market-bot}"
DIR="$HOME/cs-market-bot"
CONF="$HOME/.config/cs-market-bot"

echo "== CS2 Market Bot – auto-update setup =="
if [ -z "${GH_TOKEN:-}" ]; then
  read -r -s -p "Paste your GitHub token (input is hidden): " GH_TOKEN; echo
fi
[ -n "$GH_TOKEN" ] || { echo "No token given."; exit 1; }

sudo apt-get update -qq && sudo apt-get install -y -qq git curl python3 >/dev/null
command -v docker >/dev/null || { echo "Installing Docker…"; curl -fsSL https://get.docker.com | sudo sh; sudo usermod -aG docker "$USER"; }

mkdir -p "$CONF" && chmod 700 "$CONF"
printf 'https://x-access-token:%s@github.com\n' "$GH_TOKEN" > "$CONF/git-credentials"
chmod 600 "$CONF/git-credentials"

# keep an existing (manually copied) install's data and settings
if [ -d "$DIR" ] && [ ! -d "$DIR/.git" ]; then
  BK="$HOME/cs-market-bot-backup-$(date +%Y%m%d-%H%M)"
  echo "Moving your current install to $BK (data and settings are carried over)"
  (cd "$DIR" && sudo docker compose down 2>/dev/null || true)
  mv "$DIR" "$BK"
fi
if [ ! -d "$DIR/.git" ]; then
  git -c credential.helper="store --file=$CONF/git-credentials" clone -q "https://github.com/$REPO.git" "$DIR"
fi
cd "$DIR"
git config credential.helper "store --file=$CONF/git-credentials"
if [ -n "${BK:-}" ]; then
  [ -d "$BK/data" ] && cp -a "$BK/data" "$DIR/"
  [ -f "$BK/config.yaml" ] && cp "$BK/config.yaml" "$DIR/config.yaml"
  [ -f "$BK/patterns.yaml" ] && cp "$BK/patterns.yaml" "$DIR/patterns.yaml"
fi
mkdir -p data
[ -f config.yaml ] || cp config.example.yaml config.yaml
[ -f patterns.yaml ] || cp patterns.example.yaml patterns.yaml
chmod +x deploy/*.sh

# systemd timer: run the updater every 2 minutes, also after reboots
sudo tee /etc/systemd/system/cs-market-bot-update.service >/dev/null <<EOF
[Unit]
Description=CS2 Market Bot auto-updater
After=network-online.target docker.service
Wants=network-online.target
[Service]
Type=oneshot
User=$USER
SupplementaryGroups=docker
WorkingDirectory=$DIR
ExecStart=/bin/bash $DIR/deploy/update.sh
TimeoutStartSec=900
EOF
sudo tee /etc/systemd/system/cs-market-bot-update.timer >/dev/null <<EOF
[Unit]
Description=Check GitHub for CS2 Market Bot updates every 2 minutes
[Timer]
OnBootSec=1min
OnUnitActiveSec=2min
Persistent=true
[Install]
WantedBy=timers.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now cs-market-bot-update.timer

echo "Building and starting the bot (first build takes a few minutes)…"
sudo docker compose up -d --build
git rev-parse HEAD > deploy/.state/good_commit 2>/dev/null || { mkdir -p deploy/.state; git rev-parse HEAD > deploy/.state/good_commit; }
python3 deploy/report.py installed || echo "(health report will be sent on the next run)"

IP=$(hostname -I | awk '{print $1}')
echo
echo "Done. Dashboard: http://$IP:8080"
echo "Updates from GitHub are applied automatically within ~2 minutes."
echo "Your settings: $DIR/config.yaml  (edit, then: cd $DIR && docker compose restart)"
