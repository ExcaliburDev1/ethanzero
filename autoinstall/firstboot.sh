#!/bin/bash
# Step 1 of the plug-and-play install. Runs once, very early in boot, because
# INSTALL-ETHANZERO.bat added it to cmdline.txt. It removes itself from
# cmdline.txt, registers the real installer to run once the network is up, and
# then the Pi reboots.
B=/boot/firmware
[ -d "$B" ] || B=/boot
sed -i -e 's| systemd.run=[^ ]*ethanzero[^ ]*||' \
       -e 's| systemd.run_success_action=reboot||' \
       -e 's| systemd.unit=kernel-command-line.target||' "$B/cmdline.txt"
cat > /etc/systemd/system/ethanzero-install.service <<UNIT
[Unit]
Description=Install EthanZero
Wants=network-online.target
After=network-online.target
Before=display-manager.service getty@tty1.service
ConditionPathExists=$B/ethanzero/setup.sh

[Service]
Type=oneshot
ExecStart=/bin/bash $B/ethanzero/autoinstall/install.sh
StandardOutput=journal+console
StandardError=journal+console
TimeoutStartSec=infinity

[Install]
WantedBy=multi-user.target
UNIT
mkdir -p /etc/systemd/system/multi-user.target.wants
ln -sf /etc/systemd/system/ethanzero-install.service /etc/systemd/system/multi-user.target.wants/ethanzero-install.service
echo "$(date) firstboot: installer scheduled" >> "$B/ethanzero-install.log"
sync
exit 0
