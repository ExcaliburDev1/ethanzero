#!/usr/bin/env python3
"""EthanZero: a dual-screen handheld home screen for a Raspberry Pi Zero 2 W.

The PiScreen runs in portrait (320x480) and is split into two 4:3 screens:
  * top screen    (320x240) - clock, calendar, status. Games play here.
  * bottom screen (320x240) - touch screen for a stylus or finger.

GPIO buttons arrive as keys: arrows = D-pad, X = A (confirm), Z = B (back),
Enter = Start, Right Shift = Select, Q/W = L/R.
"""

import array
import calendar
import json
import math
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("SDL_TOUCH_MOUSE_EVENTS", "0")  # one tap = one event
os.environ.setdefault("SDL_MOUSE_TOUCH_EVENTS", "0")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ezupdate  # noqa: E402
import ezhome  # noqa: E402
import ezgames  # noqa: E402

W, H = 320, 480
TOP = pygame.Rect(0, 0, 320, 240)
BOT = pygame.Rect(0, 240, 320, 240)
BY = BOT.y  # y offset of the bottom screen

HOME = Path.home()
CONF_DIR = HOME / ".config/ethanzero"
SETTINGS_FILE = CONF_DIR / "settings.json"
ROMS = Path(os.environ.get("ETHANZERO_ROMS", HOME / "roms"))
RA_APPEND = CONF_DIR / "retroarch-ethanzero.cfg"
CORE_DIRS = [
    HOME / ".config/retroarch/cores",
    Path("/usr/lib/aarch64-linux-gnu/libretro"),
    Path("/usr/lib/libretro"),
]
RA_CMD_PORT = 55355
RA_PAD_PORT = 55400  # RetroArch "network RetroPad" for player 1
LABWC_RC = CONF_DIR / "labwc/rc.xml"
RESTART_CODE = 3  # ethanzero-session restarts the launcher on this exit code

SYSTEMS = {
    "nes":     ("NES",            {".nes", ".zip"},                ["nestopia_libretro.so", "fceumm_libretro.so"]),
    "snes":    ("Super NES",      {".sfc", ".smc", ".zip"},        ["snes9x_libretro.so", "snes9x2010_libretro.so"]),
    "gb":      ("Game Boy",       {".gb", ".zip"},                 ["gambatte_libretro.so", "mgba_libretro.so"]),
    "gbc":     ("Game Boy Color", {".gbc", ".zip"},                ["gambatte_libretro.so", "mgba_libretro.so"]),
    "gba":     ("Game Boy Adv.",  {".gba", ".zip"},                ["mgba_libretro.so", "gpsp_libretro.so"]),
    "genesis": ("Genesis",        {".md", ".gen", ".bin", ".zip"}, ["genesis_plus_gx_libretro.so", "picodrive_libretro.so"]),
    "sms":     ("Master System",  {".sms", ".zip"},                ["genesis_plus_gx_libretro.so", "picodrive_libretro.so"]),
    "pce":     ("PC Engine",      {".pce", ".zip"},                ["mednafen_pce_fast_libretro.so"]),
    "psx":     ("PlayStation",    {".cue", ".chd", ".pbp"},        ["pcsx_rearmed_libretro.so"]),
}

# 16 favorite colors to pick from during setup (EthanZero's own palette)
COLORS = [
    (96, 112, 128), (176, 88, 40), (240, 32, 32), (255, 120, 160),
    (255, 144, 0), (232, 208, 0), (160, 216, 0), (24, 176, 32),
    (0, 136, 72), (24, 184, 176), (64, 152, 240), (0, 72, 216),
    (24, 48, 136), (128, 56, 200), (176, 72, 216), (224, 72, 168),
]

WHITE = (255, 255, 255)
PAPER = (246, 246, 248)
GRIDLINE = (226, 228, 234)
INK = (40, 44, 52)
SOFT = (120, 126, 140)
EDGE = (200, 204, 212)
RED = (220, 60, 60)

# Official updates and Store list (public GitHub repo). Settings > Server can override it.
DEFAULT_UPDATE_URL = "https://raw.githubusercontent.com/ExcaliburDev1/ethanzero/main/release"

DEFAULTS = {"setup_done": False, "name": "", "color": 10, "update_url": "", "volume": 70,
            "rotation": 90, "touch_matrix": None}
ARROWS = (pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT)


def load_settings():
    s = dict(DEFAULTS)
    try:
        s.update(json.loads(SETTINGS_FILE.read_text()))
    except (OSError, ValueError):
        pass
    url_file = ezupdate.APP_ROOT / "update-url"
    if not s["update_url"] and url_file.exists():
        s["update_url"] = url_file.read_text().strip()
    if not s["update_url"]:
        s["update_url"] = DEFAULT_UPDATE_URL
    return s


def save_settings(s):
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(s, indent=2))


def sh(cmd, timeout=10):
    try:
        return subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True,
                              text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def find_core(names):
    for d in CORE_DIRS:
        for n in names:
            if (d / n).exists():
                return d / n
    return None


def mix(c, other, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c, other))


# ---------------------------------------------------------------- screen & touch
RC_TEMPLATE = """<?xml version="1.0"?>
<!-- Written by the EthanZero launcher. Touch calibration lives in settings.json. -->
<labwc_config>
  <core><decoration>server</decoration><gap>0</gap></core>
  <theme><cornerRadius>0</cornerRadius></theme>
  <touch deviceName="ADS7846 Touchscreen" mapToOutput="{output}" mouseEmulation="no" />
{libinput}  <windowRules>
    <windowRule identifier="*retroarch*" serverDecoration="no">
      <action name="ResizeTo" width="320" height="240" />
      <action name="MoveTo" x="0" y="0" />
      <action name="ToggleAlwaysOnTop" />
    </windowRule>
    <windowRule identifier="ethanzero" serverDecoration="no" />
    <windowRule identifier="*chromium*"><action name="Maximize" /></windowRule>
    <windowRule identifier="foot"><action name="Maximize" /></windowRule>
  </windowRules>
</labwc_config>
"""


def screen_output():
    """(name, native_w, native_h) of the handheld's screen, from wlr-randr."""
    found, name = [], None
    for line in sh("wlr-randr", 4).splitlines():
        if line and not line[0].isspace():
            name = line.split()[0]
        elif name and "current" in line and " px" in line:
            w, h = line.split()[0].split("x")
            found.append((name, int(w), int(h)))
    for item in found:
        if item[0].startswith("SPI"):
            return item
    return found[0] if found else None


def apply_rotation(rotation):
    """Turn the screen so it is tall (320x480). rotation is 90 or 270."""
    out = screen_output()
    if not out:
        return None
    name, w, h = out
    if w > h:
        transform = str(rotation)
    else:
        transform = "normal" if rotation == 90 else "180"
    sh(["wlr-randr", "--output", name, "--transform", transform], 4)
    return name


def mat_mul(a, b):
    """Compose two 2x3 affine matrices (a after b)."""
    return [a[0] * b[0] + a[1] * b[3], a[0] * b[1] + a[1] * b[4], a[0] * b[2] + a[1] * b[5] + a[2],
            a[3] * b[0] + a[4] * b[3], a[3] * b[1] + a[4] * b[4], a[3] * b[2] + a[4] * b[5] + a[5]]


def solve3(m, v):
    """Solve a 3x3 linear system (Gaussian elimination)."""
    m = [row[:] + [v[i]] for i, row in enumerate(m)]
    for c in range(3):
        piv = max(range(c, 3), key=lambda r: abs(m[r][c]))
        if abs(m[piv][c]) < 1e-9:
            raise ValueError("singular")
        m[c], m[piv] = m[piv], m[c]
        for r in range(3):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][3] / m[i][i] for i in range(3)]


def fit_affine(observed, targets):
    """Least-squares 2x3 matrix that maps observed points onto targets."""
    ata = [[0.0] * 3 for _ in range(3)]
    atx, aty = [0.0] * 3, [0.0] * 3
    for (ox, oy), (tx, ty) in zip(observed, targets):
        row = (ox, oy, 1.0)
        for i in range(3):
            for j in range(3):
                ata[i][j] += row[i] * row[j]
            atx[i] += row[i] * tx
            aty[i] += row[i] * ty
    return solve3(ata, atx) + solve3(ata, aty)


def write_labwc_rc(matrix, output="SPI-1"):
    """Write the session's labwc config and reload it. Returns True if changed."""
    libinput = ""
    if matrix:
        nums = " ".join(f"{v:.6f}" for v in matrix)
        libinput = (f'  <libinput>\n    <device category="touch">\n'
                    f'      <calibrationMatrix>{nums}</calibrationMatrix>\n    </device>\n  </libinput>\n')
    text = RC_TEMPLATE.format(output=output or "SPI-1", libinput=libinput)
    try:
        if LABWC_RC.exists() and LABWC_RC.read_text() == text:
            return False
        LABWC_RC.parent.mkdir(parents=True, exist_ok=True)
        LABWC_RC.write_text(text)
    except OSError:
        return False
    sh("labwc --reconfigure", 4)
    return True


def count_games(key):
    d = ROMS / key
    exts = SYSTEMS[key][1]
    return sum(1 for f in d.iterdir() if f.suffix.lower() in exts) if d.is_dir() else 0


