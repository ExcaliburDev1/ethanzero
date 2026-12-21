"""EthanZero home menu (game & app cards), system apps and music.

Mixed into ethanzero.App, so `self` has the App's drawing helpers
(glossy, text, paper, top_bar, ...), settings (self.s), sounds and scenes.
"""

import hashlib
import json
import math
import re
import subprocess
import time
import urllib.request
from pathlib import Path

import pygame

HOME = Path.home()
MUSIC_DIR = HOME / "music"
MUSIC_SLOTS = ["home", "setup", "settings", "store", "bluetooth", "games"]
STORE_CATALOG = Path(__file__).resolve().parent / "store.json"

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
INK = (40, 44, 52)
SOFT = (120, 126, 140)

SYSTEM_COLORS = {
    "nes": (196, 40, 48), "snes": (104, 84, 168), "gb": (128, 140, 84), "gbc": (200, 56, 140),
    "gba": (72, 64, 168), "genesis": (44, 44, 52), "sms": (40, 96, 184), "pce": (228, 136, 24),
    "psx": (112, 116, 128),
}
SYSTEM_TAGS = {"nes": "NES", "snes": "SNES", "gb": "GB", "gbc": "GBC", "gba": "GBA",
               "genesis": "GEN", "sms": "SMS", "pce": "PCE", "psx": "PS1"}

CARD_BIG = (104, 124)
CARD_SMALL = (74, 90)
CARD_GAP = 92            # distance between card centers
CARD_Y = 116             # card center, relative to the bottom screen


def mix(c, other, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c, other))


