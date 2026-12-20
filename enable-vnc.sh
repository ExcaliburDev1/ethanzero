#!/bin/bash
# Turn on VNC for EthanZero on a Pi that already has it installed.
#   sudo ./enable-vnc.sh      then reboot
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo ./enable-vnc.sh"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
U="${SUDO_USER:-$(getent passwd 1000 | cut -d: -f1)}"
UH="$(getent passwd "$U" | cut -d: -f6)"

command -v wayvnc >/dev/null || apt-get install -y wayvnc
# The desktop's own VNC service can't see EthanZero and holds port 5900
for svc in wayvnc.service wayvnc-control.service vncserver-x11-serviced.service; do
  systemctl disable --now "$svc" 2>/dev/null || true
done
# Password login for VNC
if [ ! -f /etc/pam.d/wayvnc ]; then
  printf '@include common-auth\n@include common-account\n' > /etc/pam.d/wayvnc
fi
install -m 755 "$HERE/files/bin/ethanzero-vnc" /usr/local/bin/ethanzero-vnc
AUTO="$UH/.config/ethanzero/labwc/autostart"
if [ -f "$AUTO" ] && ! grep -q ethanzero-vnc "$AUTO"; then
  echo "ethanzero-vnc &" >> "$AUTO"
fi
# make sure the user owns their EthanZero settings (older installs made them root's)
[ -d "$UH/.config" ] && chown "$U:$U" "$UH/.config"
[ -d "$UH/.config/ethanzero" ] && chown -R "$U:$U" "$UH/.config/ethanzero"
[ -d "$UH/roms" ] && chown -R "$U:$U" "$UH/roms"
echo "VNC is on. Restart the Pi (sudo reboot), then connect RealVNC Viewer to"
echo "$(hostname).local and log in as '$U' with your Pi password."