# ---------------------------------------------------------------- sounds
SOUND_DIR = HOME / "sounds"
SOUND_NAMES = ["boot", "tap", "select", "back", "error", "key", "launch"]


class Sounds:
    """Retro chimes made in code, in an early-2000s handheld style.

    Drop your own files in ~/sounds/ to replace any of them:
    boot, tap, select, back, error, key, launch (.wav or .ogg).
    """

    RATE = 22050

    def __init__(self):
        self.ok = False
        self.sounds = {}
        try:
            pygame.mixer.init(self.RATE, -16, 1, 512)
        except pygame.error:
            return
        self.ok = True
        # The sound system may pick its own rate/channels (often 48000 Hz stereo).
        # Build the chimes for what it actually chose, or they play fast and squeaky.
        self.rate, _, self.channels = pygame.mixer.get_init()
        n = lambda name: 440 * 2 ** ((name - 69) / 12)  # noqa: E731  MIDI note -> Hz
        built = {
            "tap": self.synth([(n(96), 0.035)], 0.22, duty=0.25, echo=False),
            "key": self.synth([(n(100), 0.018)], 0.16, duty=0.5, echo=False),
            "select": self.synth([(n(88), 0.06), (n(95), 0.12)], 0.26),
            "back": self.synth([(n(91), 0.06), (n(84), 0.12)], 0.26),
            "error": self.synth([(n(50), 0.08), (0, 0.03), (n(50), 0.14)], 0.22, duty=0.5, echo=False),
            "launch": self.synth([(n(79), 0.05), (n(84), 0.05), (n(88), 0.05), (n(91), 0.05), (n(96), 0.25)], 0.24),
            "boot": self.synth([(n(72), 0.09), (n(76), 0.09), (n(79), 0.09), (n(84), 0.09),
                                (n(88), 0.12), (n(91), 0.5)], 0.24, chord=[n(84), n(88)]),
        }
        for name in SOUND_NAMES:
            self.sounds[name] = self.load_custom(name) or built[name]

    @staticmethod
    def load_custom(name):
        for ext in (".wav", ".ogg", ".mp3"):
            f = SOUND_DIR / (name + ext)
            if f.exists():
                try:
                    return pygame.mixer.Sound(str(f))
                except pygame.error:
                    pass
        return None

    def synth(self, notes, vol, duty=0.25, echo=True, chord=None):
        """Pulse + sine 'chip bell' notes with a fast decay and a soft echo."""
        rate = self.rate
        out = []
        for i, (freq, dur) in enumerate(notes):
            last = i == len(notes) - 1
            n_samp = int(rate * dur)
            tail = int(rate * (0.25 if last else 0.0))
            freqs = [freq] + (chord if (chord and last) else [])
            for k in range(n_samp + tail):
                t = k / rate
                env = min(1.0, k / 40) * math.exp(-t * (9 if last else 30))
                v = 0.0
                for f in freqs:
                    if not f:
                        continue
                    phase = (f * t) % 1.0
                    v += (0.55 if phase < duty else -0.55) * 0.5 + math.sin(2 * math.pi * f * t) * 0.6
                v /= len(freqs)
                out.append(v * env)
        if echo:
            d = int(rate * 0.075)
            out += [0.0] * d * 2
            for k in range(len(out) - 1, d - 1, -1):
                out[k] += out[k - d] * 0.35
        mono = [int(max(-1.0, min(1.0, v * vol)) * 32767) for v in out]
        if self.channels > 1:
            buf = array.array("h", (v for v in mono for _ in range(self.channels)))
        else:
            buf = array.array("h", mono)
        return pygame.mixer.Sound(buffer=buf.tobytes())

    def play(self, name):
        if self.ok and name in self.sounds:
            self.sounds[name].play()


# ---------------------------------------------------------------- look
FONT_FILE = Path(__file__).resolve().parent / "fonts/DotGothic16.ttf"
BLACK = (0, 0, 0)


def load_font(size):
    """Pixel font (DotGothic16, SIL Open Font License), or the default if missing."""
    try:
        return pygame.font.Font(str(FONT_FILE), size)
    except (OSError, pygame.error):
        return pygame.font.Font(None, int(size * 1.4))


# ---------------------------------------------------------------- ui pieces
class Button:
    """kind: tile (big panel), bar (command bar), row (list item), key,
    swatch (color), invisible (whole-screen tap target)."""

    def __init__(self, rect, label, action, kind="tile", sub="", color=None, sound="select"):
        self.rect = pygame.Rect(rect)
        self.label, self.action, self.kind = label, action, kind
        self.sub, self.color, self.sound = sub, color, sound


KEY_ROWS = ["1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm,.-"]
KEY_ROWS_SHIFT = ["!@#$%^&*()", "QWERTYUIOP", "ASDFGHJKL\"", "ZXCVBNM?_/"]