def run(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


class HomeMixin:
    # ================================================= pixel icons
    def icon(self, name, center, size, color):
        """Simple original icons drawn with lines (no image files)."""
        cx, cy = center
        r = size // 2
        w = max(2, size // 12)
        if name == "store":  # shopping bag
            body = pygame.Rect(cx - r + 2, cy - r // 3, 2 * r - 4, r + r // 3 + r // 2)
            pygame.draw.rect(self.screen, color, body, w, border_radius=3)
            pygame.draw.arc(self.screen, color, (cx - r // 2, cy - r, r, r), 0, math.pi, w)
            pygame.draw.circle(self.screen, color, (cx, cy + r // 3), max(2, r // 5))
        elif name == "internet":  # globe
            pygame.draw.circle(self.screen, color, center, r, w)
            pygame.draw.ellipse(self.screen, color, (cx - r // 2, cy - r, r, 2 * r), w)
            pygame.draw.line(self.screen, color, (cx - r, cy), (cx + r, cy), w)
            pygame.draw.line(self.screen, color, (cx - r + 3, cy - r // 2), (cx + r - 3, cy - r // 2), max(1, w - 1))
            pygame.draw.line(self.screen, color, (cx - r + 3, cy + r // 2), (cx + r - 3, cy + r // 2), max(1, w - 1))
        elif name == "settings":  # gear
            for k in range(8):
                a = k * math.pi / 4
                tooth = pygame.Rect(0, 0, w * 2 + 2, w * 2 + 2)
                tooth.center = (cx + math.cos(a) * (r - w), cy + math.sin(a) * (r - w))
                pygame.draw.rect(self.screen, color, tooth)
            pygame.draw.circle(self.screen, color, center, int(r * 0.72))
            pygame.draw.circle(self.screen, WHITE, center, max(2, r // 3))
        elif name == "bluetooth":
            h = r
            pts = [(cx - h // 2, cy - h // 2), (cx + h // 2, cy + h // 2), (cx, cy + h),
                   (cx, cy - h), (cx + h // 2, cy - h // 2), (cx - h // 2, cy + h // 2)]
            pygame.draw.lines(self.screen, color, False, pts, w)
        elif name == "wifi":
            for k, rad in enumerate((r, int(r * 0.66), int(r * 0.33))):
                pygame.draw.arc(self.screen, color, (cx - rad, cy - rad + r // 2, 2 * rad, 2 * rad),
                                math.pi / 4, 3 * math.pi / 4, w)
            pygame.draw.circle(self.screen, color, (cx, cy + r // 2), max(2, w))
        elif name == "power":
            pygame.draw.arc(self.screen, color, (cx - r + 2, cy - r + 3, 2 * r - 4, 2 * r - 4),
                            -math.pi * 1.25 + math.pi * 2, math.pi * 0.25 + math.pi * 2, w)
            pygame.draw.arc(self.screen, color, (cx - r + 2, cy - r + 3, 2 * r - 4, 2 * r - 4),
                            math.pi * 0.75, math.pi * 2.25, w)
            pygame.draw.line(self.screen, color, (cx, cy - r), (cx, cy), w + 1)
        elif name == "music":
            pygame.draw.line(self.screen, color, (cx - r // 3, cy + r // 2), (cx - r // 3, cy - r + 2), w)
            pygame.draw.line(self.screen, color, (cx + r // 2, cy + r // 3), (cx + r // 2, cy - r + 6), w)
            pygame.draw.line(self.screen, color, (cx - r // 3, cy - r + 2), (cx + r // 2, cy - r + 6), w + 1)
            pygame.draw.circle(self.screen, color, (cx - r // 2, cy + r // 2), max(3, r // 4))
            pygame.draw.circle(self.screen, color, (cx + r // 3, cy + r // 3), max(3, r // 4))
        elif name == "pencil":
            pts = [(cx - r + 2, cy + r - 2), (cx - r + 2 + r // 3, cy + r - 2 - r // 3 + r // 3 - r // 3)]
            body = [(cx - r + 4, cy + r - 9), (cx + r - 9, cy - r + 4), (cx + r - 4, cy - r + 9), (cx - r + 9, cy + r - 4)]
            pygame.draw.polygon(self.screen, color, body)
            pygame.draw.polygon(self.screen, color, [(cx - r + 1, cy + r - 1), (cx - r + 4, cy + r - 9), (cx - r + 9, cy + r - 4)])
            del pts
        elif name == "ball":
            pygame.draw.circle(self.screen, color, center, int(r * 0.55))
            for k in range(3):
                pygame.draw.rect(self.screen, color, (cx - r + k * (2 * r // 3), cy - r, 2 * r // 3 - 3, r // 3))
            pygame.draw.rect(self.screen, color, (cx - r // 2, cy + r - r // 4, r, r // 4))
        elif name == "cards":
            for k, dx in enumerate((-r // 3, r // 3)):
                card = pygame.Rect(0, 0, r, int(r * 1.4))
                card.center = (cx + dx, cy + (k * 2 - 1) * r // 8)
                pygame.draw.rect(self.screen, color, card, w, border_radius=max(2, r // 6))
            pygame.draw.circle(self.screen, color, (cx + r // 3, cy + r // 8), max(2, r // 5))
        elif name == "snake":
            pts = [(cx - r, cy + r // 2), (cx - r // 2, cy - r // 3), (cx, cy + r // 3), (cx + r // 2, cy - r // 2),
                   (cx + r - 2, cy - r // 6)]
            pygame.draw.lines(self.screen, color, False, pts, max(3, size // 6))
            pygame.draw.circle(self.screen, color, pts[-1], max(3, size // 7))
        elif name == "plus":
            pygame.draw.line(self.screen, color, (cx - r, cy), (cx + r, cy), w + 1)
            pygame.draw.line(self.screen, color, (cx, cy - r), (cx, cy + r), w + 1)

    # ================================================= cards
    def build_cards(self):
        cards = []
        for key in self.systems_with_games():
            exts = self.SYSTEMS[key][1]
            for f in sorted((self.ROMS / key).iterdir()):
                if f.suffix.lower() in exts:
                    cards.append({"kind": "game", "title": f.stem, "sub": self.SYSTEMS[key][0],
                                  "tag": SYSTEM_TAGS.get(key, key.upper()), "color": SYSTEM_COLORS.get(key, (90, 90, 100)),
                                  "path": f, "system": key, "art": self.box_art(f)})
        if not cards:
            cards.append({"kind": "app", "title": "Add games", "sub": "Get free games in the Store",
                          "icon": "plus", "color": (232, 160, 0), "open": lambda: self.open_store()})
        cards += self.game_cards()
        cards += [
            {"kind": "app", "title": "Store", "sub": "Games & emulators", "icon": "store",
             "color": (24, 168, 96), "open": lambda: self.open_store()},
            {"kind": "app", "title": "Internet", "sub": "Browse the web", "icon": "internet",
             "color": (40, 132, 232), "open": lambda: self.open_app("ethanzero-browser", "Internet")},
            {"kind": "app", "title": "Bluetooth", "sub": "Headphones & speakers", "icon": "bluetooth",
             "color": (24, 72, 200), "open": lambda: self.open_bluetooth()},
            {"kind": "app", "title": "Settings", "sub": "Wi-Fi, color, updates", "icon": "settings",
             "color": (110, 116, 132), "open": lambda: self.go("settings")},
        ]
        return cards

    def systems_with_games(self):
        out = []
        for key, (_, exts, cores) in self.SYSTEMS.items():
            d = self.ROMS / key
            if d.is_dir() and self.find_core(cores) and any(f.suffix.lower() in exts for f in d.iterdir()):
                out.append(key)
        return out

    def box_art(self, rom):
        for ext in (".png", ".jpg"):
            p = rom.with_suffix(ext)
            if p.exists():
                return p
        return None

    def cards(self):
        if not hasattr(self, "_cards") or time.time() - self._cards_at > 15:
            self._cards, self._cards_at = self.build_cards(), time.time()
            self.card_sel = max(0, min(getattr(self, "card_sel", 0), len(self._cards) - 1))
            if not hasattr(self, "card_pos"):
                self.card_pos = float(self.card_sel)
        return self._cards

    def refresh_cards(self):
        self._cards_at = 0

    def move_card(self, d):
        n = len(self.cards())
        new = max(0, min(n - 1, self.card_sel + d))
        if new != self.card_sel:
            self.card_sel = new
            self.snd.play("tap")

    def open_card(self, card=None):
        card = card or self.cards()[self.card_sel]
        self.snd.play("select")
        if card["kind"] == "game":
            self.system = card["system"]
            self.return_scene = "home"
            self.launch(card["path"])
        else:
            card["open"]()

    def card_image(self, path, w, h):
        key = ("art", str(path), w, h)
        img = self._cache.get(key)
        if img is None:
            try:
                img = pygame.transform.smoothscale(pygame.image.load(str(path)).convert(), (w, h))
            except (pygame.error, OSError):
                img = False
            self._cache[key] = img
        return img or None

    def draw_card(self, center, size, card, hot):
        w, h = size
        rect = pygame.Rect(0, 0, w, h)
        rect.center = center
        base = card["color"]
        self.glossy(rect, base, 7)
        # grip ridges along the bottom, like a cartridge
        for k in range(3):
            y = rect.bottom - 7 - k * 4
            pygame.draw.line(self.screen, mix(base, BLACK, 0.35), (rect.x + 10, y), (rect.right - 11, y))
        # label sticker
        label = pygame.Rect(rect.x + 6, rect.y + 8, w - 12, int(h * 0.58))
        self.glossy(label, (246, 246, 250), 4, shadow=False)
        art = self.card_image(card["art"], label.w - 4, label.h - 4) if card.get("art") else None
        if art:
            self.screen.blit(art, label.inflate(-4, -4))
        elif card["kind"] == "app":
            side = min(label.w, label.h) - 10
            badge = pygame.Rect(0, 0, side, side)
            badge.center = label.center
            self.app_badge(badge, card["icon"], base)
        else:
            words = re.findall(r"[A-Za-z0-9]+", card["title"])
            initials = "".join(wd[0] for wd in words[:2]).upper() or "?"
            font = self.f_huge if w >= CARD_BIG[0] else self.f_big
            self.text(initials, font, base, center=(label.centerx, label.centery - 4), shadow=mix(base, WHITE, 0.6))
            tag = pygame.Rect(0, 0, 36, 12)
            tag.midbottom = (label.centerx, label.bottom - 3)
            pygame.draw.rect(self.screen, base, tag, border_radius=3)
            self.text(card["tag"], self.f_tiny, WHITE, center=tag.center)
        self.text(card["title"], self.f_tiny, WHITE, center=(rect.centerx, label.bottom + 9),
                  maxw=w - 10, shadow=mix(base, BLACK, 0.5))
        if hot and self.blink():
            pygame.draw.rect(self.screen, (255, 214, 64), rect.inflate(6, 6), 3, border_radius=9)

    # ---------------------------------------------- home scene
    def top_home(self):
        self.draw_clock_calendar()

    def buttons_home(self):
        cards = self.cards()
        out = []
        cy = self.BY + CARD_Y
        big = pygame.Rect(0, 0, *CARD_BIG)
        big.center = (160, cy)
        out.append(self.Button(big, "", lambda: self.open_card(), "invisible", sound=""))
        if self.card_sel > 0:
            out.append(self.Button((0, cy - 50, 104, 100), "", lambda: self.move_card(-1), "invisible", sound=""))
        if self.card_sel < len(cards) - 1:
            out.append(self.Button((216, cy - 50, 104, 100), "", lambda: self.move_card(1), "invisible", sound=""))
        tools = [("wifi", lambda: self.start_wifi("home")), ("bluetooth", self.open_bluetooth),
                 ("music", self.toggle_music), ("settings", lambda: self.go("settings")),
                 ("power", lambda: self.go("power"))]
        for i, (icon, act) in enumerate(tools):
            out.append(self.Button((14 + i * 60, self.BY + 198, 52, 36), icon, act, "tool"))
        return out

    def draw_home(self):
        cards = self.cards()
        # ease the carousel toward the selected card
        self.card_pos += (self.card_sel - self.card_pos) * 0.35
        if abs(self.card_sel - self.card_pos) < 0.02:
            self.card_pos = float(self.card_sel)
        # name plate
        cur = cards[self.card_sel]
        plate = pygame.Rect(6, self.BY + 4, 308, 30)
        self.glossy(plate, (238, 240, 246), 6)
        self.text(cur["title"], self.f_mid, INK, midleft=(14, plate.centery), maxw=200)
        self.text(cur["sub"], self.f_tiny, SOFT, midleft=(0, -50))
        sub_w = self.f_tiny.size(cur["sub"])[0]
        self.text(cur["sub"], self.f_tiny, SOFT, midleft=(plate.right - 8 - min(sub_w, 100), plate.centery),
                  maxw=100)
        # cards, far ones first so the middle one is on top
        cy = self.BY + CARD_Y
        order = sorted(range(len(cards)), key=lambda i: -abs(i - self.card_pos))
        for i in order:
            off = i - self.card_pos
            if abs(off) > 2.2:
                continue
            x = 160 + off * CARD_GAP
            size = CARD_BIG if abs(off) < 0.5 else CARD_SMALL
            self.draw_card((int(x), cy), size, cards[i], i == self.card_sel)
        # arrows and position dots
        for d, x in ((-1, 10), (1, 310)):
            if 0 <= self.card_sel + d < len(cards):
                pts = [(x, cy), (x - d * 8, cy - 10), (x - d * 8, cy + 10)]
                pygame.draw.polygon(self.screen, self.color, pts)
                pygame.draw.polygon(self.screen, mix(self.color, BLACK, 0.5), pts, 1)
        n = len(cards)
        if n > 1:
            width = min(240, n * 8)
            for i in range(n):
                x = 160 - width // 2 + int(i * width / max(1, n - 1)) if n > 1 else 160
                col = self.color if i == self.card_sel else (190, 194, 206)
                pygame.draw.rect(self.screen, col, (x - 2, self.BY + 188, 4, 4))

    # ---------------------------------------------- apps that open in a window
    def open_app(self, cmd, title):
        self.pause_music()
        try:
            self.app_proc = subprocess.Popen(cmd, shell=True)
        except OSError as e:
            self.toast(f"Couldn't open: {e}")
            return
        self.app_title, self.app_return = title, self.scene
        self.go("app_open")

    def top_app_open(self):
        self.draw_top_message(self.app_title, ["It's open on the screen.", "Close its window to", "come back here."],
                              big=self.app_title)

    def buttons_app_open(self):
        return self.bottom_bar([("Close it", self.close_app, "back")])

    def close_app(self):
        if getattr(self, "app_proc", None) and self.app_proc.poll() is None:
            self.app_proc.terminate()

    def poll_app(self):
        if getattr(self, "app_proc", None) and self.app_proc.poll() is not None:
            self.app_proc = None
            self.go(self.app_return if self.app_return != "app_open" else "home")

    # ---------------------------------------------- Bluetooth
    def open_bluetooth(self, scan=False):
        """Show known devices right away; only search when asked (or nothing is known).
        Searching shares the radio with a playing headset and can make it drop."""
        self.go("bluetooth")
        self.list_items = []
        self.background(lambda p: self.bt_scan(p, scan), "bluetooth")

    def bt_scan(self, progress, scan=True):
        progress("Turning on Bluetooth...")
        run(["sudo", "-n", "rfkill", "unblock", "bluetooth"], 5)
        run(["bluetoothctl", "power", "on"], 8)
        _, known = run(["bluetoothctl", "devices"], 8)
        if scan or "Device" not in known:
            progress("Looking for devices...")
            run(["bluetoothctl", "--timeout", "12", "scan", "on"], 20)
        _, out = run(["bluetoothctl", "devices"], 8)
        _, paired = run(["bluetoothctl", "devices", "Paired"], 8)
        paired_macs = set(re.findall(r"Device ([0-9A-F:]{17})", paired))
        items = []
        for mac, name in re.findall(r"Device ([0-9A-F:]{17}) (.+)", out):
            if re.fullmatch(r"[0-9A-F]{2}([-:][0-9A-F]{2}){5}", name.strip()):
                continue  # nameless devices
            _, info = run(["bluetoothctl", "info", mac], 5)
            connected = "Connected: yes" in info
            audio = "Audio Sink" in info or "audio" in info.lower() or "Headset" in info
            items.append((name.strip(), ("bt", mac, name.strip(), mac in paired_macs, connected, audio)))
        items.sort(key=lambda it: (not it[1][4], not it[1][3], not it[1][5], it[0].lower()))
        self.list_items, self.list_sel, self.list_top = items, 0, 0
        if not items:
            raise RuntimeError("Nothing found. Put your headphones in pairing mode and tap Search.")
        if not scan:
            return f"{len(items)} devices"
        return f"Found {len(items)} devices"

    def top_bluetooth(self):
        self.draw_top_message("Bluetooth", ["New headphones: turn on pairing", "mode, tap Search, then tap them.",
                                            "AirPods: hold the case button."], big="Bluetooth")

    def buttons_bluetooth(self):
        if self.busy:
            return []
        rows = self.list_buttons(self.bt_pick) if self.list_items else []
        spec = [("Back", lambda: self.go("home"), "back"),
                ("Search", lambda: self.open_bluetooth(scan=True), "select")]
        if self.list_items and self.list_items[self.list_sel][1][3]:  # selected one is paired
            spec.append(("Forget", self.bt_forget, "back"))
        return rows + self.bottom_bar(spec)

    def bt_forget(self):
        _, mac, name, *_ = self.list_items[self.list_sel][1]

        def job(progress):
            progress(f"Forgetting {name}...")
            run(["bluetoothctl", "disconnect", mac], 10)
            run(["bluetoothctl", "remove", mac], 10)
            return f"Forgot {name}. To use them again: pairing mode, Search, tap them."
        self.go("bt_result")
        self.background(job, "bt_result")

    def draw_bluetooth(self):
        if self.busy or not self.list_items:
            self.draw_result()

    @staticmethod
    def bt_is_apple(mac, name):
        """AirPods/Beats need extra care; other headphones get the plain flow."""
        _, info = run(["bluetoothctl", "info", mac], 5)
        return ("v004C" in info or "Apple" in info
                or any(w in name.lower() for w in ("airpods", "beats", "powerbeats")))

    def bt_pick(self, value):
        _, mac, name, paired, connected, _ = value

        def connected_now():
            return "Connected: yes" in run(["bluetoothctl", "info", mac], 5)[1]

        def job(progress):
            if connected:
                progress(f"Disconnecting {name}...")
                run(["bluetoothctl", "disconnect", mac], 15)
                return f"Disconnected {name}"
            apple = self.bt_is_apple(mac, name)
            if not paired:
                progress(f"Pairing with {name}...")
                code, out = run(["bluetoothctl", "--agent", "NoInputNoOutput", "pair", mac], 40)
                if code != 0 and "AlreadyExists" not in out:
                    raise RuntimeError("Pairing failed. Put it in pairing mode and try again.")
                run(["bluetoothctl", "trust", mac], 8)
                wait = 10 if apple else 2  # AirPods only open their sound link once worn
                for left in range(wait, 0, -1):
                    progress(f"Paired! Put them on now ({left})" if apple else "Paired!")
                    time.sleep(1)
            progress("Starting the sound service...")
            run(["systemctl", "--user", "start", "pipewire", "pipewire-pulse", "wireplumber"], 15)
            run(["bluetoothctl", "scan", "off"], 5)  # scanning makes connecting flaky
            if apple:
                run(["bluetoothctl", "disconnect", mac], 10)  # clear a half-dropped link
                time.sleep(1)
            last, ok = "", False
            for attempt in range(1, 4):
                progress(f"Connecting to {name} ({attempt}/3)...")
                _, last = run(["bluetoothctl", "connect", mac], 25)
                time.sleep(2)
                if not connected_now():
                    time.sleep(1 if apple else 3)
                    continue
                if apple:  # AirPods drop right away if the sound link fails
                    progress("Checking the connection holds...")
                    time.sleep(5)
                    if not connected_now():
                        continue
                ok = True
                break
            if not ok:
                if "profile-unavailable" in last or "Protocol not available" in last:
                    raise RuntimeError("The Pi's sound service isn't ready. Restart the handheld and try again.")
                if apple:
                    # a stale AirPods pairing is the usual cause: forget it so the next try pairs fresh
                    run(["bluetoothctl", "remove", mac], 10)
                    raise RuntimeError("They kept dropping, so the Pi forgot them. Put them in pairing mode, "
                                       "tap Search, then tap them again.")
                raise RuntimeError("Couldn't connect. Turn the headphones off and on, then tap them again.")
            for _ in range(12):  # wait for the headphones to appear as a speaker
                if self.route_audio_to_bluetooth(mac) or (not apple and self.route_audio_to_bluetooth()):
                    return f"Connected to {name}! Sound plays there now."
                time.sleep(1)
            return f"Connected to {name}, but sound didn't switch. Try Settings > Vol."
        self.go("bt_result")
        self.background(job, "bt_result")

    def route_audio_to_bluetooth(self, mac=None):
        """Make these headphones the speaker and move anything playing onto them."""
        want = mac.replace(":", "_") if mac else ""
        _, sinks = run(["pactl", "list", "short", "sinks"], 5)
        target = None
        for line in sinks.splitlines():
            parts = line.split()
            if len(parts) > 1 and parts[1].startswith("bluez") and want in parts[1]:
                target = parts[1]
                break
        if not target:
            return False
        run(["pactl", "set-default-sink", target], 5)
        run(["pactl", "set-sink-mute", target, "0"], 5)
        run(["pactl", "set-sink-volume", target, f"{self.s.get('volume', 70)}%"], 5)
        _, inputs = run(["pactl", "list", "short", "sink-inputs"], 5)
        for line in inputs.splitlines():
            if line.split():
                run(["pactl", "move-sink-input", line.split()[0], target], 5)
        return True

    def top_bt_result(self):
        self.top_bluetooth()

    def buttons_bt_result(self):
        if self.busy or not self.result:
            return []
        # OK goes home: going back to the list would search again, and searching
        # can knock a just-connected headset off.
        ok = self.result and self.result[0]
        return self.bottom_bar([("OK", (lambda: self.go("home")) if ok else (lambda: self.open_bluetooth(False)), "select")])

    def draw_bt_result(self):
        self.draw_result()

    # ---------------------------------------------- Store
    STORE_APPS = [
        # (package, name, description, kind)
        ("libretro-nestopia", "NES emulator", "Plays NES games", "emu"),
        ("libretro-snes9x", "Super NES emulator", "Plays Super NES games", "emu"),
        ("libretro-gambatte", "Game Boy emulator", "Plays Game Boy & Color", "emu"),
        ("libretro-mgba", "GBA emulator", "Plays Game Boy Advance", "emu"),
        ("libretro-genesisplusgx", "Genesis emulator", "Genesis & Master System", "emu"),
        ("libretro-beetle-pce-fast", "PC Engine emulator", "Plays PC Engine games", "emu"),
        ("netsurf-gtk", "Light browser", "Fast, simple web browser", "app"),
        ("chromium", "Full browser", "Big web browser (slow here)", "app"),
    ]

    def open_store(self):
        self.go("store")
        self.background(self.store_load, "store")

    def store_load(self, progress):
        progress("Opening the Store...")
        items = []
        catalog = []
        try:
            catalog = json.loads(STORE_CATALOG.read_text()).get("games", [])
        except (OSError, ValueError):
            pass
        url = (self.s.get("update_url") or "").rstrip("/")
        if url.startswith("https://"):
            try:
                with urllib.request.urlopen(url + "/store.json", timeout=10) as r:
                    catalog += json.loads(r.read().decode()).get("games", [])
            except Exception:
                pass
        seen = set()
        games = []
        for g in catalog:
            if not all(k in g for k in ("name", "system", "url", "file")) or g["system"] not in self.SYSTEMS:
                continue
            if (g["system"], g["file"]) in seen:  # same game in the built-in and server lists
                continue
            seen.add((g["system"], g["file"]))
            have = (self.ROMS / g["system"] / g["file"]).exists()
            games.append((g["name"], ("store", "game", g, have)))
        missing = [v[2] for _, v in games if not v[3]]
        if len(missing) > 1:
            items.append((f"Get all games ({len(missing)})",
                          ("store", "all", {"games": missing, "desc": f"Downloads all {len(missing)} free games"}, False)))
        items += games
        installed = self.installed_packages([p for p, *_ in self.STORE_APPS])
        for pkg, name, desc, kind in self.STORE_APPS:
            items.append((name, ("store", kind, {"pkg": pkg, "name": name, "desc": desc}, pkg in installed)))
        self.list_items, self.list_sel, self.list_top = items, 0, 0
        return "Welcome to the Store"

    @staticmethod
    def installed_packages(pkgs):
        _, out = run(["dpkg-query", "-W", "-f", "${Package} ${Status}\n"] + pkgs, 10)
        return {line.split()[0] for line in out.splitlines() if line.endswith("install ok installed")}

    def top_store(self):
        if self.list_items and not self.busy:
            _, kind, item, have = self.list_items[self.list_sel][1]
            desc = item.get("desc") or (self.SYSTEMS[item["system"]][0] + " game" if kind == "game" else "")
            what = {"game": "Free game", "emu": "Emulator", "app": "App", "all": "All games"}[kind]
            lines = [desc]
            if kind == "game" and item.get("by"):
                lines.append("by " + item["by"])
            lines += ["Installed - tap again to remove" if have else "Tap again to get it"]
            self.draw_top_message("Store", lines, big=what)
        else:
            self.draw_top_message("Store", ["Free games, emulators", "and apps."], big="Store")

    def buttons_store(self):
        if self.busy:
            return []
        rows = self.list_buttons(self.store_pick) if self.list_items else []
        return rows + self.bottom_bar([("Back", lambda: self.go("home"), "back")])

    def draw_store(self):
        if self.busy or not self.list_items:
            self.draw_result()

    def store_pick(self, value):
        _, kind, item, have = value

        def fetch(g):
            if not g["url"].startswith("https://"):
                raise RuntimeError("That download isn't secure (needs https)")
            req = urllib.request.Request(g["url"], headers={"User-Agent": "EthanZero-store"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            if g.get("sha256") and hashlib.sha256(data).hexdigest() != g["sha256"].lower():
                raise RuntimeError(f"{g['name']} was damaged. Try again.")
            dest = self.ROMS / g["system"] / g["file"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)

        def job(progress):
            if kind == "all":
                failed = []
                for n, g in enumerate(item["games"], 1):
                    progress(f"Getting {n} of {len(item['games'])}: {g['name']}")
                    try:
                        fetch(g)
                    except Exception:
                        failed.append(g["name"])
                self.refresh_cards()
                got = len(item["games"]) - len(failed)
                if failed:
                    return f"Got {got} games. {len(failed)} didn't download, try again later."
                return f"Got {got} games! They're on the home menu."
            if kind == "game":
                dest = self.ROMS / item["system"] / item["file"]
                if have:
                    dest.unlink()
                    return f"Removed {item['name']}"
                progress(f"Downloading {item['name']}...")
                fetch(item)
                self.refresh_cards()
                return f"Got {item['name']}! It's on the home menu."
            pkg = item["pkg"]
            if have:
                progress(f"Removing {item['name']}...")
                code, _ = run(["sudo", "-n", "apt-get", "remove", "-y", pkg], 600)
            else:
                progress(f"Installing {item['name']}...")
                run(["sudo", "-n", "apt-get", "update"], 300)
                code, _ = run(["sudo", "-n", "apt-get", "install", "-y", pkg], 1200)
            if code != 0:
                raise RuntimeError("That didn't work. Check the internet and try again.")
            self.refresh_cards()
            return f"{'Removed' if have else 'Installed'} {item['name']}!"
        self.go("store_result")
        self.background(job, "store_result")

    def top_store_result(self):
        self.draw_top_message("Store", ["Keep the power on."], big="Store")

    def buttons_store_result(self):
        if self.busy or not self.result:
            return []
        return self.bottom_bar([("OK", self.open_store, "select")])

    def draw_store_result(self):
        self.draw_result()

    # ---------------------------------------------- music
    SCENE_MUSIC = {
        "splash": "setup", "calibrate": "setup", "setup_welcome": "setup", "setup_color": "setup",
        "setup_update": "setup", "setup_done": "setup",
        "home": "home", "systems": "games", "roms": "games",
        "settings": "settings", "color": "settings", "power": "settings", "update": "settings",
        "updated": "settings", "sysupdate": "settings", "sysupdate_confirm": "settings",
        "store": "store", "store_result": "store",
        "bluetooth": "bluetooth", "bt_result": "bluetooth",
        "playing": None, "game_menu": None, "app_open": None,
        "doodle": "games", "bounce": "games", "memory": "games", "snake": "games",
    }

    def music_file(self, slot):
        for ext in (".ogg", ".mp3", ".wav"):
            p = MUSIC_DIR / (slot + ext)
            if p.exists():
                return p
        if slot in ("games", "bluetooth"):  # fall back to a related slot
            return self.music_file("home" if slot == "games" else "settings")
        return None

    def music_tick(self):
        if not self.snd.ok:
            return
        scene = self.scene
        if scene in ("keyboard", "wifi", "wifi_result"):
            want = getattr(self, "music_slot", None)  # keep whatever is playing
        else:
            want = self.SCENE_MUSIC.get(scene, getattr(self, "music_slot", None))
        if not self.s.get("music", True):
            want = None
        if want == getattr(self, "music_slot", "none"):
            return
        self.music_slot = want
        path = self.music_file(want) if want else None
        if path == getattr(self, "music_path", None):
            return
        self.music_path = path
        try:
            pygame.mixer.music.fadeout(400)
            if path:
                pygame.mixer.music.load(str(path))
                pygame.mixer.music.set_volume(0.55)
                pygame.mixer.music.play(-1, fade_ms=600)
        except pygame.error:
            self.music_path = None

    def pause_music(self):
        if self.snd.ok:
            pygame.mixer.music.fadeout(300)
            self.music_slot, self.music_path = None, None

    def toggle_music(self):
        self.s["music"] = not self.s.get("music", True)
        self.save()
        self.toast("Music on" if self.s["music"] else "Music off")
