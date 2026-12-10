# -*- coding: utf-8 -*-
"""Снежная забава: реалистичные снежки, катание комов и тянка."""

import math
import random
import time
import tkinter as tk


class SnowPlay(tk.Toplevel):
    """Снежная забава: снежки, комы, тянка."""

    FLAKES = 150
    GRAV = 1500.0

    def __init__(self, master):
        super().__init__(master)
        self.title("simbet · снежная забава")
        self.configure(bg="#0b0516")
        self.geometry("1020x720")
        self.minsize(680, 480)

        bar = tk.Frame(self, bg="#240b3d")
        bar.pack(fill="x")

        tk.Label(bar, text="❄ Снежная забава", bg="#240b3d", fg="#f3e8ff",
                 font=("Segoe UI", 12, "bold")).pack(side="left", padx=(12, 14), pady=8)

        self.mode = tk.StringVar(value="build")
        tk.Label(bar, text="клик — снежок · зажми и кати — ком · 3 кома — снеговик",
                 bg="#240b3d", fg="#b9a3d6",
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 14))

        tk.Button(bar, text="👧 Тянка", command=self.spawn_random_girl,
                  bg="#7c3aed", fg="white", relief="flat", padx=10, pady=4,
                  activebackground="#8b5cf6", activeforeground="white",
                  font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
        tk.Button(bar, text="Очистить", command=self.rebuild,
                  bg="#2c1442", fg="#e9d5ff", relief="flat", padx=10, pady=4,
                  activebackground="#3b1d5e", activeforeground="white",
                  font=("Segoe UI", 9)).pack(side="left")
        tk.Button(bar, text="✕", command=self.destroy,
                  bg="#2c1442", fg="#e9d5ff", relief="flat", padx=10, pady=4,
                  activebackground="#3b1d5e", activeforeground="white",
                  font=("Segoe UI", 9)).pack(side="right", padx=10)

        self.hint = tk.Label(self, text="", bg="#0b0516", fg="#b9a3d6",
                             font=("Segoe UI", 9), anchor="w", justify="left")
        self.hint.pack(fill="x", padx=12, pady=(4, 2))

        self.canvas = tk.Canvas(self, bg="#0b0516", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_move)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<Configure>", self.on_resize)
        self.bind("<Escape>", lambda _e: self.destroy())

        self.flakes = []
        self.snowmen = []
        self.girls = []
        self.coms = []
        self.thrown = []
        self.extras = []
        self._held = None
        self._press = None
        self._mouse = (0, 0)
        self._cw, self._ch = 1000, 700
        self._job = None
        self._last = time.perf_counter()
        self.update_hint()
        self.after(80, self.rebuild)
        self.after(40, self.tick)

    # ------------------------------------------------------------------ фон
    def ground(self):
        return self._ch - 42

    def on_resize(self, event):
        if event.widget is not self.canvas:
            return
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.after(140, self.rebuild)

    def rebuild(self):
        self._job = None
        try:
            w = self.canvas.winfo_width()
            h = self.canvas.winfo_height()
        except Exception:
            return
        if w < 60 or h < 60:
            return
        self._cw, self._ch = w, h
        c = self.canvas
        c.delete("all")
        self.flakes, self.snowmen, self.girls = [], [], []
        self.coms, self.thrown, self.extras = [], [], []
        self._held = None
        self._press = None

        top = (11, 5, 22)
        bottom = (42, 11, 74)
        for y in range(0, h, 3):
            t = y / max(1, h - 1)
            r = int(top[0] * (1 - t) + bottom[0] * t)
            g = int(top[1] * (1 - t) + bottom[1] * t)
            b = int(top[2] * (1 - t) + bottom[2] * t)
            c.create_rectangle(0, y, w, y + 3,
                               fill="#%02x%02x%02x" % (r, g, b), outline="")

        srng = random.Random(7)
        for _ in range(120):
            x = srng.randint(0, w)
            y = srng.randint(0, max(1, h - 60))
            r = 1 if srng.random() < 0.85 else 2
            c.create_oval(x - r, y - r, x + r, y + r,
                          fill=srng.choice(("#ffffff", "#e9d5ff", "#c4b5fd")),
                          outline="")

        mx, my = w - 82, 74
        c.create_oval(mx - 48, my - 48, mx + 48, my + 48, fill="#2a0b4a", outline="")
        c.create_oval(mx - 34, my - 34, mx + 34, my + 34, fill="#f5f0ff", outline="")
        for cdx, cdy, cr in ((-10, -8, 7), (12, 6, 5), (-2, 14, 4)):
            c.create_oval(mx + cdx - cr, my + cdy - cr,
                          mx + cdx + cr, my + cdy + cr,
                          fill="#ded7f0", outline="")

        gy = self.ground()
        c.create_polygon(0, gy - 8, w * 0.25, gy - 26, w * 0.55, gy - 12,
                         w * 0.8, gy - 28, w, gy - 10, w, gy, 0, gy,
                         fill="#3b1470", outline="")

        pts = [0, gy]
        x = 0
        grng = random.Random(11)
        while x < w:
            pts += [x, gy - grng.randint(0, 9)]
            x += 42
        pts += [w, gy, w, h, 0, h]
        c.create_polygon(pts, fill="#e9e6f5", outline="")

        frng = random.Random()
        for _ in range(self.FLAKES):
            r = frng.choice((1, 1, 2, 2, 3))
            fx = frng.randint(0, w)
            fy = frng.randint(0, h)
            item = c.create_oval(fx - r, fy - r, fx + r, fy + r,
                                 fill=frng.choice(("#ffffff", "#e9d5ff", "#ddd6fe")),
                                 outline="")
            self.flakes.append({
                "id": item, "x": fx, "y": fy, "r": r,
                "phase": frng.random() * 6.28,
                "vy": frng.uniform(0.8, 2.8),
            })

    # ------------------------------------------------------------- действия
    def update_hint(self):
        self.hint.configure(
            text="Клик — снежок. Зажми и веди по снегу — ком растёт; ком можно поднять и переносить по воздуху.\n"
                 "3 кома друг на друга — снеговик.")

    def _safe_delete(self, item):
        try:
            self.canvas.delete(item)
        except Exception:
            pass

    # ------------------------------------------------------------------ комы
    def add_com(self, x, y, r):
        x = min(max(x, r + 2), self._cw - r - 2)
        y = min(max(y, r + 2), self.ground() - r)
        item = self.canvas.create_oval(x - r, y - r, x + r, y + r,
                                       fill="#fbfaff", outline="#d7cfee")
        c = {"item": item, "x": x, "y": y, "r": r, "vx": 0.0, "vy": 0.0,
             "state": "held", "support": None, "rolling": False}
        self.coms.append(c)
        return c

    def draw_com(self, c):
        r = c["r"]
        x, y = c["x"], c["y"]
        try:
            self.canvas.coords(c["item"], x - r, y - r, x + r, y + r)
            if c["state"] in ("held", "fall"):
                self.canvas.tag_raise(c["item"])
        except Exception:
            pass

    def com_at(self, x, y):
        for c in reversed(self.coms):
            if c["state"] == "gone":
                continue
            if math.hypot(x - c["x"], y - c["y"]) <= c["r"] + 6:
                return c
        return None

    # ---------------------------------------------------------------- мышь
    def on_press(self, event):
        self._mouse = (event.x, event.y)
        hit = self.com_at(event.x, event.y)
        if hit:
            self._grab(hit, event.x, event.y)
            return

        c = self.add_com(event.x, event.y, 10)
        c["fresh"] = True
        c["rolling"] = event.y > self.ground() - 110
        if c["rolling"]:
            c["y"] = self.ground() - c["r"]
        self._held = c
        self._press = {"x": event.x, "y": event.y, "mx": event.x, "my": event.y,
                       "moved": 0.0, "t": time.perf_counter()}
        self.draw_com(c)

    def _grab(self, c, x, y):
        c["state"] = "held"
        c["rolling"] = False
        c["fresh"] = False
        c["offx"] = c["x"] - x
        c["offy"] = c["y"] - y
        for o in self.coms:
            if o.get("support") is c:
                o["support"] = None
                o["state"] = "fall"
                o["vy"] = 0.0
        c["support"] = None
        self._held = c
        self._press = {"x": x, "y": y, "mx": x, "my": y,
                       "moved": 0.0, "t": time.perf_counter()}

    def on_move(self, event):
        x, y = event.x, event.y
        self._mouse = (x, y)
        c = self._held
        if not c:
            return
        if self._press:
            dx = x - self._press["mx"]
            dy = y - self._press["my"]
            self._press["moved"] += math.hypot(dx, dy)
            self._press["mx"], self._press["my"] = x, y
            if c.get("rolling") and y > self.ground() - 150:
                c["r"] = min(44.0, c["r"] + math.hypot(dx, dy) * 0.15)
        c["x"] = x + c.get("offx", 0)
        c["y"] = y + c.get("offy", 0)
        c["x"] = min(max(c["x"], c["r"] + 2), self._cw - c["r"] - 2)
        c["y"] = min(max(c["y"], c["r"] + 2), self.ground() - c["r"])
        self.draw_com(c)

    def on_release(self, event):
        c = self._held
        press = self._press
        self._held = None
        self._press = None
        if not c:
            return
        moved = press.get("moved", 0.0) if press else 999.0
        if c.get("fresh") and moved < 7.0 and c.get("r", 0) <= 11.5:
            # быстрый клик по снегу — не лепим ком, а кидаем снежок
            c["state"] = "gone"
            self._safe_delete(c["item"])
            self.coms = [o for o in self.coms if o is not c]
            self.throw(event.x, event.y)
            return
        c["fresh"] = False
        c["rolling"] = False
        c.pop("offx", None)
        c.pop("offy", None)
        c["state"] = "fall"
        c["vx"] = 0.0
        c["vy"] = 0.0
        if c["y"] + c["r"] >= self.ground():
            c["y"] = self.ground() - c["r"]
            c["state"] = "rest"
            self.draw_com(c)
            self._check_stack(c)

    # --------------------------------------------------------------- снежки
    def throw(self, tx, ty):
        gy = self.ground()
        x0, y0 = self._cw // 2, gy - 12
        dx, dy = tx - x0, ty - y0
        dist = math.hypot(dx, dy)
        T = max(0.45, min(0.95, dist / 900.0))
        vx = dx / T
        vy = dy / T - 0.5 * self.GRAV * T
        r = 6.5
        item = self.canvas.create_oval(x0 - r, y0 - r, x0 + r, y0 + r,
                                       fill="#ffffff", outline="#d7cfee")
        dot = self.canvas.create_oval(x0 - 2.6, y0 - 2.6, x0 + 1.4, y0 + 1.4,
                                      fill="#e9e4f8", outline="")
        shadow = self.canvas.create_oval(x0 - 8, gy - 3, x0 + 8, gy + 3,
                                         fill="#cfc6e8", outline="")
        self.thrown.append({"x": x0, "y": y0, "vx": vx, "vy": vy, "r": r,
                             "item": item, "dot": dot, "shadow": shadow,
                             "life": 0.0, "T": T, "spin": 0.0,
                             "sd": random.uniform(-16, 16), "trail": 0.0})

    def _draw_ball(self, b):
        r = b["r"]
        x, y = b["x"], b["y"]
        self.canvas.coords(b["item"], x - r, y - r, x + r, y + r)
        dx = math.cos(b["spin"]) * r * 0.45
        dy = math.sin(b["spin"]) * r * 0.45
        self.canvas.coords(b["dot"], x + dx - r * 0.28, y + dy - r * 0.28,
                           x + dx + r * 0.28, y + dy + r * 0.28)
        gy = self.ground()
        sw = max(4.0, 10 - (gy - y) * 0.02)
        self.canvas.coords(b["shadow"], x - sw, gy - 2, x + sw, gy + 3)

    def _splat(self, x, y):
        for _ in range(12):
            ang = random.uniform(0, 6.283)
            dist = random.uniform(2, 22)
            r = random.uniform(1.2, 3.6)
            px = x + math.cos(ang) * dist
            py = y + math.sin(ang) * dist * 0.7
            it = self.canvas.create_oval(px - r, py - r, px + r, py + r,
                                         fill="#ffffff", outline="")
            self.extras.append(it)
            self.after(random.randint(350, 600), lambda i=it: self._safe_delete(i))
        puff = self.canvas.create_oval(x - 9, y - 9, x + 9, y + 9,
                                       fill="#ffffff", outline="")
        self.extras.append(puff)
        self.after(90, lambda i=puff: self._safe_delete(i))

    def _puff(self, x, y):
        it = self.canvas.create_oval(x - 10, y - 10, x + 10, y + 10,
                                     fill="#ffffff", outline="")
        self.extras.append(it)
        self.after(140, lambda i=it: self._safe_delete(i))

    def _sparkle(self, x, y, count=6):
        for _ in range(count):
            dx = random.uniform(-42, 42)
            dy = random.uniform(-42, 42)
            it = self.canvas.create_text(x + dx, y + dy, text="✦",
                                         fill=random.choice(("#f0abfc", "#fbbf24", "#ffffff")),
                                         font=("Segoe UI Symbol", random.randint(9, 15)))
            self.extras.append(it)
            self.after(random.randint(500, 900), lambda i=it: self._safe_delete(i))

    def _impact(self, b):
        x, y = b["x"], b["y"]
        for sm in self.snowmen:
            if sm.get("gone"):
                continue
            if abs(x - sm["x"]) <= sm["half"] and sm["top"] <= y <= sm["gy"]:
                sm["until"] = time.perf_counter() + 0.7
                break
        for g in self.girls:
            if abs(x - g["x"]) <= 46 * g["s"] and y >= self.ground() - 195 * g["s"]:
                self._sparkle(x, y, 5)
                break
        self._splat(x, y)
        if y >= self.ground() - 14:
            stain = self.canvas.create_oval(x - 18, self.ground() - 5,
                                            x + 18, self.ground() + 7,
                                            fill="#fbfaff", outline="")
            self.extras.append(stain)
            self.after(1800, lambda i=stain: self._safe_delete(i))

    # --------------------------------------------------------------- тянка
    def spawn_random_girl(self):
        if self._cw < 180:
            return
        self._make_girl_at(random.randint(90, self._cw - 90))

    def spawn_random_snowman(self):
        # оставлено для совместимости: теперь ставит тянку
        self.spawn_random_girl()

    def _make_snowman_at(self, x):
        s = random.uniform(0.85, 1.15)
        gy = self.ground()
        b, m, hd = 32 * s, 24 * s, 17 * s
        cy1 = gy - b
        cy2 = cy1 - b - m + 4 * s
        cy3 = cy2 - m - hd + 4 * s
        c = self.canvas
        items = []

        def oval(cx, cy, rr, fill="#f7f4ff", outline="#cfc6e8"):
            items.append(c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                                       fill=fill, outline=outline, width=1))

        items.append(c.create_oval(x - b * 1.15, gy - 6, x + b * 1.15, gy + 6,
                                   fill="#cfc6e8", outline=""))
        oval(x, cy1, b)
        oval(x, cy2, m)
        oval(x, cy3, hd)

        for dx in (-6 * s, 6 * s):
            items.append(c.create_oval(x + dx - 2 * s, cy3 - 5 * s,
                                       x + dx + 2 * s, cy3 - s,
                                       fill="#2b1240", outline=""))
        items.append(c.create_polygon(x + hd * 0.3, cy3 - 1 * s,
                                      x + hd * 1.9, cy3 + 2 * s,
                                      x + hd * 0.3, cy3 + 4 * s,
                                      fill="#f59e0b", outline=""))
        for dy in (-4, 5, 14):
            items.append(c.create_oval(x - 2 * s, cy2 + dy * s - 2 * s,
                                       x + 2 * s, cy2 + dy * s + 2 * s,
                                       fill="#6d28d9", outline=""))
        items.append(c.create_rectangle(x - hd * 0.9, cy3 - hd * 1.7,
                                        x + hd * 0.9, cy3 - hd * 1.0,
                                        fill="#3b0764", outline=""))
        items.append(c.create_rectangle(x - hd * 1.5, cy3 - hd * 1.05,
                                        x + hd * 1.5, cy3 - hd * 0.65,
                                        fill="#3b0764", outline=""))
        items.append(c.create_line(x - m, cy2, x - m * 2.3, cy2 - 16 * s,
                                   fill="#8b5a2b", width=2))
        items.append(c.create_line(x + m, cy2, x + m * 2.3, cy2 - 10 * s,
                                   fill="#8b5a2b", width=2))

        sm = {"items": items, "x": x, "gy": gy, "s": s, "b": b,
              "half": b * 1.15, "top": cy3 - hd, "fed": 0,
              "until": 0.0, "prev": 0.0, "gone": False}
        self.snowmen.append(sm)
        return sm

    # ---------------------------------------------------------------- девка
    def _make_girl_at(self, x, scale=None, frame=False):
        s = scale if scale else random.uniform(0.95, 1.15)
        gy = self.ground()
        c = self.canvas
        items = []

        def poly(pts, fill, outline=""):
            items.append(c.create_polygon(*pts, fill=fill, outline=outline))

        def oval(cx, cy, rx, ry, fill, outline="", width=1):
            items.append(c.create_oval(cx - rx, cy - ry, cx + rx, cy + ry,
                                       fill=fill, outline=outline, width=width))

        def rect(x1, y1, x2, y2, fill, outline=""):
            items.append(c.create_rectangle(x1, y1, x2, y2, fill=fill, outline=outline))

        def line(*pts, fill, width=2):
            items.append(c.create_line(*pts, fill=fill, width=width))

        if frame:
            # рамка «фотографии» — пасхалка без подписей
            rect(x - 63 * s, gy - 210 * s, x + 69 * s, gy + 10 * s, "#07030d")
            rect(x - 67 * s, gy - 216 * s, x + 65 * s, gy + 6 * s, "#ede4ff")
            rect(x - 60 * s, gy - 209 * s, x + 60 * s, gy - 3 * s, "#2b1240")

        head_cy = gy - 160 * s
        head_r = 30 * s
        hair = "#3b2417"
        hair2 = "#5a3421"
        orange = "#f97316"
        orange2 = "#fb923c"
        dark = "#241033"

        # ножки и сапожки
        rect(x - 17 * s, gy - 46 * s, x - 4 * s, gy - 8 * s, "#1b0f2b")
        rect(x + 4 * s, gy - 46 * s, x + 17 * s, gy - 8 * s, "#1b0f2b")
        rect(x - 21 * s, gy - 12 * s, x - 2 * s, gy, dark)
        rect(x + 2 * s, gy - 12 * s, x + 21 * s, gy, dark)
        rect(x - 21 * s, gy - 3 * s, x - 2 * s, gy, orange)
        rect(x + 2 * s, gy - 3 * s, x + 21 * s, gy, orange)

        # юбка
        poly([x - 22 * s, gy - 54 * s, x - 16 * s, gy - 78 * s,
              x + 16 * s, gy - 78 * s, x + 22 * s, gy - 54 * s], "#2b1240")
        line(x - 22 * s, gy - 54 * s, x + 22 * s, gy - 54 * s,
             fill=orange, width=2)
        line(x - 7 * s, gy - 77 * s, x - 9 * s, gy - 55 * s,
             fill="#3d1a56", width=1)
        line(x + 7 * s, gy - 77 * s, x + 9 * s, gy - 55 * s,
             fill="#3d1a56", width=1)

        # куртка
        poly([x - 24 * s, gy - 76 * s, x - 30 * s, gy - 122 * s,
              x + 30 * s, gy - 122 * s, x + 24 * s, gy - 76 * s], orange)
        rect(x - 26 * s, gy - 84 * s, x + 26 * s, gy - 78 * s, "#2b1240")
        line(x, gy - 120 * s, x, gy - 78 * s, fill="#c2410c", width=2)
        poly([x - 20 * s, gy - 121 * s, x - 7 * s, gy - 133 * s,
              x + 7 * s, gy - 133 * s, x + 20 * s, gy - 121 * s,
              x, gy - 113 * s], dark)

        # шарф
        rect(x - 19 * s, gy - 130 * s, x + 19 * s, gy - 116 * s, "#fbbf24")
        rect(x + 8 * s, gy - 120 * s, x + 18 * s, gy - 94 * s, "#fbbf24")
        line(x - 8 * s, gy - 122 * s, x + 14 * s, gy - 122 * s,
             fill="#f59e0b", width=2)
        line(x + 11 * s, gy - 108 * s, x + 16 * s, gy - 108 * s,
             fill="#f59e0b", width=2)

        # рукава и рукавички
        line(x - 28 * s, gy - 118 * s, x - 42 * s, gy - 92 * s,
             fill=dark, width=10 * s)
        oval(x - 44 * s, gy - 88 * s, 6 * s, 6 * s, orange)
        line(x + 28 * s, gy - 118 * s, x + 48 * s, gy - 136 * s,
             fill=dark, width=10 * s)
        line(x + 48 * s, gy - 136 * s, x + 56 * s, gy - 156 * s,
             fill=dark, width=9 * s)
        oval(x + 57 * s, gy - 161 * s, 6 * s, 6 * s, orange)
        items.append(c.create_arc(x - 66 * s, gy - 172 * s, x - 44 * s, gy - 150 * s,
                                  start=40, extent=110, style="arc",
                                  outline=orange2, width=2))

        # шея
        rect(x - 7 * s, gy - 140 * s, x + 7 * s, gy - 122 * s, "#ffe0c9")

        # длинные волосы сзади
        oval(x, head_cy - 2 * s, head_r * 1.24, head_r * 1.1, hair)
        poly([x - head_r * 1.15, head_cy - 4 * s, x - head_r * 1.6, gy - 116 * s,
              x - head_r * 0.85, gy - 102 * s, x - head_r * 0.45, head_cy + 12 * s], hair)
        poly([x + head_r * 1.15, head_cy - 4 * s, x + head_r * 1.6, gy - 112 * s,
              x + head_r * 0.9, gy - 100 * s, x + head_r * 0.45, head_cy + 12 * s], hair)
        poly([x - head_r * 1.25, gy - 128 * s, x - head_r * 1.5, gy - 108 * s,
              x - head_r * 1.05, gy - 104 * s, x - head_r * 0.95, gy - 124 * s], orange2)
        poly([x + head_r * 1.2, gy - 124 * s, x + head_r * 1.45, gy - 106 * s,
              x + head_r * 1.02, gy - 102 * s, x + head_r * 0.92, gy - 120 * s], orange2)

        # лицо
        oval(x, head_cy, head_r, head_r * 0.98, "#ffe0c9")
        oval(x, head_cy + 18 * s, head_r * 0.62, head_r * 0.42, "#ffd6b8")

        # глаза
        for ex in (-11 * s, 11 * s):
            oval(x + ex, head_cy + 2 * s, 7 * s, 8.5 * s, "#ffffff", "#2b1240", 1)
            oval(x + ex, head_cy + 3 * s, 5 * s, 6.2 * s, "#f59e0b")
            oval(x + ex, head_cy + 3.5 * s, 2.6 * s, 3.4 * s, "#2b1240")
            oval(x + ex - 1.7 * s, head_cy + 0.5 * s, 1.5 * s, 1.7 * s, "#ffffff")
            line(x + ex - 7 * s, head_cy - 5 * s, x + ex + 5 * s, head_cy - 6.5 * s,
                 fill="#2b1240", width=2)
            line(x + ex + 5 * s, head_cy - 6.5 * s, x + ex + 8 * s, head_cy - 9 * s,
                 fill="#2b1240", width=2)

        # брови
        line(x - 17 * s, head_cy - 12 * s, x - 6 * s, head_cy - 13.5 * s,
             fill=hair, width=2)
        line(x + 6 * s, head_cy - 13.5 * s, x + 17 * s, head_cy - 12 * s,
             fill=hair, width=2)

        # румянец и улыбка
        oval(x - 19 * s, head_cy + 11 * s, 5.5 * s, 3 * s, "#fda4af")
        oval(x + 19 * s, head_cy + 11 * s, 5.5 * s, 3 * s, "#fda4af")
        items.append(c.create_arc(x - 6 * s, head_cy + 8 * s, x + 6 * s,
                                  head_cy + 19 * s, start=200, extent=140,
                                  style="arc", outline="#b45309", width=2))

        # чёлка и пряди
        poly([x - head_r * 1.02, head_cy - 6 * s, x - head_r * 0.8, head_cy - 27 * s,
              x, head_cy - 33 * s, x + head_r * 0.8, head_cy - 27 * s,
              x + head_r * 1.02, head_cy - 6 * s, x + head_r * 0.62, head_cy - 12 * s,
              x + head_r * 0.18, head_cy - 3 * s, x - head_r * 0.2, head_cy - 14 * s,
              x - head_r * 0.62, head_cy - 4 * s], hair)
        poly([x - head_r * 0.95, head_cy - 20 * s, x - head_r * 0.35, head_cy - 30 * s,
              x - head_r * 0.15, head_cy - 10 * s, x - head_r * 0.55, head_cy - 6 * s],
             hair2)
        line(x - head_r * 0.95, head_cy + 4 * s, x - head_r * 1.3, head_cy + 30 * s,
             fill=orange, width=3)
        line(x + head_r * 0.95, head_cy + 4 * s, x + head_r * 1.28, head_cy + 26 * s,
             fill=orange, width=3)

        # заколка
        poly([x - 24 * s, head_cy - 28 * s, x - 15 * s, head_cy - 25 * s,
              x - 18 * s, head_cy - 16 * s, x - 27 * s, head_cy - 19 * s], orange)
        line(x - 22 * s, head_cy - 25 * s, x - 24 * s, head_cy - 19 * s,
             fill="#c2410c", width=1)

        for dx, dy in ((-52, -150), (48, -164), (0, -188)):
            items.append(c.create_text(x + dx * s, gy + dy * s, text="✦",
                                       fill="#f0abfc",
                                       font=("Segoe UI Symbol", int(10 * s))))

        g = {"items": items, "x": x, "s": s}
        self.girls.append(g)
        return g

    # ------------------------------------------------------------ стек / морф
    def _chain(self, c):
        nodes = {id(o): o for o in self.coms}
        seen = set()
        todo = [c]
        while todo:
            n = todo.pop()
            if id(n) not in nodes or id(n) in seen:
                continue
            seen.add(id(n))
            sup = n.get("support")
            if sup is not None and id(sup) in nodes:
                todo.append(sup)
            for o in self.coms:
                if o.get("support") is n:
                    todo.append(o)
        return [o for o in self.coms if id(o) in seen]

    def _check_stack(self, c):
        group = self._chain(c)
        n = len(group)
        if n >= 4:
            self._morph_secret(group)
        elif n >= 3:
            self._morph_snowman(group)

    def _drop_group(self, group):
        for o in group:
            o["state"] = "gone"
            self._safe_delete(o["item"])
        self.coms = [o for o in self.coms if o["state"] != "gone"]

    def _morph_snowman(self, group):
        x = sum(o["x"] for o in group) / len(group)
        self._drop_group(group)
        self._make_snowman_at(x)
        self._sparkle(x, self.ground() - 70, 6)

    def _morph_girl(self, group):
        x = sum(o["x"] for o in group) / len(group)
        self._drop_group(group)
        self._make_girl_at(x)
        self._sparkle(x, self.ground() - 100, 10)

    def _morph_secret(self, group):
        # секретная пасхалка на 4 кома — без подписей
        x = sum(o["x"] for o in group) / len(group)
        self._drop_group(group)
        self._sparkle(x, self.ground() - 150, 16)
        self._make_girl_at(x, scale=1.75, frame=True)

    def _absorb_ball(self, sm, c):
        px, py = c["x"], c["y"]
        c["state"] = "gone"
        self._safe_delete(c["item"])
        self.coms = [o for o in self.coms if o is not c]
        sm["fed"] = sm.get("fed", 0) + 1
        self._puff(px, py)
        if sm["fed"] >= 2:
            self._replace_with_girl(sm)

    def _replace_with_girl(self, sm):
        sm["gone"] = True
        for it in sm["items"]:
            self._safe_delete(it)
        self.snowmen = [s for s in self.snowmen if s is not sm]
        self._make_girl_at(sm["x"])
        self._sparkle(sm["x"], self.ground() - 100, 12)

    # ---------------------------------------------------------------- цикл
    def tick(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        now = time.perf_counter()
        dt = min(0.05, now - self._last)
        self._last = now
        w, h = self._cw, self._ch

        for f in self.flakes:
            f["y"] += f["vy"] * dt * 60
            f["phase"] += 0.09
            fx = f["x"] + math.sin(f["phase"]) * 7
            try:
                self.canvas.coords(f["id"], fx - f["r"], f["y"] - f["r"],
                                   fx + f["r"], f["y"] + f["r"])
            except Exception:
                pass
            if f["y"] > h + 4:
                f["y"] = -4
                f["x"] = random.randint(0, max(1, w))

        alive = []
        for b in self.thrown:
            b["life"] += dt
            b["vy"] += self.GRAV * dt
            b["x"] += b["vx"] * dt
            b["y"] += b["vy"] * dt
            b["spin"] += b["sd"] * dt
            self._draw_ball(b)
            b["trail"] -= dt
            if b["trail"] <= 0:
                b["trail"] = 0.04
                tr = self.canvas.create_oval(b["x"] - 1.6, b["y"] - 1.6,
                                             b["x"] + 1.6, b["y"] + 1.6,
                                             fill="#efeafc", outline="")
                self.extras.append(tr)
                self.after(200, lambda i=tr: self._safe_delete(i))
            hit = b["y"] + b["r"] >= self.ground()
            if b["life"] >= b["T"] or hit:
                self._impact(b)
                self._safe_delete(b["item"])
                self._safe_delete(b["dot"])
                self._safe_delete(b["shadow"])
            else:
                alive.append(b)
        self.thrown = alive

        for c in list(self.coms):
            if c["state"] == "gone":
                continue
            if c["state"] != "fall":
                self.draw_com(c)
                continue
            py = c["y"]
            c["vy"] = min(c["vy"] + self.GRAV * dt, 2600)
            c["y"] += c["vy"] * dt
            c["x"] += c["vx"] * dt
            landed = False
            absorbed = False
            gnd = self.ground()

            # столкновение с другими комами (учёт «проскока» за кадр)
            if c["vy"] > 0:
                for o in self.coms:
                    if o is c or o["state"] != "rest":
                        continue
                    if abs(c["x"] - o["x"]) < (c["r"] + o["r"]) * 0.7:
                        top = o["y"] - o["r"]
                        crossed = (py + c["r"] <= top + 0.5
                                   and c["y"] + c["r"] >= top)
                        if crossed and c["y"] < o["y"]:
                            c["y"] = top - c["r"] * 0.9
                            c["vx"] = c["vy"] = 0.0
                            c["state"] = "rest"
                            c["support"] = o
                            landed = True
                            break

            # снеговик «съедает» ком, упавший ему на голову
            if not landed and c["vy"] > 0:
                for sm in list(self.snowmen):
                    if sm.get("gone"):
                        continue
                    if (abs(c["x"] - sm["x"]) <= sm["half"]
                            and c["y"] + c["r"] >= sm["top"]
                            and c["y"] < sm["top"] + sm["b"] * 1.1):
                        self._absorb_ball(sm, c)
                        absorbed = True
                        landed = True
                        break

            if not landed and c["y"] + c["r"] >= gnd:
                c["y"] = gnd - c["r"]
                c["vx"] = c["vy"] = 0.0
                c["state"] = "rest"
                landed = True

            if absorbed:
                continue
            self.draw_com(c)
            if landed:
                self._check_stack(c)

        for sm in self.snowmen:
            if sm.get("gone"):
                continue
            if sm["until"] > now:
                dx = math.sin(now * 30) * 5
                d = dx - sm["prev"]
                for it in sm["items"]:
                    try:
                        self.canvas.move(it, d, 0)
                    except Exception:
                        pass
                sm["prev"] = dx
            elif sm["prev"]:
                for it in sm["items"]:
                    try:
                        self.canvas.move(it, -sm["prev"], 0)
                    except Exception:
                        pass
                sm["prev"] = 0.0

        self.after(40, self.tick)
