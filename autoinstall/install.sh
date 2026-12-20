#!/bin/bash
# Step 2 of the plug-and-play install: runs setup.sh once the Pi is online,
# then reboots into EthanZero. Progress goes to ethanzero-install.log on the
# SD card's boot partition (readable from Windows).
B=/boot/firmware
[ -d "$B/ethanzero" ] || B=/boot
LOG="$B/ethanzero-install.log"
exec > >(tee -a "$LOG") 2>&1
echo "=================================================="
echo " Installing EthanZero. This takes 20-40 minutes."
echo " Leave the power on. The Pi restarts when done."
echo " $(date)"
echo "=================================================="

# Install screen on the PiScreen + status page at http://<hostname>.local:8080
STATUS_DIR=/run/ethanzero-status
mkdir -p "$STATUS_DIR"
python3 "$B/ethanzero/autoinstall/status.py" "$LOG" "$STATUS_DIR" &
STATUS_PID=$!
python3 -m http.server 8080 --directory "$STATUS_DIR" >/dev/null 2>&1 &
WEB_PID=$!
setterm --cursor off --blank 0 >/dev/tty1 2>/dev/null || true
finish() { sleep 7; kill "$STATUS_PID" "$WEB_PID" 2>/dev/null; }

echo "Waiting for the internet..."
online=0
for i in $(seq 1 60); do
  if getent hosts deb.debian.org >/dev/null && getent hosts archive.raspberrypi.com >/dev/null; then online=1; break; fi
  sleep 5
done
if [ "$online" -ne 1 ]; then
  echo "No internet after 5 minutes. Check the Wi-Fi settings."
  echo "EthanZero will try again on the next boot."
  finish
  exit 0
fi

U="$(getent passwd 1000 | cut -d: -f1)"
U="${U:-pi}"
echo "Installing for user: $U"
if SUDO_USER="$U" bash "$B/ethanzero/setup.sh"; then
  echo "EthanZero installed. Restarting in 10 seconds."
  systemctl disable ethanzero-install.service
  rm -f /etc/systemd/system/ethanzero-install.service
  mv "$B/ethanzero" "$B/ethanzero-installed" 2>/dev/null || true
  sync
  finish
  systemctl reboot
else
  echo "Install hit an error (see above). It will try again on the next boot."
  finish
fi