class App(ezhome.HomeMixin, ezgames.GamesMixin):
    SYSTEMS, ROMS, BY, Button = SYSTEMS, ROMS, BY, Button
    find_core = staticmethod(find_core)

    def __init__(self):
        self.s = load_settings()
        self.output = apply_rotation(self.s["rotation"])
        write_labwc_rc(self.s["touch_matrix"], self.output)
        pygame.init()
        windowed = bool(os.environ.get("ETHANZERO_WINDOWED"))
        self.screen = pygame.display.set_mode((W, H), 0 if windowed else pygame.FULLSCREEN)
        pygame.display.set_caption("EthanZero")
        pygame.mouse.set_visible(windowed)
        self.f_huge = load_font(32)
        self.f_big = load_font(24)
        self.f_mid = load_font(16)
        self.f_small = load_font(16)
        self.f_tiny = load_font(12)
        self._cache = {}
        self.snd = Sounds()
        self.clock = pygame.time.Clock()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sel = 0                        # highlighted button (D-pad navigation)
        self.list_items, self.list_sel, self.list_top = [], 0, 0
        self.list_pick = None
        self.system = None
        self.proc, self.playing = None, ""
        self.toast_text, self.toast_until = "", 0
        self.busy = ""                      # text shown while a background job runs
        self.result = None                  # (ok, text) from the last background job
        self.kb = None                      # on-screen keyboard state
        self.wifi_target = None
        self.manifest = None
        self.after_wifi = "home"
        self.after_update = "home"
        self.status = {"ssid": "", "ip": "", "at": 0}
        self._games = (0, 0)
        self.pad_down = set()       # on-screen gamepad buttons held
        self.calib_points = []
        self.calib_next = "setup_welcome"
        self.scene = "splash"
        self.last_input = time.time()
        self.auto_update_pending = None
        threading.Thread(target=self.auto_update_loop, daemon=True).start()
        signal.signal(signal.SIGTERM, self.on_shutdown)
        self.snd.play("boot")

    # ------------------------------------------------ helpers
    @property
    def color(self):
        return COLORS[self.s["color"] % len(COLORS)]

    def go(self, scene):
        if scene == "setup_name":
            self.open_keyboard("What's your name?", self.s["name"], self.setup_name_done,
                               back="setup_color", maxlen=12)
            return
        self.scene, self.sel = scene, 0

    def toast(self, text, secs=2.0):
        self.toast_text, self.toast_until = text, time.time() + secs

    def ra(self, cmd):
        self.sock.sendto(cmd.encode(), ("127.0.0.1", RA_CMD_PORT))

    def run_app(self, cmd, title="App"):
        self.open_app(cmd, title)

    def save(self):
        save_settings(self.s)

    def background(self, job, then):
        """Run job(progress) in a thread, then show scene `then` with the result."""
        def worker():
            try:
                text = job(lambda t: setattr(self, "busy", t))
                self.result = (True, text or "Done")
            except Exception as e:  # shown to the user
                self.result = (False, str(e))
            self.busy = ""
            self.go(then)
        self.busy = "Please wait..."
        self.result = None
        threading.Thread(target=worker, daemon=True).start()

    def refresh_status(self):
        if time.time() - self.status["at"] < 15:
            return
        ssid = sh("iwgetid -r", 2) or sh("nmcli -t -f active,ssid dev wifi | grep '^yes' | cut -d: -f2", 3)
        ips = sh("hostname -I", 2).split()
        self.status = {"ssid": ssid, "ip": ips[0] if ips else "", "at": time.time()}

    def set_volume(self, delta):
        v = max(0, min(100, self.s["volume"] + delta))
        self.s["volume"] = v
        save_settings(self.s)
        sh(f"wpctl set-volume @DEFAULT_AUDIO_SINK@ {v / 100:.2f} || amixer -q set Master {v}%", 3)
        self.toast(f"Volume {v}%")

    # ------------------------------------------------ drawing helpers
    # Early-2000s handheld look: pixel font, glossy gradient panels with chunky
    # outlines, striped backgrounds. Surfaces are cached so a Zero 2 W keeps up.
    def text(self, s, font, color, center=None, topleft=None, midleft=None, maxw=None, shadow=None):
        s = str(s)
        if maxw and font.size(s)[0] > maxw:
            while font.size(s + "..")[0] > maxw and len(s) > 1:
                s = s[:-1]
            s += ".."
        img = font.render(s, False, color)
        r = img.get_rect()
        if center:
            r.center = center
        elif midleft:
            r.midleft = midleft
        else:
            r.topleft = topleft
        if shadow:
            sh_img = font.render(s, False, shadow)
            self.screen.blit(sh_img, r.move(1, 1))
            if font.get_height() > 20:
                self.screen.blit(sh_img, r.move(2, 2))
        self.screen.blit(img, r)
        return r

    def gradient(self, w, h, top, bottom, radius=0, gloss=True):
        key = ("g", w, h, top, bottom, radius, gloss)
        surf = self._cache.get(key)
        if surf is None:
            surf = pygame.Surface((w, h), pygame.SRCALPHA)
            for y in range(h):
                pygame.draw.line(surf, mix(top, bottom, y / max(1, h - 1)), (0, y), (w - 1, y))
            if gloss and h > 6:
                shine = pygame.Surface((w, h // 2), pygame.SRCALPHA)
                shine.fill((255, 255, 255, 70))
                surf.blit(shine, (0, 0))
            if radius:
                mask = pygame.Surface((w, h), pygame.SRCALPHA)
                pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, w, h), border_radius=radius)
                surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            self._cache[key] = surf
        return surf

    def glossy(self, rect, base, radius=6, outline=None, shadow=True, gloss=True):
        rect = pygame.Rect(rect)
        if shadow:
            pygame.draw.rect(self.screen, (150, 154, 168), rect.move(2, 2), border_radius=radius)
        top, bottom = mix(base, WHITE, 0.55), mix(base, BLACK, 0.12)
        self.screen.blit(self.gradient(rect.w, rect.h, top, bottom, radius, gloss), rect)
        if rect.w > 2 * radius + 4:
            pygame.draw.line(self.screen, WHITE, (rect.x + radius, rect.y + 2), (rect.right - radius - 1, rect.y + 2))
        pygame.draw.rect(self.screen, outline or mix(base, BLACK, 0.5), rect, 2, border_radius=radius)

    def paper(self, area):
        key = ("paper", area.w, area.h, self.color)
        surf = self._cache.get(key)
        if surf is None:
            surf = pygame.Surface(area.size)
            top, bottom = mix(self.color, WHITE, 0.9), mix(self.color, WHITE, 0.74)
            for y in range(area.h):
                c = mix(top, bottom, y / area.h)
                if y % 4 < 2:
                    c = mix(c, WHITE, 0.35)
                pygame.draw.line(surf, c, (0, y), (area.w - 1, y))
            self._cache[key] = surf
        self.screen.blit(surf, area)

    def panel(self, rect, fill=WHITE, edge=None, radius=6, shadow=True):
        self.glossy(rect, fill, radius, edge, shadow, gloss=False)

    def top_bar(self, title=""):
        self.glossy((0, 0, 320, 24), self.color, 0, mix(self.color, BLACK, 0.5), shadow=False)
        dark = mix(self.color, BLACK, 0.55)
        self.text(title or self.s["name"] or "EthanZero", self.f_small, WHITE, midleft=(8, 12), maxw=180, shadow=dark)
        self.refresh_status()
        right = time.strftime("%-I:%M")
        tw = self.f_small.size(right)[0]
        self.text(right, self.f_small, WHITE, midleft=(312 - tw, 12), shadow=dark)
        for k in range(4):  # signal bars
            on = bool(self.status["ssid"])
            r = pygame.Rect(312 - tw - 26 + k * 5, 18 - (k + 1) * 3, 4, (k + 1) * 3 + 1)
            pygame.draw.rect(self.screen, WHITE if on else mix(self.color, WHITE, 0.4), r)
            pygame.draw.rect(self.screen, dark, r, 1)

    def check_mark(self, center, ok):
        cx, cy = center
        base = self.color if ok else RED
        self.glossy((cx - 24, cy - 24, 48, 48), base, 24)
        if ok:
            pygame.draw.lines(self.screen, WHITE, False, [(cx - 11, cy), (cx - 3, cy + 9), (cx + 12, cy - 9)], 5)
        else:
            pygame.draw.line(self.screen, WHITE, (cx, cy - 12), (cx, cy + 4), 5)
            pygame.draw.rect(self.screen, WHITE, (cx - 2, cy + 8, 5, 5))

    def icon_sharp(self, name, center, size, color):
        """Draw an icon 4x larger off-screen, then smooth-scale it down (anti-aliased)."""
        key = ("icon", name, size, color)
        img = self._cache.get(key)
        if img is None:
            big = size * 4
            surf = pygame.Surface((big + 8, big + 8), pygame.SRCALPHA)
            real, self.screen = self.screen, surf
            try:
                ezhome.HomeMixin.icon(self, name, (big // 2 + 4, big // 2 + 4), big, color)
            finally:
                self.screen = real
            img = pygame.transform.smoothscale(surf, (size + 2, size + 2))
            self._cache[key] = img
        self.screen.blit(img, img.get_rect(center=center))

    def app_badge(self, rect, name, base):
        """A glossy app icon: colored rounded square, white symbol, soft shine."""
        rect = pygame.Rect(rect)
        self.glossy(rect, base, max(4, rect.w // 5))
        self.icon_sharp(name, (rect.centerx + 1, rect.centery + 1), int(rect.w * 0.6), mix(base, BLACK, 0.45))
        self.icon_sharp(name, rect.center, int(rect.w * 0.6), WHITE)

    def blink(self):
        return int(time.time() * 2) % 2 == 0

    def draw_buttons(self, buttons):
        silver = (234, 236, 242)
        for i, b in enumerate(buttons):
            hot = i == self.sel
            if b.kind in ("row", "invisible"):
                continue
            if b.kind == "bar":
                base = self.color if hot else silver
                self.glossy(b.rect, base, 8)
                self.text(b.label, self.f_mid, WHITE if hot else INK, center=b.rect.center,
                          shadow=mix(base, BLACK, 0.55) if hot else None)
            elif b.kind == "tool":
                base = mix(self.color, WHITE, 0.45) if hot else silver
                self.glossy(b.rect, base, 8)
                self.icon_sharp(b.label, b.rect.center, 22, mix(self.color, BLACK, 0.3))
            elif b.kind == "swatch":
                self.glossy(b.rect, b.color, 4)
                if b.sub == "chosen" or (hot and self.blink()):
                    pygame.draw.rect(self.screen, INK, b.rect.inflate(8, 8), 3, border_radius=6)
            elif b.kind == "key":
                base = mix(self.color, WHITE, 0.5) if hot else silver
                self.glossy(b.rect, base, 3, shadow=False)
                self.text(b.label, self.f_mid if len(b.label) == 1 else self.f_tiny, INK, center=b.rect.center)
            else:  # big tile: silver panel with a glossy colored badge
                accent = b.color or self.color
                base = mix(accent, WHITE, 0.62) if hot else silver
                self.glossy(b.rect, base, 6, mix(accent, BLACK, 0.35) if hot else None)
                badge = pygame.Rect(b.rect.x + 7, b.rect.centery - 8, 16, 16)
                self.glossy(badge, accent, 3, shadow=False)
                tx = badge.right + 7
                if b.sub:
                    self.text(b.label, self.f_mid, INK, midleft=(tx, b.rect.centery - 8), maxw=b.rect.right - tx - 4)
                    self.text(b.sub, self.f_tiny, SOFT, midleft=(tx, b.rect.centery + 10), maxw=b.rect.right - tx - 4)
                else:
                    self.text(b.label, self.f_mid, INK, midleft=(tx, b.rect.centery), maxw=b.rect.right - tx - 4)
                if hot and self.blink():
                    pygame.draw.rect(self.screen, mix(accent, BLACK, 0.2), b.rect.inflate(4, 4), 2, border_radius=8)

    def bottom_bar(self, spec):
        """Up to 3 command buttons across the bottom edge, e.g. Back / Next."""
        out, n = [], len(spec)
        w = (312 - (n - 1) * 6) // n
        for i, (label, action, sound) in enumerate(spec):
            out.append(Button((4 + i * (w + 6), BY + 204, w, 32), label, action, "bar", sound=sound))
        return out

    def draw_top_message(self, title, lines=(), big=None):
        self.paper(TOP)
        self.top_bar(title)
        y = 70
        if big:
            self.text(big, self.f_huge, self.color, center=(160, 82), shadow=mix(self.color, BLACK, 0.55))
            y = 130
        for line in lines:
            self.text(line, self.f_mid, INK, center=(160, y), maxw=300)
            y += 26

    def draw_result(self):
        if self.busy:
            dots = "." * (int(time.time() * 3) % 4)
            self.text(self.busy.rstrip(".") + dots, self.f_mid, INK, center=(160, BY + 80))
            for i in range(8):
                a = math.radians(i * 45 + time.time() * 360)
                pygame.draw.circle(self.screen, mix(self.color, WHITE, i / 9),
                                   (160 + math.cos(a) * 16, BY + 130 + math.sin(a) * 16), 4)
        elif self.result:
            ok, msg = self.result
            self.check_mark((160, BY + 50), ok)
            line, y = "", BY + 100
            for w in msg.split() + [None]:
                if w and self.f_mid.size((line + " " + w).strip())[0] < 290:
                    line = (line + " " + w).strip()
                    continue
                self.text(line, self.f_mid, INK, center=(160, y))
                line, y = w or "", y + 26

    # ================================================ scenes
    # top_<scene>() draws the top screen, buttons_<scene>() returns the bottom
    # screen's buttons, draw_<scene>() (optional) draws extra bottom content.

    # splash ----------------------------------------
    def top_splash(self):
        self.paper(TOP)
        self.text("EthanZero", self.f_huge, self.color, center=(160, 105), shadow=mix(self.color, BLACK, 0.55))
        self.text("handheld", self.f_mid, SOFT, center=(160, 140))
        pulse = (math.sin(time.time() * 2) + 1) / 2
        pygame.draw.line(self.screen, mix(self.color, WHITE, pulse * 0.6), (70, 160), (250, 160), 2)

    def buttons_splash(self):
        nxt = "home" if self.s["setup_done"] else "setup_welcome"
        if not self.s["touch_matrix"] and not self.s.get("touch_skipped"):
            return [Button((0, 0, W, H), "", lambda: self.start_calibration(nxt), "invisible")]
        return [Button((0, 0, W, H), "", lambda: self.go(nxt), "invisible")]

    # touch calibration -----------------------------
    CALIB_TARGETS = [(0.12, 0.08), (0.88, 0.08), (0.88, 0.92), (0.12, 0.92)]

    def start_calibration(self, then):
        self.calib_points, self.calib_next = [], then
        self.go("calibrate")

    def calib_tap(self, norm):
        """A real touch (not a VNC click) during calibration, in 0..1 window coords."""
        self.snd.play("key")
        self.calib_points.append(norm)
        if len(self.calib_points) < len(self.CALIB_TARGETS):
            return
        try:
            fix = fit_affine(self.calib_points, self.CALIB_TARGETS)
            if abs(fix[0] * fix[4] - fix[1] * fix[3]) < 0.05:
                raise ValueError("taps too close together")
        except ValueError:
            self.snd.play("error")
            self.toast("Let's try that again")
            self.calib_points = []
            return
        old = self.s["touch_matrix"] or [1, 0, 0, 0, 1, 0]
        self.s["touch_matrix"] = [round(v, 6) for v in mat_mul(fix, old)]
        self.s["touch_skipped"] = False
        save_settings(self.s)
        write_labwc_rc(self.s["touch_matrix"], self.output)
        self.snd.play("select")
        self.toast("Touch screen ready!")
        self.go(self.calib_next)

    def top_calibrate(self):
        self.paper(TOP)
        self.top_bar("Touch screen")
        self.draw_calib_target()
        self.text("Tap the center of each", self.f_mid, INK, center=(160, 100))
        self.text("target as it appears.", self.f_mid, INK, center=(160, 126))
        self.text(f"{len(self.calib_points) + 1} of {len(self.CALIB_TARGETS)}", self.f_small, SOFT, center=(160, 156))

    def buttons_calibrate(self):
        # Only shown to the mouse (VNC); real touches go to calib_tap instead
        return [Button((110, BY + 100, 100, 32), "Skip", self.skip_calibration, "bar", sound="back")]

    def draw_calibrate(self):
        self.draw_calib_target()

    def draw_calib_target(self):
        i = min(len(self.calib_points), len(self.CALIB_TARGETS) - 1)
        tx, ty = self.CALIB_TARGETS[i]
        cx, cy = int(tx * W), int(ty * H)
        pygame.draw.circle(self.screen, self.color, (cx, cy), 14, 3)
        pygame.draw.line(self.screen, INK, (cx - 20, cy), (cx + 20, cy), 2)
        pygame.draw.line(self.screen, INK, (cx, cy - 20), (cx, cy + 20), 2)

    def skip_calibration(self):
        self.s["touch_skipped"] = True
        save_settings(self.s)
        self.go(self.calib_next)

    def flip_screen(self):
        """Turn the picture upside down (and the touch mapping with it)."""
        self.s["rotation"] = 270 if self.s["rotation"] == 90 else 90
        flip = [-1, 0, 1, 0, -1, 1]
        self.s["touch_matrix"] = [round(v, 6) for v in mat_mul(flip, self.s["touch_matrix"] or [1, 0, 0, 0, 1, 0])]
        save_settings(self.s)
        self.output = apply_rotation(self.s["rotation"])
        write_labwc_rc(self.s["touch_matrix"], self.output)
        self.toast("Screen flipped")

    def draw_splash(self):
        g = int(110 + 80 * math.sin(time.time() * 3))
        self.text("Touch the screen", self.f_big, (g // 2, g // 2, g // 2 + 10), center=(160, BY + 110))
        self.text(f"v{ezupdate.current_version()}", self.f_tiny, SOFT, center=(160, BY + 222))

    # setup wizard ----------------------------------
    SETUP_STEPS = ["setup_welcome", "setup_color", "setup_name", "wifi", "setup_update", "setup_done"]

    def setup_dots(self, current):
        steps = self.SETUP_STEPS
        idx = steps.index(current)
        for i in range(len(steps)):
            x = 160 - (len(steps) - 1) * 9 + i * 18
            self.glossy((x - 5, 221, 10, 10), self.color if i <= idx else (200, 204, 214), 2, shadow=False)

    def top_setup_welcome(self):
        self.draw_top_message("System setup", ["Welcome to EthanZero!", "Let's get your handheld", "ready to play."], big="Hello!")
        self.setup_dots("setup_welcome")

    def buttons_setup_welcome(self):
        return self.bottom_bar([("Start setup", lambda: self.go("setup_color"), "select")])

    def draw_setup_welcome(self):
        self.text("Tap with your stylus or finger,", self.f_mid, INK, center=(160, BY + 70))
        self.text("or use the D-pad and A / B.", self.f_mid, INK, center=(160, BY + 100))

    def top_setup_color(self):
        self.draw_top_message("System setup", ["Pick your favorite color."], big="Color")
        pygame.draw.rect(self.screen, self.color, pygame.Rect(110, 168, 100, 24), border_radius=12)
        self.setup_dots("setup_color")

    def buttons_setup_color(self, done="setup_name", back="setup_welcome"):
        out = []
        for i, c in enumerate(COLORS):
            x, y = 48 + (i % 4) * 58, BY + 14 + (i // 4) * 46
            out.append(Button((x, y, 48, 36), "", (lambda i=i: self.pick_color(i)), "swatch",
                              sub="chosen" if i == self.s["color"] else "", color=c, sound="tap"))
        return out + self.bottom_bar([("Back", lambda: self.go(back), "back"), ("OK", lambda: self.go(done), "select")])

    def pick_color(self, i):
        self.s["color"] = i
        save_settings(self.s)

    def setup_name_done(self, name):
        self.s["name"] = name.strip()[:12]
        save_settings(self.s)
        self.start_wifi("setup_update")

    def top_setup_update(self):
        self.draw_top_message("System setup", ["Check for the newest", "version of EthanZero?"], big="Update")
        self.setup_dots("setup_update")

    def buttons_setup_update(self):
        return self.bottom_bar([("Skip", lambda: self.go("setup_done"), "back"),
                                ("Check now", lambda: self.start_update_check("setup_done"), "select")])

    def top_setup_done(self):
        self.draw_top_message("System setup", [f"You're all set, {self.s['name'] or 'friend'}!", "Have fun!"], big="Done!")
        self.setup_dots("setup_done")

    def buttons_setup_done(self):
        return self.bottom_bar([("Let's play!", self.finish_setup, "select")])

    def finish_setup(self):
        self.s["setup_done"] = True
        save_settings(self.s)
        self.go("home")

    # Wi-Fi -----------------------------------------
    def in_setup(self):
        return self.after_wifi == "setup_update"

    def start_wifi(self, after):
        self.after_wifi = after
        self.list_items = []
        self.go("wifi")
        self.background(self.scan_wifi, "wifi")

    def scan_wifi(self, progress):
        progress("Looking for networks...")
        out = sh(["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "yes"], 25)
        best = {}
        for line in out.splitlines():
            parts = line.replace("\\:", "\x00").split(":")
            if len(parts) < 3 or not parts[0]:
                continue
            ssid = parts[0].replace("\x00", ":")
            signal = int(parts[1] or 0)
            secure = parts[2] not in ("", "--")
            if ssid not in best or signal > best[ssid][0]:
                best[ssid] = (signal, secure)
        nets = sorted(((s, v[0], v[1]) for s, v in best.items()), key=lambda n: -n[1])
        self.list_items = [(n[0], n) for n in nets]
        self.list_sel = self.list_top = 0
        if not nets:
            raise RuntimeError("No networks found. Tap Search to try again.")
        return f"Found {len(nets)} networks"

    def top_wifi(self):
        self.refresh_status()
        now = self.status["ssid"]
        self.draw_top_message("System setup" if self.in_setup() else "Wi-Fi",
                              [f"Connected to {now}" if now else "Not connected yet",
                               "Tap a network, then tap it again."], big="Wi-Fi")
        if self.in_setup():
            self.setup_dots("wifi")

    def buttons_wifi(self):
        if self.busy:
            return []
        back = (lambda: self.go("setup_name")) if self.in_setup() else (lambda: self.go(self.after_wifi))
        last = ("Skip" if self.in_setup() and not self.status["ssid"] else "Next" if self.in_setup() else "Done")
        rows = self.list_buttons(self.pick_network) if self.list_items else []
        return rows + self.bottom_bar([("Back", back, "back"),
                                       ("Search", lambda: self.start_wifi(self.after_wifi), "select"),
                                       (last, lambda: self.go(self.after_wifi), "select")])

    def draw_wifi(self):
        if self.busy or not self.list_items:
            self.draw_result()

    def pick_network(self, net):
        self.wifi_target = net
        ssid, _, secure = net
        if not secure or ssid in self.known_networks():
            self.connect_wifi("")
        else:
            self.open_keyboard(f"Password for {ssid}", "", self.connect_wifi, secret=True, back="wifi")

    @staticmethod
    def known_networks():
        return sh(["nmcli", "-t", "-f", "NAME", "connection", "show"], 5).splitlines()

    def connect_wifi(self, password):
        ssid = self.wifi_target[0]

        def job(progress):
            progress(f"Connecting to {ssid}...")
            if not password and ssid in self.known_networks():
                cmd = ["nmcli", "connection", "up", "id", ssid]
            else:
                cmd = ["nmcli", "dev", "wifi", "connect", ssid] + (["password", password] if password else [])
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if r.returncode != 0:  # some setups need root for new connections
                r = subprocess.run(["sudo", "-n"] + cmd, capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                raise RuntimeError("Couldn't connect. Check the password and try again.")
            self.status["at"] = 0
            return f"Connected to {ssid}!"
        self.go("wifi_result")
        self.background(job, "wifi_result")

    def top_wifi_result(self):
        self.top_wifi()

    def buttons_wifi_result(self):
        if self.busy or not self.result:
            return []
        if self.result[0]:
            return self.bottom_bar([("OK", lambda: self.go(self.after_wifi), "select")])
        return self.bottom_bar([("Back", lambda: self.go("wifi"), "back"),
                                ("Try again", lambda: self.pick_network(self.wifi_target), "select")])

    def draw_wifi_result(self):
        self.draw_result()

    # updates ---------------------------------------
    def start_update_check(self, after):
        self.after_update = after
        self.manifest = None

        def job(progress):
            if not self.s["update_url"]:
                raise RuntimeError("No update server yet. Add one in Settings > Server.")
            progress("Checking for updates...")
            manifest, newer = ezupdate.check(self.s["update_url"])
            self.manifest = manifest if newer else None
            return f"Version {manifest['version']} is ready!" if newer else "You have the newest version."
        self.go("update")
        self.background(job, "update")

    def top_update(self):
        lines = [f"You have version {ezupdate.current_version()}"]
        if self.manifest and self.manifest.get("notes"):
            lines.append(self.manifest["notes"])
        self.draw_top_message("System update", lines, big="Update")
        if self.after_update == "setup_done":
            self.setup_dots("setup_update")

    def buttons_update(self):
        if self.busy or not self.result:
            return []
        if self.manifest:
            return self.bottom_bar([("Later", lambda: self.go(self.after_update), "back"),
                                    ("Update now", self.install_update, "select")])
        return self.bottom_bar([("OK", lambda: self.go(self.after_update), "select")])

    def draw_update(self):
        self.draw_result()

    def install_update(self):
        manifest, self.manifest = self.manifest, None
        self.go("updated")
        self.background(lambda p: f"Updated to {ezupdate.install(manifest, p)}!", "updated")

    def top_updated(self):
        self.draw_top_message("System update", ["Keep the power on", "while it updates."], big="Update")

    def buttons_updated(self):
        if self.busy or not self.result:
            return []
        if self.result[0]:
            return self.bottom_bar([("Restart", self.restart, "select")])
        return self.bottom_bar([("OK", lambda: self.go(self.after_update), "back")])

    def draw_updated(self):
        self.draw_result()

    # automatic updates ------------------------------
    def auto_update_loop(self):
        """Every 6 hours (first check 1 minute after start): if the update server
        has a newer version, download and install it quietly. The launcher then
        restarts by itself the next time you're on the home menu."""
        time.sleep(60)
        while True:
            url = self.s.get("update_url")
            if url and self.s.get("auto_update", True) and not self.auto_update_pending:
                try:
                    manifest, newer = ezupdate.check(url)
                    if newer:
                        self.auto_update_pending = ezupdate.install(manifest)
                except Exception:
                    pass  # offline or server down: try again later
            time.sleep(6 * 3600)

    def maybe_finish_auto_update(self):
        if (self.auto_update_pending and self.scene == "home" and not self.busy
                and not self.proc and time.time() - self.last_input > 3):
            version, self.auto_update_pending = self.auto_update_pending, None
            self.toast(f"Updated to {version}! Restarting...", 3)
            self.draw()
            pygame.display.flip()
            time.sleep(2.5)
            self.restart()

    def restart(self):
        save_settings(self.s)
        pygame.quit()
        sys.exit(RESTART_CODE)

    def start_system_update(self):
        """Pi OS tile: show progress if an update is running, otherwise ask first."""
        st = getattr(self, "sysupd", None)
        self.go("sysupdate" if st and (st.get("running") or st.get("result")) else "sysupdate_confirm")

    def top_sysupdate_confirm(self):
        self.draw_top_message("System update", ["Update Raspberry Pi OS?", "Takes 10-30 minutes.",
                                                "Keep the power on."], big="Update")

    def buttons_sysupdate_confirm(self):
        return self.bottom_bar([("Not now", lambda: self.go("settings"), "back"),
                                ("Update", self.run_system_update, "select")])

    def run_system_update(self):
        st = self.sysupd = {"running": True, "text": "Starting...", "pct": 0, "can_cancel": True}

        def worker():
            try:
                st["result"] = (True, ezupdate.system_update(st))
            except Exception as e:  # shown to the user
                st["result"] = (False, str(e))
            st["running"] = False
        threading.Thread(target=worker, daemon=True).start()
        self.go("sysupdate")

    def cancel_system_update(self):
        st = self.sysupd
        if st.get("can_cancel") and st.get("proc") and st["proc"].poll() is None:
            st["cancelled"] = True
            st["text"] = "Cancelling..."
            subprocess.run(["sudo", "-n", "pkill", "-TERM", "-x", "apt-get"], capture_output=True)
            st["proc"].terminate()

    def top_sysupdate(self):
        self.draw_top_message("System update", ["Raspberry Pi OS updates.", "Keep the power on."], big="Update")

    def buttons_sysupdate(self):
        st = self.sysupd
        if st.get("running"):
            spec = [("Hide", lambda: self.go("settings"), "back")]
            if st.get("can_cancel") and not st.get("cancelled"):
                spec.append(("Cancel", self.cancel_system_update, "select"))
            return self.bottom_bar(spec)
        return self.bottom_bar([("OK", self.finish_system_update, "select")])

    def finish_system_update(self):
        self.sysupd = None
        self.go("settings")

    def draw_sysupdate(self):
        st = self.sysupd
        if st.get("running"):
            self.text(st["text"], self.f_mid, INK, center=(160, BY + 50), maxw=300)
            bar = pygame.Rect(30, BY + 80, 260, 22)
            self.glossy(bar, (220, 222, 230), 6, shadow=False, gloss=False)
            fill = int((bar.w - 4) * max(0.03, min(1.0, st["pct"] / 100)))
            self.glossy((bar.x + 2, bar.y + 2, fill, bar.h - 4), self.color, 5, shadow=False)
            self.text(f"{int(st['pct'])}%", self.f_mid, INK, center=(160, BY + 122))
            note = ("You can cancel now. Nothing has changed yet." if st.get("can_cancel")
                    else "Installing. This part can't be stopped.")
            self.text(note, self.f_tiny, SOFT, center=(160, BY + 150))
            self.text("Hide keeps it going in the background.", self.f_tiny, SOFT, center=(160, BY + 168))
        else:
            self.result = st.get("result")
            self.draw_result()

    # keyboard --------------------------------------
    def open_keyboard(self, title, text, on_done, secret=False, back="home", maxlen=63):
        self.kb = {"title": title, "text": text, "done": on_done, "secret": secret,
                   "shift": False, "back": back, "maxlen": maxlen}
        self.scene, self.sel = "keyboard", 0

    def top_keyboard(self):
        kb = self.kb
        in_setup = kb["back"] == "setup_color"
        self.draw_top_message("System setup" if in_setup else "Keyboard", [kb["title"]])
        box = pygame.Rect(16, 110, 288, 46)
        self.panel(box, WHITE, self.color)
        cursor = "_" if int(time.time() * 2) % 2 else " "
        if kb["secret"]:  # pixel dots instead of the typed characters
            count = min(len(kb["text"]), 18)
            for i in range(count):
                pygame.draw.rect(self.screen, INK, (box.x + 12 + i * 14, box.centery - 4, 8, 8))
            self.text(cursor, self.f_big, INK, midleft=(box.x + 12 + count * 14, box.centery))
        else:
            shown = kb["text"]
            while self.f_big.size(shown + "_")[0] > 268:
                shown = shown[1:]
            self.text(shown + cursor, self.f_big, INK, midleft=(box.x + 10, box.centery))
        if in_setup:
            self.setup_dots("setup_name")

    def buttons_keyboard(self):
        kb = self.kb
        out = []
        for ri, row in enumerate(KEY_ROWS_SHIFT if kb["shift"] else KEY_ROWS):
            for ci, ch in enumerate(row):
                out.append(Button((2 + int(ci * 31.6), BY + 4 + ri * 39, 30, 36), ch,
                                  (lambda ch=ch: self.kb_type(ch)), "key", sound="key"))
        y = BY + 4 + 4 * 39
        out += [
            Button((2, y, 62, 36), "SHIFT", lambda: kb.update(shift=not kb["shift"]), "key", sound="key"),
            Button((66, y, 158, 36), "space", lambda: self.kb_type(" "), "key", sound="key"),
            Button((226, y, 92, 36), "DEL", lambda: kb.update(text=kb["text"][:-1]), "key", sound="key"),
        ]
        return out + self.bottom_bar([("Cancel", lambda: self.go(kb["back"]), "back"), ("OK", self.kb_ok, "select")])

    def kb_type(self, ch):
        kb = self.kb
        if len(kb["text"]) < kb["maxlen"]:
            kb["text"] += ch
        if kb["shift"] and ch.isalpha():
            kb["shift"] = False

    def kb_ok(self):
        kb, self.kb = self.kb, None
        kb["done"](kb["text"])

    # home ------------------------------------------
    def draw_clock_calendar(self):
        self.paper(TOP)
        self.top_bar()
        # analog clock
        cx, cy, r = 78, 124, 62
        self.glossy((cx - r - 5, cy - r - 5, 2 * r + 10, 2 * r + 10), (200, 204, 214), r + 5)
        pygame.draw.circle(self.screen, WHITE, (cx, cy), r)
        pygame.draw.circle(self.screen, (120, 124, 136), (cx, cy), r, 2)
        for i in range(12):
            a = math.radians(i * 30)
            inner = r - (14 if i % 3 == 0 else 9)
            pygame.draw.line(self.screen, INK if i % 3 == 0 else SOFT,
                             (cx + math.sin(a) * (r - 6), cy - math.cos(a) * (r - 6)),
                             (cx + math.sin(a) * inner, cy - math.cos(a) * inner), 3 if i % 3 == 0 else 1)
        t = time.localtime()
        for angle, length, width, col in (
            ((t.tm_hour % 12 + t.tm_min / 60) * 30, r - 28, 5, INK),
            ((t.tm_min + t.tm_sec / 60) * 6, r - 14, 3, INK),
            (t.tm_sec * 6, r - 10, 1, self.color),
        ):
            a = math.radians(angle)
            pygame.draw.line(self.screen, col, (cx, cy), (cx + math.sin(a) * length, cy - math.cos(a) * length), width)
        pygame.draw.circle(self.screen, self.color, (cx, cy), 4)
        self.text(time.strftime("%-I:%M %p"), self.f_big, INK, center=(cx, 212), shadow=WHITE)
        # calendar
        cal = pygame.Rect(152, 32, 160, 198)
        self.panel(cal, WHITE, None, radius=4)
        head = pygame.Rect(cal.x, cal.y, cal.w, 22)
        self.glossy(head, self.color, 4, shadow=False)
        self.text(time.strftime("%b %Y").upper(), self.f_small, WHITE, center=head.center, shadow=mix(self.color, BLACK, 0.55))
        cw, ch = cal.w // 7, 25
        for i, d in enumerate("SMTWTFS"):
            col = RED if i == 0 else (60, 100, 220) if i == 6 else SOFT
            self.text(d, self.f_tiny, col, center=(cal.x + cw * i + cw // 2 + 1, cal.y + 32))
        weeks = calendar.Calendar(firstweekday=6).monthdayscalendar(t.tm_year, t.tm_mon)
        for wi, week in enumerate(weeks):
            for di, day in enumerate(week):
                if not day:
                    continue
                c = (cal.x + cw * di + cw // 2 + 1, cal.y + 54 + wi * ch)
                today = day == t.tm_mday
                if today:
                    self.glossy((c[0] - cw // 2 + 1, c[1] - ch // 2 + 2, cw - 2, ch - 4), self.color, 3, shadow=False)
                col = WHITE if today else RED if di == 0 else (60, 100, 220) if di == 6 else INK
                self.text(day, self.f_small, col, center=c)

    def games_summary(self):
        if time.time() - self._games[1] > 10:
            self._games = (sum(count_games(k) for k in SYSTEMS), time.time())
        n = self._games[0]
        return f"{n} game{'s' if n != 1 else ''}" if n else "Add games to ~/roms"

    # games -----------------------------------------
    def open_systems(self):
        items = []
        for key, (name, _, cores) in SYSTEMS.items():
            n = count_games(key)
            if n:
                items.append((f"{name}  ({n})" if find_core(cores) else f"{name}  (no emulator)", key))
        self.list_items, self.list_sel, self.list_top = items, 0, 0
        self.go("systems")

    def top_systems(self):
        if self.list_items:
            key = self.list_items[self.list_sel][1]
            self.draw_top_message("Games", [f"{count_games(key)} games", "Tap again or press A"], big=SYSTEMS[key][0])
        else:
            self.draw_top_message("Games", ["No games yet. Copy them to", f"{ROMS}/<system>"], big="Games")

    def buttons_systems(self):
        return self.list_buttons(self.open_roms) + self.bottom_bar([("Back", lambda: self.go("home"), "back")])

    def open_roms(self, key):
        self.return_scene = "roms"
        if not find_core(SYSTEMS[key][2]):
            self.snd.play("error")
            self.toast("No emulator installed")
            return
        self.system = key
        exts = SYSTEMS[key][1]
        files = sorted(f for f in (ROMS / key).iterdir() if f.suffix.lower() in exts)
        self.list_items, self.list_sel, self.list_top = [(f.stem, f) for f in files], 0, 0
        self.go("roms")

    def top_roms(self):
        self.paper(TOP)
        self.top_bar(SYSTEMS[self.system][0])
        if not self.list_items:
            return
        card = pygame.Rect(30, 44, 260, 160)
        self.panel(card, WHITE, self.color, radius=12)
        label = pygame.Rect(card.x + 14, card.y + 14, card.w - 28, 76)
        pygame.draw.rect(self.screen, mix(self.color, WHITE, 0.7), label, border_radius=8)
        pygame.draw.rect(self.screen, self.color, (label.x, label.y, label.w, 18), border_top_left_radius=8, border_top_right_radius=8)
        self.text(SYSTEMS[self.system][0].upper(), self.f_tiny, WHITE, center=(160, label.y + 9))
        self.text(self.list_items[self.list_sel][0], self.f_big, INK, center=(160, label.y + 48), maxw=220)
        self.text(f"{self.list_sel + 1} of {len(self.list_items)}", self.f_small, SOFT, center=(160, card.y + 112))
        self.text("Tap again or press A to play", self.f_small, SOFT, center=(160, card.y + 138))

    def buttons_roms(self):
        return self.list_buttons(self.launch) + self.bottom_bar([("Back", self.open_systems, "back")])

    def launch(self, rom):
        core = find_core(SYSTEMS[self.system][2])
        cmd = ["retroarch", "-L", str(core), str(rom)]
        if RA_APPEND.exists():
            cmd[1:1] = ["--appendconfig", str(RA_APPEND)]
        self.snd.play("launch")
        self.pause_music()
        self.proc = subprocess.Popen(cmd)
        self.playing = rom.stem
        self.go("playing")

    def top_playing(self):
        self.draw_top_message("Now playing", [self.playing])

    # On-screen gamepad (bottom screen) -> RetroArch network RetroPad
    PAD_IDS = {"B": 0, "Y": 1, "SELECT": 2, "START": 3, "UP": 4, "DOWN": 5,
               "LEFT": 6, "RIGHT": 7, "A": 8, "X": 9, "L": 10, "R": 11}
    DPAD_C = (74, BY + 118)
    FACE_C = (248, BY + 118)
    FACE = {"X": (0, -40), "B": (0, 40), "Y": (-40, 0), "A": (40, 0)}
    SHOULDER = {"L": pygame.Rect(0, BY, 96, 34), "R": pygame.Rect(224, BY, 96, 34)}
    PILLS = {"SELECT": pygame.Rect(98, BY + 206, 58, 26), "START": pygame.Rect(164, BY + 206, 58, 26)}
    MENU_BTN = pygame.Rect(118, BY + 4, 84, 26)

    def pad_hit(self, pos):
        x, y = pos
        if self.MENU_BTN.collidepoint(pos):
            return "MENU"
        for name, r in {**self.SHOULDER, **self.PILLS}.items():
            if r.collidepoint(pos):
                return {name}
        dx, dy = x - self.DPAD_C[0], y - self.DPAD_C[1]
        if 12 < math.hypot(dx, dy) < 74:
            ang = (math.degrees(math.atan2(-dy, dx)) + 360) % 360
            sector = int(((ang + 22.5) % 360) // 45)  # 0=right, 2=up, 4=left, 6=down
            return [{"RIGHT"}, {"RIGHT", "UP"}, {"UP"}, {"UP", "LEFT"}, {"LEFT"},
                    {"LEFT", "DOWN"}, {"DOWN"}, {"DOWN", "RIGHT"}][sector]
        for name, (ox, oy) in self.FACE.items():
            if math.hypot(x - self.FACE_C[0] - ox, y - self.FACE_C[1] - oy) < 27:
                return {name}
        return set()

    def pad_send(self, name, pressed):
        msg = struct.pack("<iiiiH2x", 0, 1, 0, self.PAD_IDS[name], 1 if pressed else 0)
        try:
            self.sock.sendto(msg, ("127.0.0.1", RA_PAD_PORT))
        except OSError:
            pass

    def pad_pointer(self, kind, pos):
        """kind: down / move / up. One touch at a time (resistive screen)."""
        if kind == "up":
            new = set()
        else:
            hit = self.pad_hit(pos)
            if hit == "MENU":
                if kind == "down":
                    self.pad_release_all()
                    self.snd.play("select")
                    self.go("game_menu")
                return
            new = hit
        for name in new - self.pad_down:
            self.pad_send(name, True)
        for name in self.pad_down - new:
            self.pad_send(name, False)
        self.pad_down = new

    def pad_release_all(self):
        for name in self.pad_down:
            self.pad_send(name, False)
        self.pad_down = set()

    def buttons_playing(self):
        return []

    def draw_playing(self):
        held = self.pad_down
        dark, silver = (80, 84, 98), (226, 228, 236)
        for name, r in self.SHOULDER.items():
            on = name in held
            self.glossy(r.inflate(0, 0), self.color if on else silver, 10)
            self.text(name, self.f_big, WHITE if on else dark, center=r.center,
                      shadow=mix(self.color, BLACK, 0.5) if on else WHITE)
        self.glossy(self.MENU_BTN, self.color, 12)
        self.text("MENU", self.f_small, WHITE, center=self.MENU_BTN.center, shadow=mix(self.color, BLACK, 0.55))
        # d-pad: a glossy cross
        cx, cy = self.DPAD_C
        arm = 30
        self.glossy((cx - arm // 2 - 3, cy - arm * 3 // 2 - 6, arm + 6, arm * 3 + 12), dark, 6)
        self.glossy((cx - arm * 3 // 2 - 6, cy - arm // 2 - 3, arm * 3 + 12, arm + 6), dark, 6, shadow=False)
        for name, (dx, dy) in {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}.items():
            r = pygame.Rect(0, 0, arm, arm)
            r.center = (cx + dx * (arm + 3), cy + dy * (arm + 3))
            if name in held:
                self.glossy(r, self.color, 4, shadow=False)
            tip = (r.centerx + dx * 8, r.centery + dy * 8)
            base = [(r.centerx - dy * 7 - dx * 4, r.centery - dx * 7 - dy * 4),
                    (r.centerx + dy * 7 - dx * 4, r.centery + dx * 7 - dy * 4)]
            pygame.draw.polygon(self.screen, WHITE if name in held else (170, 174, 188), [tip] + base)
        pygame.draw.circle(self.screen, mix(dark, BLACK, 0.3), (cx, cy), 7)
        # face buttons
        fx, fy = self.FACE_C
        for name, (ox, oy) in self.FACE.items():
            on = name in held
            r = pygame.Rect(fx + ox - 23, fy + oy - 23, 46, 46)
            self.glossy(r, self.color if on else silver, 23)
            self.text(name, self.f_big, WHITE if on else dark, center=(r.centerx, r.centery + 1),
                      shadow=mix(self.color, BLACK, 0.5) if on else WHITE)
        for name, r in self.PILLS.items():
            on = name in held
            self.glossy(r, self.color if on else dark, 12)
            self.text(name, self.f_tiny, WHITE, center=r.center)

    # in-game menu ----------------------------------
    def top_game_menu(self):
        self.draw_top_message("Paused", [self.playing])

    def buttons_game_menu(self):
        back = lambda: self.go("playing")  # noqa: E731
        return [
            Button((8, BY + 8, 148, 56), "Save", lambda: (self.ra("SAVE_STATE"), self.toast("Saved!")), sub="Save your spot", color=(24, 176, 120)),
            Button((164, BY + 8, 148, 56), "Load", lambda: (self.ra("LOAD_STATE"), self.toast("Loaded!")), sub="Back to your save", color=(128, 56, 200)),
            Button((8, BY + 70, 148, 56), "Fast", lambda: self.ra("FAST_FORWARD"), sub="Speed up / down", color=(232, 160, 0)),
            Button((164, BY + 70, 148, 56), "Options", lambda: (self.ra("MENU_TOGGLE"), back()), sub="Emulator menu", color=(64, 152, 240)),
            Button((8, BY + 132, 304, 62), "Quit game", lambda: self.ra("QUIT"), sub="Your progress saves itself", color=RED),
        ] + self.bottom_bar([("Back to game", back, "back")])

    # list rows -------------------------------------
    ROWS = 5

    def list_buttons(self, on_pick):
        self.list_pick, self.list_scene = on_pick, self.scene
        if self.list_sel < self.list_top:
            self.list_top = self.list_sel
        if self.list_sel >= self.list_top + self.ROWS:
            self.list_top = self.list_sel - self.ROWS + 1
        out = []
        for i, (label, value) in enumerate(self.list_items[self.list_top:self.list_top + self.ROWS]):
            idx = self.list_top + i

            def act(idx=idx, value=value):
                if idx == self.list_sel:
                    self.snd.play("select")
                    on_pick(value)
                else:
                    self.list_sel = idx
            out.append(Button((8, BY + 6 + i * 39, 300, 35), label, act, "row", sound="tap"))
        return out

    def draw_rows(self, buttons):
        rows = [b for b in buttons if b.kind == "row"]
        for i, b in enumerate(rows):
            idx = self.list_top + i
            hot = idx == self.list_sel
            self.glossy(b.rect, self.color if hot else (234, 236, 242), 5)
            value = self.list_items[idx][1]
            label = b.label
            if isinstance(value, tuple) and value[0] in ("bt", "store"):
                if value[0] == "bt":
                    _, _, _, paired, connected, audio = value
                    status = "Connected" if connected else "Paired" if paired else ("Audio" if audio else "")
                else:
                    status = "Installed" if value[3] else "Get"
                col = WHITE if hot else (SOFT if status != "Get" else self.color)
                sw = self.f_tiny.size(status)[0]
                self.text(status, self.f_tiny, col, midleft=(b.rect.right - 10 - sw, b.rect.centery))
                self.text(label, self.f_mid, WHITE if hot else INK, midleft=(b.rect.x + 12, b.rect.centery),
                          maxw=b.rect.w - sw - 30, shadow=mix(self.color, BLACK, 0.55) if hot else None)
                continue
            if isinstance(value, tuple):  # Wi-Fi network: (ssid, signal, secure)
                label = value[0]
                bars = 1 + min(3, value[1] // 25)
                for k in range(4):
                    r = pygame.Rect(b.rect.right - 32 + k * 6, b.rect.bottom - 7 - (k + 1) * 5, 4, (k + 1) * 5)
                    pygame.draw.rect(self.screen, (WHITE if hot else self.color) if k < bars else EDGE, r)
                if value[2]:  # padlock
                    lx, ly = b.rect.right - 50, b.rect.centery
                    col = WHITE if hot else SOFT
                    pygame.draw.rect(self.screen, col, (lx - 5, ly - 1, 10, 8), border_radius=2)
                    pygame.draw.circle(self.screen, col, (lx, ly - 2), 4, 2)
            self.text(label, self.f_mid, WHITE if hot else INK, midleft=(b.rect.x + 12, b.rect.centery), maxw=230,
                      shadow=mix(self.color, BLACK, 0.55) if hot else None)
        if len(self.list_items) > self.ROWS:
            frac = self.list_top / max(1, len(self.list_items) - self.ROWS)
            pygame.draw.rect(self.screen, EDGE, (312, BY + 8, 4, 188), border_radius=2)
            pygame.draw.rect(self.screen, self.color, (312, BY + 8 + frac * 158, 4, 30), border_radius=2)

    # settings --------------------------------------
    def top_settings(self):
        self.refresh_status()
        self.draw_top_message("Settings", [
            f"Name: {self.s['name'] or '-'}",
            f"Wi-Fi: {self.status['ssid'] or 'not connected'}",
            f"Address: {self.status['ip'] or '-'}",
            f"EthanZero v{ezupdate.current_version()}",
        ], big="Settings")

    def buttons_settings(self):
        w, h = 100, 56
        tiles = [
            ("Wi-Fi", lambda: self.start_wifi("settings"), (64, 152, 240)),
            ("Name", lambda: self.open_keyboard("Your name", self.s["name"], self.set_name, back="settings", maxlen=12), (24, 176, 120)),
            ("Color", lambda: self.go("color"), self.color),
            ("Update", lambda: self.start_update_check("settings"), (232, 160, 0)),
            ("Touch", lambda: self.start_calibration("settings"), (224, 72, 168)),
            ("Flip", self.flip_screen, (96, 112, 128)),
        ]
        out = [Button((8 + (i % 3) * (w + 2), BY + 8 + (i // 3) * (h + 6), w, h), label, act, color=col)
               for i, (label, act, col) in enumerate(tiles)]
        out.append(Button((8, BY + 132, 96, 62), "Vol -", lambda: self.set_volume(-10), color=(96, 112, 128)))
        out.append(Button((110, BY + 132, 96, 62), "Vol +", lambda: self.set_volume(10), color=(96, 112, 128)))
        st = getattr(self, "sysupd", None)
        pi_os = f"OS {int(st['pct'])}%" if st and st.get("running") else "Pi OS"
        out.append(Button((212, BY + 132, 100, 30), pi_os, self.start_system_update, color=(176, 88, 40)))
        out.append(Button((212, BY + 166, 100, 28), "Server", lambda: self.open_keyboard(
            "Update server address", self.s["update_url"] or "https://", self.set_update_url, back="settings", maxlen=200),
            color=(24, 48, 136)))
        return out + self.bottom_bar([("Back", lambda: self.go("home"), "back"), ("Run setup again", self.rerun_setup, "select")])

    def set_name(self, name):
        self.s["name"] = name.strip()[:12]
        save_settings(self.s)
        self.go("settings")

    def set_update_url(self, url):
        url = url.strip()
        self.s["update_url"] = "" if url in ("", "https://") else url
        save_settings(self.s)
        self.go("settings")

    def rerun_setup(self):
        self.s["setup_done"] = False
        save_settings(self.s)
        self.go("setup_welcome")

    def top_color(self):
        self.draw_top_message("Settings", ["Pick your favorite color."], big="Color")

    def buttons_color(self):
        return self.buttons_setup_color(done="settings", back="settings")

    # power -----------------------------------------
    def top_power(self):
        self.draw_top_message("Power", ["Turn off, restart,", "or go to the text console."], big="Power")

    def buttons_power(self):
        return [
            Button((8, BY + 10, 148, 90), "Turn off", lambda: sh("systemctl poweroff"), sub="Press Start to wake", color=RED),
            Button((164, BY + 10, 148, 90), "Restart", lambda: sh("systemctl reboot"), color=(232, 160, 0)),
            Button((8, BY + 108, 304, 56), "Console", self.exit_to_console, sub="Text mode, for tinkering", color=(96, 112, 128)),
        ] + self.bottom_bar([("Back", lambda: self.go("home"), "back")])

    def draw_shutdown(self):
        self.paper(TOP)
        self.text("EthanZero", self.f_huge, self.color, center=(160, 100), shadow=mix(self.color, BLACK, 0.55))
        self.text("Shutting down...", self.f_mid, INK, center=(160, 145))
        self.paper(BOT)
        self.text("See you soon!", self.f_big, INK, center=(160, BY + 110), shadow=WHITE)
        pygame.draw.rect(self.screen, (30, 32, 38), (0, 237, 320, 6))
        pygame.display.flip()

    def on_shutdown(self, *_):
        """Power button or system shutdown: say goodbye, then quit."""
        try:
            self.pause_music()
            self.snd.play("back")
            self.draw_shutdown()
            time.sleep(1.0)
        finally:
            pygame.quit()
            sys.exit(0)

    def exit_to_console(self):
        Path("/tmp/ethanzero-exit").touch()
        sh("labwc --exit", 3)
        pygame.quit()
        sys.exit(0)

    # ================================================ input & main loop
    def buttons(self):
        return getattr(self, f"buttons_{self.scene}", lambda: [])()

    def press(self, b):
        self.snd.play(b.sound if b.kind != "row" else "")
        b.action()

    def on_tap(self, pos):
        if self.busy:
            return
        for i, b in enumerate(self.buttons()):
            if b.rect.collidepoint(pos):
                if b.kind in ("tile", "bar"):
                    self.sel = i
                elif b.kind == "row":
                    self.snd.play("tap")
                self.press(b)
                return

    def on_key(self, key):
        if key == pygame.K_POWER:  # power button: the system is about to shut down
            self.draw_shutdown()
            return
        if self.scene == "snake" and key in ARROWS:
            self.snake_turn({pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1),
                             pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0)}[key])
            return
        if self.scene in ("playing", "calibrate") or self.busy:
            return  # RetroArch reads the buttons itself
        if self.scene == "home" and key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_x, pygame.K_RETURN):
            if key == pygame.K_LEFT:
                self.move_card(-1)
            elif key == pygame.K_RIGHT:
                self.move_card(1)
            else:
                self.open_card()
            return
        buttons = self.buttons()
        if not buttons:
            return
        has_rows = any(b.kind == "row" for b in buttons)
        if key in ARROWS:
            d = -1 if key in (pygame.K_UP, pygame.K_LEFT) else 1
            if has_rows and key in (pygame.K_UP, pygame.K_DOWN):
                self.list_sel = max(0, min(len(self.list_items) - 1, self.list_sel + d))
                self.sel = 0
            else:
                pool = [i for i, b in enumerate(buttons) if b.kind not in ("row", "invisible")] or [0]
                pos = pool.index(self.sel) + d if self.sel in pool else (0 if d > 0 else -1)
                self.sel = pool[pos % len(pool)]
            self.snd.play("tap")
        elif key in (pygame.K_x, pygame.K_RETURN):
            b = buttons[min(self.sel, len(buttons) - 1)]
            if b.kind == "row" and self.list_items:
                self.snd.play("select")
                self.list_pick(self.list_items[self.list_sel][1])
            else:
                self.press(b)
        elif key in (pygame.K_z, pygame.K_ESCAPE, pygame.K_BACKSPACE):
            if self.scene == "keyboard":
                self.kb["text"] = self.kb["text"][:-1]
                self.snd.play("key")
                return
            back = next((b for b in buttons if b.sound == "back"), None)
            if back:
                self.press(back)

    def draw(self):
        self.music_tick()
        getattr(self, f"top_{self.scene}", self.top_home)()
        buttons = self.buttons()
        self.paper(BOT)
        self.draw_rows(buttons)
        extra = getattr(self, f"draw_{self.scene}", None)
        if extra:
            extra()
        self.draw_buttons(buttons)
        if self.toast_text and time.time() < self.toast_until:
            r = pygame.Rect(40, BY + 84, 240, 44)
            self.glossy(r, (60, 64, 78), 8)
            self.text(self.toast_text, self.f_mid, WHITE, center=r.center, shadow=BLACK)
        # hinge between the screens
        pygame.draw.rect(self.screen, (30, 32, 38), (0, 237, 320, 6))
        pygame.draw.line(self.screen, (110, 114, 128), (0, 239), (319, 239))

    def pointer(self, kind, pos, is_touch):
        handler = getattr(self, f"pointer_{self.scene}", None)
        if handler:
            handler(kind, pos)
            return
        if self.scene == "home":
            if kind == "down":
                self.swipe_from = pos
            elif kind == "up" and getattr(self, "swipe_from", None):
                dx = pos[0] - self.swipe_from[0]
                start, self.swipe_from = self.swipe_from, None
                if abs(dx) > 24 and start[1] < BY + 190:
                    self.move_card(-1 if dx > 0 else 1)
                else:
                    self.on_tap(start)
            return
        if self.list_drag_pointer(kind, pos):
            return
        if self.scene == "playing":
            self.pad_pointer(kind, pos)
        elif self.scene == "calibrate" and is_touch:
            if kind == "down":
                self.calib_tap((pos[0] / W, pos[1] / H))
        elif kind == "down":
            self.on_tap(pos)

    def list_drag_pointer(self, kind, pos):
        """Drag a long list up/down with a finger; a short tap still picks a row."""
        drag = getattr(self, "list_drag", None)
        if kind == "down":
            self.list_drag = None
            if (getattr(self, "list_scene", None) == self.scene and len(self.list_items) > self.ROWS
                    and BY <= pos[1] < BY + 6 + self.ROWS * 39):
                self.list_drag = {"start": pos, "top": self.list_top, "moved": False}
                return True
            return False
        if not drag:
            return False
        dy = pos[1] - drag["start"][1]
        if kind == "move":
            if abs(dy) > 10:
                drag["moved"] = True
            if drag["moved"]:
                top = max(0, min(len(self.list_items) - self.ROWS, drag["top"] - round(dy / 39)))
                if top != self.list_top:
                    self.list_top = top
                    self.list_sel = max(top, min(top + self.ROWS - 1, self.list_sel))
        elif kind == "up":
            self.list_drag = None
            if not drag["moved"]:
                self.on_tap(drag["start"])
        return True

    def run(self):
        while True:
            if self.proc and self.proc.poll() is not None:
                self.proc, self.playing = None, ""
                self.pad_down = set()
                self.go(getattr(self, "return_scene", None) or "roms")
                self.return_scene = None
            self.poll_app()
            self.maybe_finish_auto_update()
            # Sleep until a touch/key arrives or the next frame is due. Fast while
            # something moves, a few frames a second when idle: the SPI screen
            # and the Zero 2 W's CPU stay free for games, Bluetooth and Wi-Fi.
            lively = (time.time() - self.last_input < 1.5 or self.busy or self.scene in self.ACTIVE_SCENES
                      or (self.scene == "home" and abs(getattr(self, "card_pos", 0) - getattr(self, "card_sel", 0)) > 0.01))
            first = pygame.event.wait(33 if lively else 250)
            events = ([first] if first.type != pygame.NOEVENT else []) + pygame.event.get()
            if events:
                self.last_input = time.time()
            for e in events:
                if e.type == pygame.QUIT:
                    return
                if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                    self.pointer("down", e.pos, False)
                elif e.type == pygame.MOUSEMOTION and e.buttons[0]:
                    self.pointer("move", e.pos, False)
                elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
                    self.pointer("up", e.pos, False)
                elif e.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                    kind = {pygame.FINGERDOWN: "down", pygame.FINGERMOTION: "move", pygame.FINGERUP: "up"}[e.type]
                    self.pointer(kind, (int(e.x * W), int(e.y * H)), True)
                elif e.type == pygame.KEYDOWN:
                    self.on_key(e.key)
            self.draw()
            pygame.display.flip()


if __name__ == "__main__":
    App().run()
