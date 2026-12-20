#!/bin/bash
# Show the Live sales tab full-screen on a monitor plugged into the mini PC.
# Uses Ubuntu Frame (a full-screen display server) + the WPE web kiosk, both from Canonical's snap store.
# Run once:   bash ~/cs-market-bot/deploy/kiosk.sh            (WPE web kiosk, light)
#             bash ~/cs-market-bot/deploy/kiosk.sh chromium   (Chromium instead – use if the screen stays grey)
# Undo:       bash ~/cs-market-bot/deploy/kiosk.sh off
set -e
URL="${KIOSK_URL:-http://localhost:8080/tv}"

if [ "$1" = "off" ]; then
  sudo snap set wpe-webkit-mir-kiosk daemon=false 2>/dev/null || true
  sudo snap set chromium daemon=false 2>/dev/null || true
  sudo snap set ubuntu-frame daemon=false || true
  sudo systemctl disable --now cs-market-bot-kiosk-wait.service 2>/dev/null || true
  echo "Kiosk switched off (the bot keeps running). Run without 'off' to switch it back on."
  exit 0
fi

echo "== Installing the full-screen display (Ubuntu Frame) =="
sudo snap install ubuntu-frame
sudo snap set ubuntu-frame daemon=true
sudo snap set ubuntu-frame config="cursor=null"          # no mouse pointer on the screen

if [ "$1" = "chromium" ]; then
  KIOSK=chromium
  echo "== Installing Chromium as the kiosk browser =="
  sudo snap set wpe-webkit-mir-kiosk daemon=false 2>/dev/null || true
  sudo snap install chromium
  sudo snap connect chromium:wayland ubuntu-frame || sudo snap connect chromium:wayland || true
  sudo snap set chromium url="$URL"
  sudo snap set chromium daemon=true
else
  KIOSK=wpe-webkit-mir-kiosk
  echo "== Installing the WPE web kiosk =="
  sudo snap set chromium daemon=false 2>/dev/null || true
  sudo snap install wpe-webkit-mir-kiosk
  sudo snap connect wpe-webkit-mir-kiosk:wayland ubuntu-frame || sudo snap connect wpe-webkit-mir-kiosk:wayland || true
  sudo snap set wpe-webkit-mir-kiosk url="$URL"
  sudo snap set wpe-webkit-mir-kiosk daemon=true
fi

# After a reboot the kiosk can start before the bot is up and show a blank page:
# this waits for the bot, then restarts the kiosk once so it loads the page.
sudo tee /etc/systemd/system/cs-market-bot-kiosk-wait.service >/dev/null <<UNIT
[Unit]
Description=Reload the Live sales kiosk once the CS2 Market Bot answers
After=docker.service network-online.target snap.ubuntu-frame.daemon.service
Wants=network-online.target
[Service]
Type=oneshot
ExecStart=/bin/bash -c 'for i in \$(seq 1 120); do curl -fs -o /dev/null http://localhost:8080/api/status && break; sleep 5; done; snap restart $KIOSK'
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable cs-market-bot-kiosk-wait.service
sudo systemctl start cs-market-bot-kiosk-wait.service
sleep 5
if ! snap services "$KIOSK" | grep -q " active"; then
  echo
  echo "!! The kiosk browser isn't running. Last log lines:"
  sudo snap logs "$KIOSK" -n 25 || true
fi

echo
echo "Done. The monitor on this PC now shows: $URL"
echo "Other devices still get the full dashboard at http://$(hostname -I | awk '{print $1}'):8080"
