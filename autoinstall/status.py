#!/usr/bin/env python3
"""Install screen for the plug-and-play installer.

Every few seconds it reads ethanzero-install.log, works out which step the
install is on, and:
  * draws a black screen saying "EthanZero is installing, please wait." with
    a progress bar and the estimated time left on every framebuffer (the
    PiScreen and HDMI), and
  * writes the same status as a web page, served on port 8080, so you can
    watch from a phone or PC at http://<hostname>.local:8080

Uses only the Python standard library (nothing is installed yet when it runs).
Usage: status.py <logfile> <html-dir>
"""

import glob
import gzip
import html
import mmap
import os
import re
import sys
import time

# (marker in the log, label, estimated minutes on a Pi Zero 2 W)
STEPS = [
    ("Waiting for the internet", "Connecting to the internet", 1),
    ("== 1/5", "Setting up the screen and buttons", 1),
    ("== 2/5", "Downloading games system and emulators", 25),
    ("== 3/5", "Installing EthanZero", 1),
    ("== 4/5", "Setting EthanZero to start on boot", 1),
    ("== 5/5", "Finishing up", 1),
]
DONE_MARK = "EthanZero installed"
FAIL_MARKS = ("No internet after", "Install hit an error")


# ------------------------------------------------------------ status
def read_status(log_path, started):
    try:
        log = open(log_path, errors="replace").read()
    except OSError:
        log = ""
    # only look at the current run (after the last banner)
    cut = log.rfind("Installing EthanZero. This takes")
    if cut >= 0:
        log = log[cut:]
    step, step_seen_at = 0, started
    for i, (mark, _, _) in enumerate(STEPS):
        if mark in log:
            step = i
    if not hasattr(read_status, "seen"):
        read_status.seen = {}
    read_status.seen.setdefault(step, time.time())
    step_seen_at = read_status.seen[step]
    in_step = (time.time() - step_seen_at) / 60
    left = max(1.0, STEPS[step][2] - in_step) + sum(s[2] for s in STEPS[step + 1:])
    total = sum(s[2] for s in STEPS)
    done = min(0.98, (total - left) / total)
    state = "running"
    if DONE_MARK in log:
        state, done, left = "done", 1.0, 0
    elif any(m in log for m in FAIL_MARKS):
        state = "failed" if "No internet" in log else "error"
    tail = [line for line in log.splitlines() if line.strip()][-6:]
    return {"step": step, "label": STEPS[step][1], "left": left, "done": done,
            "state": state, "elapsed": (time.time() - started) / 60, "tail": tail}


def time_left_text(st):
    if st["state"] == "done":
        return "Done! Restarting into EthanZero..."
    if st["state"] in ("failed", "error"):
        return "Stopped. It will try again next time the Pi starts."
    m = int(round(st["left"]))
    return "About 1 minute left" if m <= 1 else f"About {m} minutes left"


# ------------------------------------------------------------ font (PSF)
def load_psf():
    paths = sorted(glob.glob("/usr/share/consolefonts/*Terminus*16*.psf*")) + \
        sorted(glob.glob("/usr/share/consolefonts/*.psf*"))
    for p in paths:
        try:
            data = gzip.open(p).read() if p.endswith(".gz") else open(p, "rb").read()
        except OSError:
            continue
        if data[:4] == b"\x72\xb5\x4a\x86":  # PSF2
            hdr = int.from_bytes(data[8:12], "little")
            n = int.from_bytes(data[16:20], "little")
            size = int.from_bytes(data[20:24], "little")
            h = int.from_bytes(data[24:28], "little")
            w = int.from_bytes(data[28:32], "little")
            return {"w": w, "h": h, "size": size, "n": n, "glyphs": data[hdr:hdr + n * size]}
        if data[:2] == b"\x36\x04":  # PSF1
            size = data[3]
            n = 512 if data[2] & 1 else 256
            return {"w": 8, "h": size, "size": size, "n": n, "glyphs": data[4:4 + n * size]}
    return None


