#!/bin/bash
# EthanZero setup for a Raspberry Pi Zero 2 W running Raspberry Pi OS (64-bit).
# Run on the Pi from this folder:   sudo ./setup.sh
# Updates come from github.com/ExcaliburDev1/ethanzero by default. Another server:  sudo UPDATE_URL=https://example.com/ethanzero ./setup.sh
# Safe to run again. It backs up config.txt before changing it.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo ./setup.sh"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
U="${SUDO_USER:-pi}"
UH="$(getent passwd "$U" | cut -d: -f6)"
CFG=/boot/firmware/config.txt

echo "== 1/5 Updating config.txt (backup: $CFG.before-ethanzero)"
[ -f "$CFG.before-ethanzero" ] || cp "$CFG" "$CFG.before-ethanzero"
python3 - "$CFG" <<'PY'
import sys, re
p = sys.argv[1]
lines = open(p).read().splitlines()
out, in_block, seen_vc4 = [], False, False
for l in lines:
    s = l.strip()
    if s == "# --- EthanZero begin ---": in_block = True; continue
    if s == "# --- EthanZero end ---": in_block = False; continue
    if in_block: continue
    if s.startswith("dtoverlay=piscreen"): continue          # re-added below in DRM mode
    if s == "enable_uart=1": continue                        # GPIO 14/15 are used for Start + LED
    if s.startswith("dtoverlay=vc4-kms-v3d"):
        if seen_vc4: continue                                # drop the duplicate line
        seen_vc4 = True
    out.append(l)
block = """# --- EthanZero begin ---
[all]
# PiScreen in portrait (320x480) using the modern DRM driver, split into
# two 320x240 halves by the launcher (DS style).
dtoverlay=piscreen,drm,rotate=0
# Buttons: wire each between the GPIO pin and GND. They show up as keys.
dtoverlay=gpio-key,gpio=5,keycode=103,label=UP
dtoverlay=gpio-key,gpio=6,keycode=108,label=DOWN
dtoverlay=gpio-key,gpio=13,keycode=105,label=LEFT
dtoverlay=gpio-key,gpio=26,keycode=106,label=RIGHT
dtoverlay=gpio-key,gpio=16,keycode=45,label=A
dtoverlay=gpio-key,gpio=20,keycode=44,label=B
dtoverlay=gpio-key,gpio=12,keycode=31,label=X
dtoverlay=gpio-key,gpio=23,keycode=30,label=Y
dtoverlay=gpio-key,gpio=4,keycode=16,label=L
dtoverlay=gpio-key,gpio=27,keycode=17,label=R
dtoverlay=gpio-key,gpio=15,keycode=28,label=START
dtoverlay=gpio-key,gpio=2,keycode=54,label=SELECT
# Power button on GPIO 3: press to shut down, press again to turn on
dtoverlay=gpio-shutdown
# Power LED on GPIO 14 (through a resistor): lit while the handheld is on
dtoverlay=gpio-led,gpio=14,label=power,trigger=default-on
# Optional speaker amp (MAX98357A on GPIO 18/19/21): remove the # below
#dtoverlay=max98357a
# --- EthanZero end ---"""
open(p, "w").write("\n".join(out).rstrip() + "\n\n" + block + "\n")
PY

# GPIO 14/15 are buttons/LED now, so stop using them as a serial console
CMDLINE=/boot/firmware/cmdline.txt
[ -f "$CMDLINE" ] && sed -i 's/console=serial0,[0-9]* //' "$CMDLINE"

echo "== 2/5 Installing packages (this takes a while on a Zero 2 W)"
apt-get update
for pkg in wayvnc labwc wlr-randr foot python3-pygame retroarch netsurf-gtk wvkbd \
           bluez pipewire pipewire-pulse wireplumber libspa-0.2-bluetooth pulseaudio-utils \
           earlyoom zram-tools rfkill libretro-nestopia libretro-snes9x libretro-gambatte libretro-mgba \
           libretro-genesisplusgx libretro-beetle-pce-fast libretro-core-info; do
  apt-get install -y "$pkg" || echo "   (skipped $pkg: not in this OS's repos)"
done

echo "== 3/5 Installing the launcher"
VER="$(cat "$HERE/launcher/VERSION")"
install -d -o "$U" -g "$U" /opt/ethanzero /opt/ethanzero/releases "/opt/ethanzero/releases/$VER"
install -m 644 -o "$U" -g "$U" "$HERE"/launcher/*.py "$HERE"/launcher/store.json "$HERE/launcher/VERSION" "/opt/ethanzero/releases/$VER/"
install -d -o "$U" -g "$U" "/opt/ethanzero/releases/$VER/fonts"
install -m 644 -o "$U" -g "$U" "$HERE"/launcher/fonts/* "/opt/ethanzero/releases/$VER/fonts/"
ln -sfn "/opt/ethanzero/releases/$VER" /opt/ethanzero/current
chown -h "$U:$U" /opt/ethanzero/current
# Update server: pass one like  sudo UPDATE_URL=https://example.com/ethanzero ./setup.sh
echo "${UPDATE_URL:-https://raw.githubusercontent.com/ExcaliburDev1/ethanzero/main/release}" > /opt/ethanzero/update-url
# Let the launcher run OS updates and Wi-Fi changes without a password prompt
cat > /etc/sudoers.d/ethanzero <<SUDO
$U ALL=(root) NOPASSWD: /usr/bin/apt-get, /usr/bin/nmcli, /usr/sbin/rfkill, /usr/bin/pkill -TERM -x apt-get
SUDO
chmod 440 /etc/sudoers.d/ethanzero
install -m 755 "$HERE"/files/bin/* /usr/local/bin/
install -d -o "$U" -g "$U" "$UH/.config/ethanzero/labwc"
install -m 644 -o "$U" -g "$U" "$HERE"/files/labwc/* "$UH/.config/ethanzero/labwc/"
install -m 644 -o "$U" -g "$U" "$HERE/files/retroarch-ethanzero.cfg" "$UH/.config/ethanzero/"
for s in nes snes gb gbc gba genesis sms pce psx; do
  install -d -o "$U" -g "$U" "$UH/roms/$s"
done

# Bluetooth headphones + keep the Pi from freezing when memory runs out
usermod -aG bluetooth "$U" 2>/dev/null || true
systemctl enable --now bluetooth 2>/dev/null || true
systemctl enable --now earlyoom 2>/dev/null || true
if [ -f /etc/default/zramswap ]; then
  sed -i 's/^#\?ALGO=.*/ALGO=lz4/; s/^#\?PERCENT=.*/PERCENT=60/' /etc/default/zramswap
  systemctl restart zramswap 2>/dev/null || true
