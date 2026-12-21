# EthanZero: a DS-style handheld on a Pi Zero 2 W

## How it works
Your config shows a **PiScreen** (3.5" 480x320 SPI touch screen). EthanZero turns it to
portrait (320x480) and splits it into two 4:3 screens with a "hinge" between them:

* **Top screen:** analog clock and month calendar on the home screen, big titles and
  info elsewhere. Games play here.
* **Bottom screen:** everything you tap, with a stylus or finger: big panels, lists, an
  on-screen keyboard, and Back / OK bars along the bottom edge. The D-pad and A / B work too.
* **Your color:** the favorite color you pick in setup tints the whole system.
* **Look:** early-2000s handheld style: pixel font (DotGothic16, SIL Open Font License),
  glossy gradient buttons with chunky outlines, striped backgrounds.
* **Sounds:** original chip-style chimes made in code. To use your own, copy `.wav` or `.ogg`
  files into `~/sounds/` on the Pi named `boot`, `tap`, `select`, `back`, `error`, `key`,
  `launch` (for example `boot.wav`), then restart EthanZero.

First boot runs a **setup wizard**: Hello > favorite color > your name > Wi-Fi (pick a
network, type the password on the touch keyboard) > check for updates > Done. You can run
it again from Settings.

Home screen: Games, Internet, Wi-Fi, Settings, Power. While a game runs, the bottom screen
has Menu, Fast, Save, Load and Quit.

Settings: Wi-Fi, Name, Color, Update, Volume, OS update (Raspberry Pi OS packages), Server
(where EthanZero updates come from), Run setup again.

![screens](screens.png)
![home](screens-home.png)

## Plug-and-play install (Windows)
1. Unzip `ethanzero.zip`, put the Pi's SD card in your PC.
2. Double-click `INSTALL-ETHANZERO.bat` and press Y. It finds the card (the "bootfs"
   drive), copies EthanZero onto it and adds a one-time installer. Wi-Fi, login and SSH
   settings on the card are not touched.
3. Put the card in the Pi and power it on. It restarts once, installs over Wi-Fi
   (20-40 minutes), then restarts into EthanZero's setup screen.

While it installs, the PiScreen shows "EthanZero is installing, please wait." with a
progress bar and the time left. You can also watch from a phone or PC on the same Wi-Fi at
`http://ESGS.local:8080` (VNC can't show it, because the desktop isn't running yet).
Progress is also written to `ethanzero-install.log` on the card. No internet on that boot? It
tries again on the next one. To cancel before first boot, copy
`cmdline.txt.before-ethanzero` over `cmdline.txt` on the card.

## Manual install (over SSH)
1. Copy this `ethanzero` folder to the Pi, e.g. `scp -r ethanzero pi@ESGS.local:`
2. On the Pi: `cd ethanzero && sudo ./setup.sh`
   (with an update server: `sudo UPDATE_URL=https://your.server/ethanzero ./setup.sh`)
3. Put games you own (or free homebrew) in `~/roms/nes`, `~/roms/snes`, `~/roms/gb`,
   `~/roms/gbc`, `~/roms/gba`, `~/roms/genesis`, `~/roms/sms`, `~/roms/pce`, `~/roms/psx`.
   An SFTP app (WinSCP, Cyberduck, FileZilla) to `ESGS.local` works well.
4. `sudo reboot`. It boots straight into EthanZero. SSH still works.

Undo: `sudo cp /boot/firmware/config.txt.before-ethanzero /boot/firmware/config.txt`, then
`sudo raspi-config` > System > Boot to set the desktop back.

## VNC (see and tap the handheld from your PC)
EthanZero runs its own VNC server showing the handheld screen. In RealVNC Viewer connect to
`ESGS.local` and log in with your Pi username and password. Clicking works like tapping.
In-game buttons still come from the handheld's own buttons, not the PC keyboard.

To update a handheld that already has EthanZero, double-click `UPDATE-PI.bat` (the Pi must be
on the same Wi-Fi). It keeps your games and settings, and turns VNC on.

## Automatic updates (GitHub)
The handheld gets its updates from https://github.com/ExcaliburDev1/ethanzero.
It checks a minute after starting and then every 6 hours. When there's a new version it
downloads it in the background, waits until you're on the home menu and not playing,
shows "Updated! Restarting..." and restarts into the new version. Turn it off or change
the server in Settings.

To publish a new version from your computer (in a clone of the repo):
1. Change the code, then run `./make-release.sh 1.6.0 "" "What changed"`.
   (The empty "" means "use the GitHub repo".)
2. `git add -A && git commit -m "EthanZero 1.6.0" && git push`

The `release/` folder holds `manifest.json`, the version's `.tar.gz` and `store.json`.
GitHub can take about 5 minutes to serve new files.

Each download is checked against its checksum before install. Every version is kept in
`/opt/ethanzero/releases/`, and if a new version crashes three times right after starting,
it goes back to the previous one by itself. "OS update" in Settings runs the normal
Raspberry Pi OS updates.

## Home menu, apps and music
The home menu is a row of cards: every game is a cartridge-style card, followed by the
system apps (Store, Internet, Bluetooth, Settings). Swipe or tap the side cards to scroll,
tap the middle card to open it. The buttons along the bottom are Wi-Fi, Bluetooth,
music on/off, Settings and Power.

* **Built-in games and apps:** Doodle (draw and save pictures to `~/pictures`), Bounce
  (break the blocks, the ball flies across both screens), Memory (find the pairs) and
  Snake (steer with the touch pad). Best scores are saved.
* **Card art:** put a picture next to a game with the same name, e.g. `Zelda.gba` and
  `Zelda.png`, and it shows on the card.
* **Store:** 60 free homebrew games (Game Boy, Game Boy Color, NES and GBA), plus emulators
  and the web browser. "Get all games" downloads every game at once. Drag a long list with
  your finger to scroll. Every game's maker allows sharing it: see [GAMES.md](GAMES.md) for
  each license and source. The list lives in `launcher/store.json`.
* **Bluetooth:** pair AirPods or a speaker; sound switches to them automatically.
  Bluetooth and Wi-Fi share one radio on the Zero 2 W, so sound can stutter while
  downloading.
* **Internet:** uses NetSurf, a light browser that fits in 512 MB. The old Chromium setup
  ran the Pi out of memory, which froze it. earlyoom and compressed swap (zram) now stop a
  runaway app from locking the whole handheld.
* **Music:** copy music into `~/music/` named `home`, `setup`, `settings`, `store`,
  `bluetooth` or `games` (.ogg, .mp3 or .wav). It loops on those screens and stops for games.

## Touch-only play
No buttons needed. While a game runs, the bottom screen is a gamepad: D-pad (slide for
diagonals), A / B / X / Y, L / R, Select / Start, and Menu (save, load, fast forward, quit).
The PiScreen is a resistive touch screen, so it feels one touch at a time: you can slide
from the D-pad to A, but not hold both. Real buttons (below) fix that and work alongside.

First boot asks you to tap 4 targets to line up the touch screen. Redo it any time in
Settings > Touch. If the picture is upside down, use Settings > Flip.

## Buttons (optional, wire each between the pin and any GND pin)
| Button | GPIO | Pin | | Button | GPIO | Pin |
|---|---|---|---|---|---|---|
| Up | 5 | 29 | | A | 16 | 36 |
| Down | 6 | 31 | | B | 20 | 38 |
| Left | 13 | 33 | | X | 12 | 32 |
| Right | 26 | 37 | | Y | 23 | 16 |
| L | 4 | 7 | | | | |
| R | 27 | 13 | | Select | 2 | 3 |
| Start | 15 | 10 | | Power button | 3 | 5 |
| Power LED (+) | 14 | 8 | | | | |

No resistors needed for buttons (internal pull-ups). The **power button** (GPIO 3) shuts the
handheld down, and pressing it again turns it back on. The power LED needs a resistor
(about 330 ohm) between GPIO 14 and the LED, and stays lit while it's on. See
`hardware/HARDWARE-GUIDE.md` for wiring and the case. The PiScreen keeps GPIO 7-11, 17, 22, 24, 25; GPIO 14/15 are Power LED and Start (the serial console is turned off); GPIO 18/19/21 are kept for an optional speaker amp. The PiScreen covers
the header, so solder wires on the underside of the Pi or use a stacking header.

## Hardware to finish the handheld
* **Buttons:** 12 tactile switches (6x6 mm) or a perfboard; ~$5.
* **Sound:** the Zero 2 W has no headphone jack. Easiest is a MAX98357A I2S amp + small
  speaker (uncomment `dtoverlay=max98357a` in config.txt), or a USB audio dongle.
* **Battery:** a LiPo (2000 mAh+) with a 5 V boost/charger such as Adafruit PowerBoost 1000C
  or a PiSugar. Expect roughly 2-3 hours of play.
* **Case:** a 3D-printed clamshell, or start with the board on a backplate.

## Want two real screens later?
Add a small HDMI screen on the mini-HDMI port as the top screen, delete `hdmi_ignore_hotplug=1`
from config.txt, keep the PiScreen as the touch bottom screen, and change the RetroArch window
rule to `MoveToOutput HDMI-A-1`. I can make that change when you have the screen.

## Honest limits
* 512 MB RAM. NES, SNES, Game Boy, GBA, Genesis and Master System run well. PlayStation is
  hit and miss. **Real Nintendo DS games will mostly be too slow** on this board.
* Chromium works but is slow at 512 MB and tiny at 320x480. Fine for simple pages and
  looking things up; not for YouTube.
* Not tested on your hardware yet. Things most likely to need a tweak on first boot:
  touch direction (add `invx`, `invy` or `swapxy` to the `dtoverlay=piscreen,...` line) and
  whether a package name is missing on your OS version (the script skips and lists it).