# ------------------------------------------------------------ framebuffer
class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def rect(self, x, y, w, h, color):
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        if x1 <= x0:
            return
        row = bytes(color) * (x1 - x0)
        for yy in range(y0, y1):
            i = (yy * self.w + x0) * 3
            self.px[i:i + len(row)] = row

    def text(self, s, font, cx, y, scale, color):
        if not font:
            return
        bpr = (font["w"] + 7) // 8
        width = len(s) * font["w"] * scale
        if width > self.w - 8:  # shrink to fit
            scale = max(1, (self.w - 8) // (len(s) * font["w"]))
            width = len(s) * font["w"] * scale
        x = cx - width // 2
        for ch in s:
            code = ord(ch) if ord(ch) < font["n"] else ord("?")
            g = font["glyphs"][code * font["size"]:(code + 1) * font["size"]]
            for gy in range(font["h"]):
                for gx in range(font["w"]):
                    if g[gy * bpr + gx // 8] & (0x80 >> (gx % 8)):
                        self.rect(x + gx * scale, y + gy * scale, scale, scale, color)
            x += font["w"] * scale


def framebuffers():
    out = []
    for dev in sorted(glob.glob("/sys/class/graphics/fb[0-9]*")):
        try:
            w, h = (int(v) for v in open(f"{dev}/virtual_size").read().split(","))
            bpp = int(open(f"{dev}/bits_per_pixel").read())
            stride = int(open(f"{dev}/stride").read())
        except (OSError, ValueError):
            continue
        # skip huge screens: pure-Python drawing would be too slow there
        if bpp in (16, 32) and 0 < w * h <= 1280 * 800:
            out.append((f"/dev/{os.path.basename(dev)}", w, h, bpp, stride))
    return out


def blit(canvas, dev, w, h, bpp, stride):
    rows = []
    src = canvas.px
    for y in range(h):
        line = bytearray()
        base = y * w * 3
        if bpp == 16:
            for x in range(w):
                r, g, b = src[base + x * 3:base + x * 3 + 3]
                v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
                line += v.to_bytes(2, "little")
        else:
            for x in range(w):
                r, g, b = src[base + x * 3:base + x * 3 + 3]
                line += bytes((b, g, r, 0))
        line += bytes(stride - len(line))
        rows.append(bytes(line))
    try:
        with open(dev, "r+b") as f:
            f.write(b"".join(rows))
    except OSError:
        pass


def render(st, font, w, h):
    c = Canvas(w, h)
    s = max(1, min(w // 240, h // 160))  # 2 on the 480x320 PiScreen
    white, grey, accent = (255, 255, 255), (150, 150, 160), (64, 152, 240)
    if st["state"] in ("failed", "error"):
        accent = (220, 60, 60)
    line1, line2 = "EthanZero is installing,", "please wait."
    if st["state"] == "done":
        line1, line2 = "EthanZero is installed!", ""
    elif st["state"] == "failed":
        line1, line2 = "Install paused.", "Check the Wi-Fi."
    elif st["state"] == "error":
        line1, line2 = "Install hit a problem.", "See ethanzero-install.log"
    y = max(8, (h - 142 * s) // 2)
    c.text("EthanZero", font, w // 2, y, 2 * s, accent)
    y += 36 * s
    c.text(line1, font, w // 2, y, s, white)
    y += 18 * s
    c.text(line2, font, w // 2, y, s, white)
    y += 20 * s
    bar_w = w * 3 // 4
    bx = (w - bar_w) // 2
    c.rect(bx, y, bar_w, 6 * s, (50, 52, 60))
    c.rect(bx, y, int(bar_w * st["done"]), 6 * s, accent)
    y += 12 * s
    c.text(time_left_text(st), font, w // 2, y, s, white)
    y += 19 * s
    c.text(f"Step {st['step'] + 1} of {len(STEPS)}: {st['label']}", font, w // 2, y, 1, grey)
    y += 20
    c.text("Keep the power on. Watch on another device:", font, w // 2, y, 1, grey)
    y += 18
    c.text(f"http://{os.uname().nodename}.local:8080", font, w // 2, y, 1, grey)
    return c


def write_html(st, out_dir):
    pct = int(st["done"] * 100)
    color = "#dc3c3c" if st["state"] in ("failed", "error") else "#4098f0"
    title = "EthanZero is installed!" if st["state"] == "done" else "EthanZero is installing, please wait."
    tail = html.escape("\n".join(st["tail"]))
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="refresh" content="10"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EthanZero install</title><style>
body{{background:#000;color:#fff;font-family:system-ui,sans-serif;text-align:center;padding:10vh 5vw;margin:0}}
h1{{color:{color};font-size:2.6em;margin:0 0 .4em}} .bar{{background:#333;border-radius:8px;height:16px;max-width:520px;margin:1.5em auto}}
.fill{{background:{color};height:100%;border-radius:8px;width:{pct}%}} .dim{{color:#999}}
pre{{text-align:left;max-width:720px;margin:2em auto;color:#888;white-space:pre-wrap;font-size:.8em}}
</style></head><body><h1>EthanZero</h1><p style="font-size:1.4em">{html.escape(title)}</p>
<div class="bar"><div class="fill"></div></div><p style="font-size:1.2em">{html.escape(time_left_text(st))}</p>
<p class="dim">Step {st['step'] + 1} of {len(STEPS)}: {html.escape(st['label'])} &middot; {int(st['elapsed'])} min so far</p>
<p class="dim">Keep the Pi's power on. This page refreshes by itself.</p><pre>{tail}</pre></body></html>"""
    tmp = os.path.join(out_dir, "index.html.tmp")
    with open(tmp, "w") as f:
        f.write(page)
    os.replace(tmp, os.path.join(out_dir, "index.html"))


def main():
    log_path, out_dir = sys.argv[1], sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    font = load_psf()
    started = time.time()
    fbs = framebuffers()
    last_key, last_draw = None, 0
    while True:
        st = read_status(log_path, started)
        write_html(st, out_dir)
        key = (st["state"], st["step"], time_left_text(st), round(st["done"], 2))
        # redraw when something visible changed, and every minute anyway
        if key != last_key or time.time() - last_draw > 60:
            for dev, w, h, bpp, stride in fbs:
                blit(render(st, font, w, h), dev, w, h, bpp, stride)
            last_key, last_draw = key, time.time()
        if os.environ.get("ETHANZERO_STATUS_ONCE"):
            return
        time.sleep(5)


if __name__ == "__main__":
    main()