fi

# AirPods and many earbuds keep dropping on Linux unless Bluetooth runs in
# classic (BR/EDR) mode. Also keep the user's sound service running.
if [ -f /etc/bluetooth/main.conf ]; then
  python3 - /etc/bluetooth/main.conf <<'BTPY'
import re, sys
p = sys.argv[1]
text = open(p).read()
want = {"General": {"ControllerMode": "bredr", "FastConnectable": "true", "JustWorksRepairing": "always"},
        "Policy": {"AutoEnable": "true", "ReconnectAttempts": "7", "ReconnectIntervals": "1,2,4,8,16"}}
for section, keys in want.items():
    for k in keys:
        text = re.sub(rf"(?m)^\s*{k}\s*=.*\n", "", text)
    body = "".join(f"{k} = {v}\n" for k, v in keys.items())
    if re.search(rf"(?m)^\[{section}\]\s*$", text):
        text = re.sub(rf"(?m)^\[{section}\]\s*$", f"[{section}]\n{body}", text, count=1)
    else:
        text += f"\n[{section}]\n{body}"
open(p, "w").write(text)
BTPY
  systemctl restart bluetooth 2>/dev/null || true
fi
loginctl enable-linger "$U" 2>/dev/null || true
# Let WirePlumber run Bluetooth audio in this kiosk session (no desktop seat
# checks), and don't flip AirPods into low-quality call mode.
WPD="$UH/.config/wireplumber/wireplumber.conf.d"
install -d -o "$U" -g "$U" "$UH/.config/wireplumber" "$WPD"
cat > "$WPD/51-ethanzero-bluetooth.conf" <<'WP'
wireplumber.profiles = {
  main = {
    monitor.bluez.seat-monitoring = disabled
  }
}
wireplumber.settings = {
  bluetooth.autoswitch-to-headset-profile = false
}
monitor.bluez.properties = {
  bluez5.roles = [ a2dp_source ]
  bluez5.enable-hw-volume = true
}
WP
chown "$U:$U" "$WPD/51-ethanzero-bluetooth.conf"

install -d -o "$U" -g "$U" "$UH/music"
cat > "$UH/music/README.txt" <<'MUS'
Put music here (.ogg, .mp3 or .wav). It loops on these screens:
  home       home menu (game & app cards)
  setup      first-boot setup and touch calibration
  settings   Settings, Power and updates
  store      the Store
  bluetooth  Bluetooth (uses settings music if missing)
  games      game lists (uses home music if missing)
Example: home.ogg, store.mp3. Turn music on/off with the note button on the home menu.
MUS
chown "$U:$U" "$UH/music/README.txt"

install -d -o "$U" -g "$U" "$UH/sounds"
cat > "$UH/sounds/README.txt" <<'SND'
Put your own sound files here to replace EthanZero's sounds (.wav or .ogg):
  boot    start-up chime
  tap     touching a list item or key
  select  pressing a button / confirming
  back    going back
  error   something didn't work
  key     on-screen keyboard keys
  launch  starting a game
Example: boot.wav, select.wav. Restart EthanZero (Power > Restart) to hear them.
SND
chown "$U:$U" "$UH/sounds/README.txt"

# install -d only sets the owner of the last folder; fix the parents too
chown "$U:$U" "$UH/.config" "$UH/roms" "$UH/music" "$UH/sounds"
chown -R "$U:$U" "$UH/.config/ethanzero"

echo "== 4/5 Booting straight into EthanZero"
raspi-config nonint do_boot_behaviour B2   # console autologin (skips the desktop)
if ! grep -q "ethanzero" "$UH/.bash_profile" 2>/dev/null; then
  cat >> "$UH/.bash_profile" <<'PROF'

# ethanzero: start the handheld UI on the built-in screen (tty1 only, not SSH)
if [ "$(tty)" = "/dev/tty1" ] && [ -z "$WAYLAND_DISPLAY" ]; then
  labwc -C "$HOME/.config/ethanzero/labwc"
fi
PROF
  chown "$U:$U" "$UH/.bash_profile"
fi

SUDO_USER="$U" bash "$HERE/enable-vnc.sh" || echo "   (VNC setup skipped)"

echo "== 5/5 Done."
echo "Copy games into $UH/roms/<system>/ (for example over SFTP to $(hostname).local),"
echo "then reboot:  sudo reboot"
echo "To undo the screen/button changes: sudo cp $CFG.before-ethanzero $CFG"
