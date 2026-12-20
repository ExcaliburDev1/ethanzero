"""EthanZero built-in apps and mini-games (all original).

Doodle  - draw on the touch screen, save pictures
Bounce  - break the blocks; the ball flies across both screens
Memory  - flip cards and find the pairs
Snake   - eat dots and grow, steer with the touch pad

Mixed into ethanzero.App. Each game has top_/buttons_/draw_ methods like the
other scenes, plus an optional pointer_<scene>(kind, pos) for drag input.
"""

import math
import random
import time
from pathlib import Path

import pygame

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
INK = (40, 44, 52)
SOFT = (120, 126, 140)
PICTURES = Path.home() / "pictures"


def mix(c, other, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c, other))


class GamesMixin:
    ACTIVE_SCENES = ("doodle", "bounce", "memory", "snake")

    def game_cards(self):
        return [
            {"kind": "app", "title": "Doodle", "sub": "Draw with your stylus", "icon": "pencil",
             "color": (232, 120, 24), "open": self.open_doodle},
            {"kind": "app", "title": "Bounce", "sub": "Break all the blocks", "icon": "ball",
             "color": (200, 48, 120), "open": self.open_bounce},
            {"kind": "app", "title": "Memory", "sub": "Find the pairs", "icon": "cards",
             "color": (128, 56, 200), "open": self.open_memory},
            {"kind": "app", "title": "Snake", "sub": "Eat, grow, don't crash", "icon": "snake",
             "color": (40, 160, 64), "open": self.open_snake},
        ]

    def best(self, game):
        return self.s.setdefault("scores", {}).get(game, 0)

    def record(self, game, score):
        if score > self.best(game):
            self.s["scores"][game] = score
            self.save()
            return True
        return False

    def score_bar(self, title, left, right):
        self.top_bar(title)
        bar = pygame.Rect(0, 24, 320, 18)
        pygame.draw.rect(self.screen, mix(self.color, WHITE, 0.75), bar)
        self.text(left, self.f_tiny, INK, midleft=(8, bar.centery))
        w = self.f_tiny.size(right)[0]
        self.text(right, self.f_tiny, INK, midleft=(312 - w, bar.centery))

    # ================================================= Doodle
    DOODLE_RECT = pygame.Rect(4, 244, 312, 192)
    INKS = [(30, 30, 36), (220, 50, 50), (40, 120, 230), (40, 170, 70), (240, 170, 20), (170, 70, 200)]

    def open_doodle(self):
        if not hasattr(self, "canvas"):
            self.canvas = pygame.Surface(self.DOODLE_RECT.size)
            self.doodle_clear()
        self.pen, self.pen_size, self.pen_last, self.doodle_msg = self.INKS[0], 3, None, ""
        self.go("doodle")

    def doodle_clear(self):
        self.canvas.fill(WHITE)
        for y in range(15, self.DOODLE_RECT.h, 16):
            pygame.draw.line(self.canvas, (222, 230, 244), (0, y), (self.DOODLE_RECT.w, y))

    def doodle_save(self):
        PICTURES.mkdir(parents=True, exist_ok=True)
        name = time.strftime("doodle-%Y%m%d-%H%M%S.png")
        pygame.image.save(self.canvas, str(PICTURES / name))
        self.doodle_msg = f"Saved {name}"
        self.toast("Saved to pictures!")

    def pointer_doodle(self, kind, pos):
        r = self.DOODLE_RECT
        if kind == "up" or not r.collidepoint(pos):
            self.pen_last = None
            if kind == "down":
                self.on_tap(pos)
            return
        p = (pos[0] - r.x, pos[1] - r.y)
        color = WHITE if self.pen == "eraser" else self.pen
        size = 10 if self.pen == "eraser" else self.pen_size
        if self.pen_last:
            pygame.draw.line(self.canvas, color, self.pen_last, p, size * 2)
        pygame.draw.circle(self.canvas, color, p, size)
        self.pen_last = p

    def top_doodle(self):
        self.paper(pygame.Rect(0, 0, 320, 240))
        self.top_bar("Doodle")
        frame = pygame.Rect(0, 0, 260, 160)
        frame.center = (160, 120)
        self.glossy(frame.inflate(10, 10), (230, 232, 240), 6)
        self.screen.blit(pygame.transform.smoothscale(self.canvas, frame.size), frame)
        self.text(self.doodle_msg or "Draw below. Save keeps it in ~/pictures", self.f_tiny, SOFT,
                  center=(160, 222), maxw=300)

    def buttons_doodle(self):
        out = []
        y = 440
        for i, c in enumerate(self.INKS):
            out.append(self.Button((4 + i * 30, y, 26, 32), "", (lambda c=c: setattr(self, "pen", c)),
                                   "swatch", sub="chosen" if self.pen == c else "", color=c, sound="tap"))
        out.append(self.Button((186, y, 40, 32), "Erase", lambda: setattr(self, "pen", "eraser"), "key", sound="tap"))
        out.append(self.Button((228, y, 40, 32), "Save", self.doodle_save, "key"))
        out.append(self.Button((270, y, 46, 32), "Back", lambda: self.go("home"), "key", sound="back"))
        return out

    def draw_doodle(self):
        r = self.DOODLE_RECT
        self.screen.blit(self.canvas, r)
        pygame.draw.rect(self.screen, (120, 124, 136), r.inflate(2, 2), 2)
        if self.pen == "eraser":
            self.text("eraser", self.f_tiny, SOFT, midleft=(r.x + 4, r.y + 8))

    # ================================================= Bounce
    # Field spans both screens: y 30..480 in screen coordinates.
    def open_bounce(self):
        self.bn = {"lives": 3, "score": 0, "level": 1, "paddle": 160.0, "stuck": True,
                   "ball": [160.0, 440.0], "vel": [0.0, 0.0], "t": time.time(), "over": False}
        self.bounce_bricks()
        self.go("bounce")

    def bounce_bricks(self):
        rows = min(6, 3 + self.bn["level"])
        colors = [(232, 64, 64), (240, 150, 30), (232, 208, 40), (64, 184, 72), (48, 140, 232), (150, 80, 220)]
        self.bn["bricks"] = [(pygame.Rect(8 + c * 38, 52 + r * 16, 36, 14), colors[r % 6])
                             for r in range(rows) for c in range(8)]

    def pointer_bounce(self, kind, pos):
        bn = self.bn
        if bn["over"]:
            if kind == "down":
                self.on_tap(pos)
            return
        if pos[1] > 240:
            bn["paddle"] = max(30, min(290, pos[0]))
        if kind == "up" and bn["stuck"]:
            bn["stuck"] = False
            speed = 230 + bn["level"] * 25
            bn["vel"] = [speed * 0.45 * random.choice((-1, 1)), -speed]
            self.snd.play("select")

    def bounce_step(self):
        bn = self.bn
        now = time.time()
        dt = min(0.05, now - bn["t"])
        bn["t"] = now
        if bn["over"]:
            return
        if bn["stuck"]:
            bn["ball"] = [bn["paddle"], 452.0]
            return
        x, y = bn["ball"]
        vx, vy = bn["vel"]
        x, y = x + vx * dt, y + vy * dt
        if x < 6 or x > 314:
            vx = -vx
            x = max(6, min(314, x))
        if y < 50:
            vy, y = abs(vy), 50
        paddle = pygame.Rect(bn["paddle"] - 30, 456, 60, 10)
        if vy > 0 and paddle.collidepoint(x, y + 5):
            off = (x - bn["paddle"]) / 30
            speed = math.hypot(vx, vy) * 1.01
            ang = off * 1.1
            vx, vy = speed * math.sin(ang), -abs(speed * math.cos(ang))
            self.snd.play("tap")
        ball = pygame.Rect(x - 5, y - 5, 10, 10)
        for brick in bn["bricks"]:
            if brick[0].colliderect(ball):
                bn["bricks"].remove(brick)
                bn["score"] += 10
                vy = -vy
                self.snd.play("key")
                break
        if not bn["bricks"]:
            bn["level"] += 1
            bn["stuck"] = True
            self.bounce_bricks()
            self.snd.play("launch")
        if y > 485:
            bn["lives"] -= 1
            bn["stuck"] = True
            self.snd.play("error")
            if bn["lives"] <= 0:
                bn["over"] = True
                if self.record("bounce", bn["score"]):
                    self.toast("New best score!")
        bn["ball"], bn["vel"] = [x, y], [vx, vy]

    def top_bounce(self):
        self.bounce_step()
        bn = self.bn
        self.paper(pygame.Rect(0, 0, 320, 240))
        self.score_bar("Bounce", f"Score {bn['score']}   Level {bn['level']}",
                       f"Lives {'*' * bn['lives']}   Best {self.best('bounce')}")
        for rect, col in bn["bricks"]:
            self.glossy(rect, col, 3, shadow=False)
        self.bounce_ball(top=True)

    def bounce_ball(self, top):
        x, y = self.bn["ball"]
        if not self.bn["over"] and (y < 240) == top:
            pygame.draw.circle(self.screen, (60, 64, 76), (int(x) + 1, int(y) + 1), 6)
            pygame.draw.circle(self.screen, WHITE, (int(x), int(y)), 6)
            pygame.draw.circle(self.screen, self.color, (int(x), int(y)), 6, 2)

    def buttons_bounce(self):
        if self.bn["over"]:
            return self.bottom_bar([("Back", lambda: self.go("home"), "back"),
                                    ("Play again", self.open_bounce, "select")])
        return [self.Button((270, 244, 46, 24), "Back", lambda: self.go("home"), "key", sound="back")]

    def draw_bounce(self):
        bn = self.bn
        self.glossy((int(bn["paddle"]) - 30, 456, 60, 12), self.color, 6, shadow=False)
        self.bounce_ball(top=False)
        if bn["over"]:
            self.text("Game over", self.f_big, INK, center=(160, 330), shadow=WHITE)
            self.text(f"Score {bn['score']}", self.f_mid, INK, center=(160, 362))
        elif bn["stuck"]:
            self.text("Slide to move, let go to launch", self.f_tiny, SOFT, center=(160, 300))

    # ================================================= Memory
    MEMO_ICONS = ["store", "internet", "settings", "bluetooth", "wifi", "music", "pencil", "ball"]
    MEMO_COLORS = [(24, 168, 96), (40, 132, 232), (110, 116, 132), (24, 72, 200),
                   (232, 160, 0), (200, 48, 120), (232, 120, 24), (128, 56, 200)]

    def open_memory(self):
        deck = list(range(8)) * 2
        random.shuffle(deck)
        self.memo = {"deck": deck, "shown": [], "done": set(), "moves": 0, "start": time.time(),
                     "hide_at": 0, "won": None}
        self.go("memory")

    def memo_rect(self, i):
        return pygame.Rect(14 + (i % 4) * 74, 246 + (i // 4) * 46, 68, 42)

    def memo_tap(self, i):
        m = self.memo
        if m["won"] or i in m["done"] or i in m["shown"] or len(m["shown"]) >= 2:
            return
        m["shown"].append(i)
        self.snd.play("tap")
        if len(m["shown"]) == 2:
            m["moves"] += 1
            a, b = m["shown"]
            if m["deck"][a] == m["deck"][b]:
                m["done"] |= {a, b}
                m["shown"] = []
                self.snd.play("select")
                if len(m["done"]) == 16:
                    m["won"] = time.time() - m["start"]
                    score = max(10, 1000 - m["moves"] * 20 - int(m["won"]) * 2)
                    m["score"] = score
                    if self.record("memory", score):
                        self.toast("New best score!")
            else:
                m["hide_at"] = time.time() + 0.8

    def top_memory(self):
        m = self.memo
        if m["shown"] and m["hide_at"] and time.time() > m["hide_at"]:
            m["shown"], m["hide_at"] = [], 0
        secs = int((m["won"] or time.time() - m["start"]))
        self.paper(pygame.Rect(0, 0, 320, 240))
        self.score_bar("Memory", f"Moves {m['moves']}   Time {secs}s", f"Best {self.best('memory')}")
        if m["won"]:
            self.text("All pairs found!", self.f_big, self.color, center=(160, 110), shadow=WHITE)
            self.text(f"Score {m['score']}", self.f_mid, INK, center=(160, 150))
        else:
            self.text(f"{len(m['done']) // 2} of 8 pairs", self.f_big, self.color, center=(160, 110), shadow=WHITE)
            self.text("Tap two cards to flip them", self.f_mid, INK, center=(160, 150))

    def buttons_memory(self):
        out = [self.Button(self.memo_rect(i), "", (lambda i=i: self.memo_tap(i)), "invisible", sound="")
               for i in range(16)]
        if self.memo["won"]:
            out += self.bottom_bar([("Back", lambda: self.go("home"), "back"), ("Play again", self.open_memory, "select")])
        else:
            out.append(self.Button((112, 442, 96, 30), "Back", lambda: self.go("home"), "bar", sound="back"))
        return out

    def draw_memory(self):
        m = self.memo
        if m["won"]:
            return
        for i in range(16):
            r = self.memo_rect(i)
            face_up = i in m["shown"] or i in m["done"]
            if face_up:
                k = m["deck"][i]
                self.glossy(r, (246, 246, 250) if i not in m["done"] else (220, 240, 224), 6)
                self.icon_sharp(self.MEMO_ICONS[k], r.center, 26, self.MEMO_COLORS[k])
            else:
                self.glossy(r, self.color, 6)
                pygame.draw.rect(self.screen, mix(self.color, WHITE, 0.4), r.inflate(-14, -14), 2, border_radius=4)

    # ================================================= Snake
    SN_CELL, SN_W, SN_H = 16, 20, 12   # field on the top screen, below the bars

    def open_snake(self):
        self.sn = {"body": [(10, 6), (9, 6), (8, 6)], "dir": (1, 0), "next": (1, 0), "food": None,
                   "score": 0, "over": False, "step": 0.22, "t": time.time()}
        self.snake_food()
        self.go("snake")

    def snake_food(self):
        free = [(x, y) for x in range(self.SN_W) for y in range(self.SN_H) if (x, y) not in self.sn["body"]]
        self.sn["food"] = random.choice(free)

    def snake_turn(self, d):
        cur = self.sn["dir"]
        if (d[0] + cur[0], d[1] + cur[1]) != (0, 0):
            self.sn["next"] = d

    def snake_step(self):
        sn = self.sn
        if sn["over"] or time.time() - sn["t"] < sn["step"]:
            return
        sn["t"] = time.time()
        sn["dir"] = sn["next"]
        hx, hy = sn["body"][0]
        head = (hx + sn["dir"][0], hy + sn["dir"][1])
        if not (0 <= head[0] < self.SN_W and 0 <= head[1] < self.SN_H) or head in sn["body"]:
            sn["over"] = True
            self.snd.play("error")
            if self.record("snake", sn["score"]):
                self.toast("New best score!")
            return
        sn["body"].insert(0, head)
        if head == sn["food"]:
            sn["score"] += 1
            sn["step"] = max(0.08, sn["step"] * 0.95)
            self.snd.play("key")
            self.snake_food()
        else:
            sn["body"].pop()

    def top_snake(self):
        self.snake_step()
        sn = self.sn
        self.paper(pygame.Rect(0, 0, 320, 240))
        self.score_bar("Snake", f"Score {sn['score']}", f"Best {self.best('snake')}")
        field = pygame.Rect(0, 44, self.SN_W * self.SN_CELL, self.SN_H * self.SN_CELL)
        pygame.draw.rect(self.screen, (228, 240, 222), field)
        c = self.SN_CELL
        fx, fy = sn["food"]
        pygame.draw.circle(self.screen, (220, 50, 50), (fx * c + c // 2, field.y + fy * c + c // 2), c // 2 - 2)
        for i, (x, y) in enumerate(sn["body"]):
            col = mix((40, 160, 64), BLACK, 0.25) if i == 0 else (40, 160, 64)
            pygame.draw.rect(self.screen, col, (x * c + 1, field.y + y * c + 1, c - 2, c - 2), border_radius=4)
        if sn["over"]:
            box = pygame.Rect(70, 108, 180, 50)
            self.glossy(box, (246, 246, 250), 8)
            self.text("Game over", self.f_big, INK, center=box.center, shadow=WHITE)

    def buttons_snake(self):
        if self.sn["over"]:
            return self.bottom_bar([("Back", lambda: self.go("home"), "back"), ("Play again", self.open_snake, "select")])
        cx, cy, s = 160, 338, 52
        pad = [((cx - s // 2, cy - s - 30, s, s), (0, -1), "UP"), ((cx - s // 2, cy + 30, s, s), (0, 1), "DOWN"),
               ((cx - s - 40, cy - s // 2, s, s), (-1, 0), "LEFT"), ((cx + 40, cy - s // 2, s, s), (1, 0), "RIGHT")]
        out = [self.Button(r, name, (lambda d=d: self.snake_turn(d)), "key", sound="tap") for r, d, name in pad]
        out.append(self.Button((270, 444, 46, 30), "Back", lambda: self.go("home"), "key", sound="back"))
        return out

    def draw_snake(self):
        pass
