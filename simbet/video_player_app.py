# -*- coding: utf-8 -*-
"""
Конвертер видео в ASCII-арт.

Кидаешь видео (и при желании отдельный файл со звуком) -> приложение
собирает готовый скрипт play.py. Запускаешь его в cmd, и видео рисуется
символами прямо в окне консоли, а звук играет параллельно.

Три режима:
  1 — весь кадр (фон + объект) превращается в символы;
  2 — в символы превращается только фон, а главный объект остаётся
      пустым, поэтому его силуэт виден за счёт символов фона;
  3 — «Классика 2»: главный (движущийся) объект рисуется символами,
      а всё остальное — фон — остаётся пустым.

Запуск приложения:   python video_player_app.py
Зависимости:         pygame-ce, opencv-python, numpy, tkinterdnd2, imageio-ffmpeg
"""

import math
import os
import random
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from snowplay import SnowPlay

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except Exception:
    HAS_DND = False
    TkinterDnD = None
    DND_FILES = None

VIDEO_EXT = {
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v",
    ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".m2ts",
}
AUDIO_EXT = {
    ".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac",
    ".wma", ".opus", ".aiff", ".aif",
}

RAMP_PRESETS = {
    "Классика   .:-=+*#%@": " .:-=+*#%@",
    "Детально   .'`^\",:;Il!i~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$":
        " .'`^\",:;Il!i~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$",
    "Блоки   ░▒▓█": " ░▒▓█",
    "Инверт   @%#*+=-:. ": "@%#*+=-:. ",
    "Только @   @": " @",
}
DEFAULT_RAMP_LABEL = "Классика   .:-=+*#%@"

APP_BG = "#12081f"
PANEL_BG = "#241036"
PANEL_BG2 = "#2c1442"
TEXT = "#f3e8ff"
MUTED = "#b9a3d6"
ACCENT = "#c084fc"
ACCENT_DARK = "#7c3aed"
OK_COLOR = "#a78bfa"
WARN_COLOR = "#fbbf24"
ZONE_BORDER = "#4b2b6e"
ENTRY_BG = "#2a1440"
CODE_BG = "#0f0619"

# Единый фон на всё окно: один вертикальный градиент от фиолетового к ночному.
GRAD_TOP = (43, 15, 77)      # #2b0f4d
GRAD_BOTTOM = (11, 5, 22)    # #0b0516


def gradient_color(t):
    t = max(0.0, min(1.0, t))
    return (
        int(GRAD_TOP[0] + (GRAD_BOTTOM[0] - GRAD_TOP[0]) * t),
        int(GRAD_TOP[1] + (GRAD_BOTTOM[1] - GRAD_TOP[1]) * t),
        int(GRAD_TOP[2] + (GRAD_BOTTOM[2] - GRAD_TOP[2]) * t),
    )


def gradient_hex(t):
    r, g, b = gradient_color(t)
    return "#%02x%02x%02x" % (r, g, b)

# ---------------------------------------------------------------------------
# Шаблон итогового play.py.  Плейсхолдеры __VIDEO__ / __AUDIO__ / __MODE__ /
# __RAMP__ подставляются при генерации.  Строка специально НЕ f-string,
# чтобы не трогать { } и %.
# ---------------------------------------------------------------------------
TEMPLATE = r'''# -*- coding: utf-8 -*-
"""
Консольный ASCII-плеер, сгенерированный конвертером видео в ASCII-арт.

Режим 1: весь кадр рисуется символами.
Режим 2: символы рисуют фон, а главный объект остаётся пустым —
         его силуэт виден только за счёт символов фона.
Режим 3 («Классика 2»): символами рисуется только главный (движущийся)
         объект, а фон остаётся пустым.

Запуск:  python play.py
Выход:   Ctrl+C
"""

import os
import subprocess
import sys
import time
import tempfile

VIDEO = r"__VIDEO__"
AUDIO = __AUDIO__          # путь к отдельному аудио или None
MODE = __MODE__            # 1 = весь кадр, 2 = фон символами, 3 = объект символами
RAMP = __RAMP__            # символы от тёмного к светлому
CELL_ASPECT = 2.0          # высота символа консоли примерно вдвое больше ширины
SHOW_STATUS = True
OBJ_THRESHOLD = 24         # чувствительность маски объекта (0..255)

PLAYABLE = {".mp3", ".ogg", ".wav", ".flac"}
BLANK = ord(" ")


def fail(msg):
    print()
    print("ОШИБКА:", msg)
    print()
    try:
        input("Нажмите Enter, чтобы закрыть...")
    except EOFError:
        pass
    sys.exit(1)


try:
    import numpy as np
    import cv2
except ImportError:
    fail("нужны opencv-python и numpy.  Выполните:  pip install opencv-python numpy")


def find_ffmpeg():
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    from shutil import which
    return which("ffmpeg")


def _ffmpeg_to_wav(src, tag):
    ff = find_ffmpeg()
    if not ff:
        return None
    dst = os.path.join(tempfile.gettempdir(), "vpg_%s_%d.wav" % (tag, os.getpid()))
    cmd = [ff, "-y", "-loglevel", "error", "-i", src, "-vn",
           "-ac", "2", "-ar", "44100", dst]
    try:
        r = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        return None
    if r.returncode == 0 and os.path.isfile(dst) and os.path.getsize(dst) > 44:
        return dst
    return None


def prepare_audio():
    """Возвращает (путь к звуку, временный_ли файл)."""
    path = AUDIO
    if path and os.path.isfile(path):
        if os.path.splitext(path)[1].lower() in PLAYABLE:
            return path, False
        tmp = _ffmpeg_to_wav(path, "conv")
        if tmp:
            return tmp, True
    tmp = _ffmpeg_to_wav(VIDEO, "fromvideo")
    if tmp:
        return tmp, True
    return None, False


class Audio:
    def __init__(self, path):
        self.ok = False
        self.pg = None
        if not path:
            return
        try:
            import pygame
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=1024)
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
            self.pg = pygame
            self.ok = True
        except Exception as exc:
            print("Звук недоступен:", exc)

    def ms(self):
        if not self.ok:
            return None
        pos = self.pg.mixer.music.get_pos()
        return pos if pos >= 0 else None

    def stop(self):
        if self.ok:
            try:
                self.pg.mixer.music.stop()
            except Exception:
                pass
            try:
                self.pg.mixer.quit()
            except Exception:
                pass


class WinConsole:
    """Быстрый рендер через WriteConsoleOutputW: ~30+ FPS в cmd."""

    ATTR = 0x0007          # светло-серый на чёрном
    SPACE = 0x20 | (ATTR << 16)

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        class COORD(ctypes.Structure):
            _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

        class SMALL_RECT(ctypes.Structure):
            _fields_ = [("Left", ctypes.c_short), ("Top", ctypes.c_short),
                        ("Right", ctypes.c_short), ("Bottom", ctypes.c_short)]

        class CSBI(ctypes.Structure):
            _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD),
                        ("wAttributes", wintypes.WORD), ("srWindow", SMALL_RECT),
                        ("dwMaximumWindowSize", COORD)]

        class CURSOR(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("bVisible", wintypes.BOOL)]

        self.ct = ctypes
        self.COORD, self.SMALL_RECT, self.CSBI, self.CURSOR = COORD, SMALL_RECT, CSBI, CURSOR
        self.k32 = ctypes.windll.kernel32
        self.h = self.k32.GetStdHandle(-11)
        self.k32.WriteConsoleOutputW.argtypes = [
            wintypes.HANDLE, ctypes.c_void_p, COORD, COORD,
            ctypes.POINTER(SMALL_RECT)]
        self.k32.GetConsoleScreenBufferInfo.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(CSBI)]
        self.reload()
        self.buf = np.full((self.rows, self.cols), self.SPACE, dtype=np.uint32)
        self.set_cursor(False)

    def reload(self):
        info = self.CSBI()
        if not self.k32.GetConsoleScreenBufferInfo(self.h, self.ct.byref(info)):
            raise OSError("нет консоли")
        self.cols = max(20, info.srWindow.Right - info.srWindow.Left + 1)
        self.rows = max(10, info.srWindow.Bottom - info.srWindow.Top + 1)

    def maybe_resize(self):
        old = (self.cols, self.rows)
        try:
            self.reload()
        except Exception:
            return False
        if (self.cols, self.rows) == old:
            return False
        self.buf = np.full((self.rows, self.cols), self.SPACE, dtype=np.uint32)
        return True

    def set_cursor(self, visible):
        ci = self.CURSOR()
        ci.dwSize = 20
        ci.bVisible = visible
        self.k32.SetConsoleCursorInfo(self.h, self.ct.byref(ci))

    def _blit(self):
        size = self.COORD(self.cols, self.rows)
        origin = self.COORD(0, 0)
        region = self.SMALL_RECT(0, 0, self.cols - 1, self.rows - 1)
        self.k32.WriteConsoleOutputW(self.h, self.buf.tobytes(), size, origin,
                                     self.ct.byref(region))

    def draw(self, grid, status, x, y):
        buf = self.buf
        buf[:, :] = self.SPACE
        gh, gw = grid.shape
        if gw and gh:
            buf[y:y + gh, x:x + gw] = grid.astype(np.uint32) | (self.ATTR << 16)
        self._status(status)
        self._blit()

    def _status(self, status):
        if not status:
            return
        row = self.rows - 1
        self.buf[row, :] = self.SPACE
        n = min(len(status), self.cols)
        chars = np.frombuffer(status[:n].encode("utf-16-le"), dtype=np.uint16)
        self.buf[row, :n] = chars.astype(np.uint32) | (self.ATTR << 16)

    def close(self, status=""):
        self.draw(np.empty((0, 0), np.uint16), status, 0, 0)
        self.set_cursor(True)


class AnsiConsole:
    """Запасной вариант для не-Windows или перенаправленного вывода."""

    def __init__(self):
        import shutil
        s = shutil.get_terminal_size((100, 40))
        self.cols, self.rows = s.columns, s.lines
        sys.stdout.write("\x1b[?25l\x1b[2J")
        sys.stdout.flush()

    def maybe_resize(self):
        import shutil
        s = shutil.get_terminal_size((self.cols, self.rows))
        if (s.columns, s.lines) == (self.cols, self.rows):
            return False
        self.cols, self.rows = s.columns, s.lines
        return True

    def draw(self, grid, status, x, y):
        panel = [[" "] * self.cols for _ in range(max(1, self.rows - 1))]
        gh, gw = grid.shape
        for r in range(gh):
            yy = y + r
            if 0 <= yy < len(panel):
                row = grid[r]
                for c in range(gw):
                    xx = x + c
                    if 0 <= xx < self.cols:
                        panel[yy][xx] = chr(int(row[c]))
        out = "\x1b[H" + "\n".join("".join(r) for r in panel)
        out += "\x1b[%d;1H%s\x1b[K" % (self.rows, status)
        sys.stdout.write(out)
        sys.stdout.flush()

    def close(self, status=""):
        self.draw(np.empty((0, 0), np.uint16), status, 0, 0)
        sys.stdout.write("\x1b[?25h\n")
        sys.stdout.flush()


def make_console():
    if os.name == "nt":
        try:
            return WinConsole()
        except Exception:
            pass
    return AnsiConsole()


def build_lut(ramp):
    n = len(ramp)
    if n == 1:
        return np.full(256, ord(ramp[0]), dtype=np.uint16)
    return np.array([ord(ramp[(v * (n - 1)) // 255]) for v in range(256)], dtype=np.uint16)


def fit_grid(vw, vh, cols, rows, aspect=CELL_ASPECT):
    gw = max(1, cols)
    gh = int(round(gw * (vh / float(vw)) / aspect))
    if gh > rows:
        gh = max(1, rows)
        gw = int(round(gh * (vw / float(vh)) * aspect))
    return max(1, min(gw, cols)), max(1, min(gh, rows))


def center_mask(gw, gh):
    m = np.zeros((gh, gw), np.uint8)
    cv2.ellipse(m, (gw // 2, int(gh * 0.58)),
                (max(2, gw // 5), max(3, int(gh * 0.42))), 0, 0, 360, 255, -1)
    return m


def main():
    if not os.path.isfile(VIDEO):
        fail("файл видео не найден:\n  %s" % VIDEO)

    cap = cv2.VideoCapture(VIDEO)
    if not cap.isOpened():
        fail("не удалось открыть видео:\n  %s" % VIDEO)

    fps = cap.get(cv2.CAP_PROP_FPS)
    if not fps or fps <= 1 or fps > 240:
        fps = 30.0
    vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1280
    vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 720

    audio_path, is_temp = prepare_audio()
    temps = [audio_path] if (is_temp and audio_path) else []

    renderer = make_console()
    lut = build_lut(RAMP)

    def layout():
        rows = renderer.rows - (1 if SHOW_STATUS else 0)
        gw, gh = fit_grid(vw, vh, renderer.cols, max(3, rows))
        x = max(0, (renderer.cols - gw) // 2)
        y = max(0, (rows - gh) // 2)
        return gw, gh, x, y

    gw, gh, x, y = layout()
    grid = np.empty((gh, gw), dtype=np.uint16)

    fgbg = None
    kernel = None
    if MODE in (2, 3):
        fgbg = cv2.createBackgroundSubtractorMOG2(
            history=250, varThreshold=16, detectShadows=False)
        kernel = np.ones((3, 3), np.uint8)
    weak_frames = 0

    audio = Audio(audio_path)
    t0 = time.perf_counter()
    frame_idx = 0
    fps_frames = 0
    fps_t = time.perf_counter()
    fps_val = float(fps)

    try:
        while True:
            pos = audio.ms()
            elapsed = (pos / 1000.0) if pos is not None else (time.perf_counter() - t0)

            if pos is not None:
                target = int(elapsed * fps)
                while frame_idx + 1 < target:
                    if not cap.grab():
                        break
                    frame_idx += 1

            ok, frame = cap.read()
            if not ok:
                break

            wait = frame_idx / fps - elapsed
            if wait > 0.001:
                time.sleep(min(wait, 0.25))

            if frame_idx % 30 == 0 and renderer.maybe_resize():
                gw, gh, x, y = layout()
                grid = np.empty((gh, gw), dtype=np.uint16)

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(gray, (gw, gh), interpolation=cv2.INTER_AREA)
            np.take(lut, small, out=grid)

            if MODE in (2, 3):
                mask = fgbg.apply(frame)
                mask = cv2.medianBlur(mask, 5)
                mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
                mask = cv2.dilate(mask, kernel, iterations=1)
                small_mask = cv2.resize(mask, (gw, gh), interpolation=cv2.INTER_AREA)

                # Если объект почти не движется — берём силуэт по центру кадра.
                if float(small_mask.mean()) < 1.0:
                    weak_frames += 1
                else:
                    weak_frames = 0
                if weak_frames > 15:
                    small_mask = center_mask(gw, gh)

                obj = small_mask > OBJ_THRESHOLD
                if MODE == 2:
                    # фон символами, объект пустой
                    grid[obj] = BLANK
                else:
                    # «Классика 2»: объект символами, фон пустой
                    grid[~obj] = BLANK

            fps_frames += 1
            now = time.perf_counter()
            if now - fps_t >= 0.5:
                fps_val = fps_frames / (now - fps_t)
                fps_frames = 0
                fps_t = now

            status = ("frame # %-6d  FPS: %.1f" % (frame_idx, fps_val)) if SHOW_STATUS else ""
            renderer.draw(grid, status, x, y)
            frame_idx += 1
    except KeyboardInterrupt:
        pass
    finally:
        audio.stop()
        for t in temps:
            try:
                if t and os.path.isfile(t):
                    os.remove(t)
            except OSError:
                pass
        renderer.close("Готово. Enter — выход" if SHOW_STATUS else "")

    if sys.stdout is not None and sys.stdout.isatty() and not os.environ.get("ASCII_NO_WAIT"):
        try:
            input()
        except EOFError:
            pass


if __name__ == "__main__":
    main()
'''


def human_size(num):
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if num < 1024 or unit == "ГБ":
            return "%.0f %s" % (num, unit) if unit == "Б" else "%.1f %s" % (num, unit)
        num /= 1024.0


def make_icon_png():
    """Рисует фиолетовую звёздочку-иконку и возвращает путь к PNG."""
    import cv2
    import numpy as np

    size = 64
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    d = np.sqrt((xx - 31.5) ** 2 + (yy - 31.5) ** 2) / (size * 0.5)
    t = np.clip(d, 0, 1)[..., None]
    inner = np.array([255, 190, 245], np.float32)   # BGR, розово-фиолетовый
    outer = np.array([110, 25, 70], np.float32)     # тёмно-фиолетовый
    img = np.zeros((size, size, 4), np.uint8)
    img[..., :3] = (inner * (1 - t) + outer * t).astype(np.uint8)
    img[..., 3] = (np.clip(1.05 - d, 0, 1) * 255).astype(np.uint8)

    pts = np.array([[32, 4], [39, 25], [60, 32], [39, 39],
                    [32, 60], [25, 39], [4, 32], [25, 25]], np.int32)
    mask = np.zeros((size, size), np.uint8)
    cv2.fillPoly(mask, [pts], 255)
    img[mask > 0] = (255, 255, 255, 255)
    cv2.circle(img, (50, 13), 2, (255, 235, 255, 255), -1)
    cv2.circle(img, (13, 50), 2, (255, 235, 255, 255), -1)

    path = os.path.join(tempfile.gettempdir(), "simbet_icon.png")
    cv2.imwrite(path, img)
    return path


class Banner(tk.Canvas):
    """Верхний баннер: фиолетовый градиент, звёзды и название."""

    def __init__(self, master, height=112):
        super().__init__(master, height=height, bg=APP_BG,
                         highlightthickness=0, bd=0)
        self.title = "simbet"
        self.subtitle = "конвертер видео в ASCII-арт"
        self._job = None
        self._flakes = []
        self._anim = False
        self.bind("<Configure>", self._on_resize)
        self.after(60, self.redraw)

    def _on_resize(self, _event):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.after(90, self.redraw)

    def redraw(self):
        self._job = None
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 10:
            w, h = 900, 112
        self.delete("all")

        full_h = self.winfo_toplevel().winfo_height() or h
        for y in range(h):
            t = y / max(1, full_h - 1)
            r, g, b = gradient_color(t)
            self.create_line(0, y, w, y, fill="#%02x%02x%02x" % (r, g, b))

        rng = random.Random(2027)
        palette = ("#ffffff", "#e9d5ff", "#c4b5fd", "#f0abfc", "#a5b4fc")
        for _ in range(max(28, w // 16)):
            x = rng.randint(0, max(1, w))
            y = rng.randint(0, max(1, h))
            r = 1 if rng.random() < 0.82 else 2
            color = rng.choice(palette)
            self.create_oval(x - r, y - r, x + r, y + r, fill=color, outline="")

        for fx, fy in ((0.06, 0.28), (0.94, 0.3), (0.12, 0.78), (0.88, 0.74)):
            self.create_text(int(w * fx), int(h * fy), text="✦",
                             fill="#f0abfc", font=("Segoe UI Symbol", 13))

        cy = int(h * 0.42)
        self.create_text(w // 2 + 2, cy + 2, text=self.title,
                         fill="#4c1d95", font=("Segoe UI", 26, "bold"))
        self.create_text(w // 2, cy, text=self.title,
                         fill="#ffffff", font=("Segoe UI", 26, "bold"))
        self.create_text(w // 2 - 112, cy, text="✦", fill="#fbbf24",
                         font=("Segoe UI Symbol", 16))
        self.create_text(w // 2 + 112, cy, text="✦", fill="#fbbf24",
                         font=("Segoe UI Symbol", 16))
        self.create_text(w // 2, int(h * 0.8), text=self.subtitle,
                         fill="#ddd6fe", font=("Segoe UI", 10))

        # падающий снег — поверх букв (создаём последним и поднимаем каждый кадр)
        self._flakes = []
        frng = random.Random()
        for _ in range(62):
            x = frng.randint(0, max(1, w))
            y = frng.randint(-h, h)
            r = frng.choice((1, 2, 2, 3, 3, 4))
            item = self.create_oval(x - r, y - r, x + r, y + r,
                                    fill=frng.choice(("#e9d5ff", "#ddd6fe",
                                                      "#c4b5fd", "#ffffff")),
                                    outline="")
            self.tag_raise(item)
            self._flakes.append({
                "id": item, "x": x, "y": y, "r": r,
                "phase": frng.random() * 6.28,
                "vy": frng.uniform(1.1, 3.0),
            })
        if not self._anim:
            self._anim = True
            self.after(40, self._animate)

    def _animate(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        h = self.winfo_height() or 112
        w = self.winfo_width() or 900
        for f in self._flakes:
            f["y"] += f["vy"]
            f["phase"] += 0.08
            x = f["x"] + math.sin(f["phase"]) * 6
            try:
                self.coords(f["id"], x - f["r"], f["y"] - f["r"],
                            x + f["r"], f["y"] + f["r"])
                # снежинка всегда выше букв
                self.tag_raise(f["id"])
            except Exception:
                pass
            if f["y"] > h + 3:
                f["y"] = -3
                f["x"] = random.randint(0, max(1, w))
        self.after(40, self._animate)


class SkyBackground(tk.Canvas):
    """Единый градиентный фон со звёздами на всё окно."""

    def __init__(self, master):
        super().__init__(master, bg=APP_BG, highlightthickness=0, bd=0)
        self._job = None
        self.bind("<Configure>", self._on_cfg)

    def _on_cfg(self, _event):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.after(80, self.redraw)

    def redraw(self):
        self._job = None
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 10 or h < 10:
            return
        self.delete("all")
        for y in range(0, h, 2):
            t = y / max(1, h - 1)
            r, g, b = gradient_color(t)
            self.create_rectangle(0, y, w, y + 2,
                                  fill="#%02x%02x%02x" % (r, g, b), outline="")
        rng = random.Random(2027)
        palette = ("#ffffff", "#e9d5ff", "#c4b5fd", "#f0abfc", "#a5b4fc")
        for _ in range(max(90, (w * h) // 8000)):
            x = rng.randint(0, w)
            y = rng.randint(0, h)
            r = 1 if rng.random() < 0.86 else 2
            self.create_oval(x - r, y - r, x + r, y + r,
                             fill=rng.choice(palette), outline="")


class SnowOverlay:
    """Прозрачный слой со снегом и звёздами поверх всего интерфейса."""

    KEY = "#010203"

    def __init__(self, root):
        self.root = root
        self.win = None
        self.canvas = None
        self.ok = False
        self.flakes = []
        self._last = time.perf_counter()
        self._visible = True
        try:
            win = tk.Toplevel(root)
            win.overrideredirect(True)
            try:
                win.wm_attributes("-toolwindow", True)
            except Exception:
                pass
            win.attributes("-transparentcolor", self.KEY)
            got = str(win.attributes("-transparentcolor")).lower().lstrip("#")
            if got != self.KEY.lower().lstrip("#"):
                raise RuntimeError("transparentcolor not supported")
            win.configure(bg=self.KEY)
            canvas = tk.Canvas(win, bg=self.KEY, highlightthickness=0, bd=0)
            canvas.pack(fill="both", expand=True)
            win.update_idletasks()
            if not self._click_through(win):
                raise RuntimeError("click-through failed")
            self.win = win
            self.canvas = canvas
            self.ok = True
            root.bind("<Configure>", self._on_root_cfg, add="+")
            root.bind("<Unmap>", self._on_unmap, add="+")
            root.bind("<Map>", self._on_map, add="+")
            self._sync()
            self._rebuild()
            win.after(45, self._tick)
        except Exception:
            self.ok = False
            try:
                if self.win is not None:
                    self.win.destroy()
            except Exception:
                pass
            self.win = None

    # ------------------------------------------------------------------
    @staticmethod
    def _click_through(win):
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
            gwl_exstyle = -20
            ws_ex_layered = 0x00080000
            ws_ex_transparent = 0x00000020
            style = user32.GetWindowLongW(hwnd, gwl_exstyle)
            user32.SetWindowLongW(hwnd, gwl_exstyle,
                                  style | ws_ex_layered | ws_ex_transparent)
            return True
        except Exception:
            return False

    def _on_root_cfg(self, event):
        if event.widget is self.root:
            self._sync()

    def _on_unmap(self, event):
        if event.widget is self.root and self.ok:
            try:
                self.win.withdraw()
            except Exception:
                pass

    def _on_map(self, event):
        if event.widget is self.root and self.ok:
            try:
                self.win.deiconify()
                self._sync()
            except Exception:
                pass

    def _sync(self):
        if not self.ok:
            return
        try:
            x = self.root.winfo_rootx()
            y = self.root.winfo_rooty()
            w = max(1, self.root.winfo_width())
            h = max(1, self.root.winfo_height())
            self.win.geometry("%dx%d+%d+%d" % (w, h, x, y))
            self._rebuild()
        except Exception:
            pass

    def _rebuild(self):
        if not self.ok:
            return
        c = self.canvas
        try:
            w = c.winfo_width()
            h = c.winfo_height()
        except Exception:
            return
        if w < 40 or h < 40:
            try:
                self.win.after(100, self._rebuild)
            except Exception:
                pass
            return
        c.delete("all")
        rng = random.Random(777)
        for _ in range(max(40, (w * h) // 14000)):
            x = rng.randint(0, w)
            y = rng.randint(0, h)
            r = 1 if rng.random() < 0.9 else 2
            c.create_oval(x - r, y - r, x + r, y + r,
                          fill=rng.choice(("#ffffff", "#e9d5ff", "#c4b5fd")),
                          outline="")
        self.flakes = []
        frng = random.Random()
        for _ in range(58):
            x = frng.randint(0, w)
            y = frng.randint(-h, h)
            r = frng.choice((1, 2, 2, 3, 3, 4))
            item = c.create_oval(x - r, y - r, x + r, y + r,
                                 fill=frng.choice(("#ffffff", "#e9d5ff", "#ddd6fe")),
                                 outline="")
            c.tag_raise(item)
            self.flakes.append({"id": item, "x": x, "y": y, "r": r,
                                "phase": frng.random() * 6.28,
                                "vy": frng.uniform(1.2, 3.2)})

    def _follow_focus(self):
        """Снег живёт только над своим окном, а не поверх чужих программ."""
        try:
            import ctypes
            fg = ctypes.windll.user32.GetForegroundWindow()
            pid = ctypes.c_ulong(0)
            ctypes.windll.user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
            vis = pid.value == os.getpid()
        except Exception:
            return
        if vis == self._visible:
            return
        self._visible = vis
        try:
            if vis:
                self.win.deiconify()
                self._sync()
            else:
                self.win.withdraw()
        except Exception:
            pass

    def _tick(self):
        if not self.ok:
            return
        try:
            if not self.win.winfo_exists():
                self.ok = False
                return
        except Exception:
            self.ok = False
            return
        self._follow_focus()
        now = time.perf_counter()
        dt = min(0.1, now - self._last)
        self._last = now
        try:
            h = self.win.winfo_height()
            w = self.win.winfo_width()
        except Exception:
            h, w = 800, 900
        for f in self.flakes:
            f["y"] += f["vy"] * dt * 55
            f["phase"] += 0.07
            fx = f["x"] + math.sin(f["phase"]) * 5
            try:
                self.canvas.coords(f["id"], fx - f["r"], f["y"] - f["r"],
                                   fx + f["r"], f["y"] + f["r"])
            except Exception:
                pass
            if f["y"] > h + 4:
                f["y"] = -4
                f["x"] = random.randint(0, max(1, w))
        try:
            self.win.after(45, self._tick)
        except Exception:
            pass


class _SnowPlayLegacy(tk.Toplevel):
    """Старая версия игрового окна (оставлена для совместимости)."""

    FLAKES = 150

    def __init__(self, master):
        super().__init__(master)
        self.title("simbet · снежная забава")
        self.configure(bg="#0b0516")
        self.geometry("1020x720")
        self.minsize(680, 480)

        bar = tk.Frame(self, bg="#240b3d")
        bar.pack(fill="x")

        tk.Label(bar, text="❄ Снежная забава", bg="#240b3d", fg="#f3e8ff",
                 font=("Segoe UI", 12, "bold")).pack(side="left", padx=(12, 16), pady=8)

        self.mode = tk.StringVar(value="throw")
        tk.Radiobutton(bar, text="Кидать снежки", variable=self.mode, value="throw",
                       command=self.update_hint, bg="#240b3d", fg="#e9d5ff",
                       selectcolor="#12081f", activebackground="#240b3d",
                       activeforeground="#ffffff",
                       font=("Segoe UI", 10)).pack(side="left", padx=(0, 12))
        tk.Radiobutton(bar, text="Лепить снеговика", variable=self.mode, value="build",
                       command=self.update_hint, bg="#240b3d", fg="#e9d5ff",
                       selectcolor="#12081f", activebackground="#240b3d",
                       activeforeground="#ffffff",
                       font=("Segoe UI", 10)).pack(side="left", padx=(0, 12))

        tk.Button(bar, text="⛄ Готовый снеговик", command=self.spawn_random_snowman,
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
                             font=("Segoe UI", 9), anchor="w")
        self.hint.pack(fill="x", padx=12, pady=(4, 2))

        self.canvas = tk.Canvas(self, bg="#0b0516", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self.on_click)
        self.canvas.bind("<Configure>", self.on_resize)
        self.bind("<Escape>", lambda _e: self.destroy())

        self.flakes = []
        self.snowmen = []
        self.balls = []
        self.built = []
        self.extras = []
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
        self._job = self.after(120, self.rebuild)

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
        self.flakes, self.snowmen, self.balls, self.built, self.extras = [], [], [], [], []

        # небо — фиолетовый градиент
        top = (11, 5, 22)
        bottom = (42, 11, 74)
        for y in range(0, h, 3):
            t = y / max(1, h - 1)
            r = int(top[0] * (1 - t) + bottom[0] * t)
            g = int(top[1] * (1 - t) + bottom[1] * t)
            b = int(top[2] * (1 - t) + bottom[2] * t)
            c.create_rectangle(0, y, w, y + 3,
                               fill="#%02x%02x%02x" % (r, g, b), outline="")

        # звёзды
        srng = random.Random(7)
        for _ in range(120):
            x = srng.randint(0, w)
            y = srng.randint(0, max(1, h - 60))
            r = 1 if srng.random() < 0.85 else 2
            c.create_oval(x - r, y - r, x + r, y + r,
                          fill=srng.choice(("#ffffff", "#e9d5ff", "#c4b5fd")),
                          outline="")

        # луна
        mx, my = w - 82, 74
        c.create_oval(mx - 48, my - 48, mx + 48, my + 48, fill="#2a0b4a", outline="")
        c.create_oval(mx - 34, my - 34, mx + 34, my + 34, fill="#f5f0ff", outline="")
        for cdx, cdy, cr in ((-10, -8, 7), (12, 6, 5), (-2, 14, 4)):
            c.create_oval(mx + cdx - cr, my + cdy - cr,
                          mx + cdx + cr, my + cdy + cr,
                          fill="#ded7f0", outline="")

        gy = self.ground()

        # дальний сугроб
        c.create_polygon(0, gy - 8, w * 0.25, gy - 26, w * 0.55, gy - 12,
                         w * 0.8, gy - 28, w, gy - 10, w, gy, 0, gy,
                         fill="#3b1470", outline="")

        # снег
        pts = [0, gy]
        x = 0
        grng = random.Random(11)
        while x < w:
            pts += [x, gy - grng.randint(0, 9)]
            x += 42
        pts += [w, gy, w, h, 0, h]
        c.create_polygon(pts, fill="#e9e6f5", outline="")

        # снежинки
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
        if self.mode.get() == "build":
            self.hint.configure(
                text="Клик по полю — поставить снежный ком. Налепи три кома — вот тебе снеговик.")
        else:
            self.hint.configure(
                text="Клик по полю — кинуть снежок: он летит из центра снизу в место клика.")

    def on_click(self, event):
        if self.mode.get() == "build":
            self.place_ball(event.x, event.y)
        else:
            self.throw(event.x, event.y)

    def place_ball(self, x, y):
        r = 12
        item = self.canvas.create_oval(x - r, y - r, x + r, y + r,
                                       fill="#ffffff", outline="#cfc6e8", width=1)
        self.built.append(item)

    def throw(self, tx, ty):
        gy = self.ground()
        x0, y0 = self._cw // 2, gy - 8
        dist = math.hypot(tx - x0, ty - y0)
        dur = max(0.35, min(0.9, dist / 700.0))
        arc = min(190.0, dist * 0.28)

        r = 7
        item = self.canvas.create_oval(x0 - r, y0 - r, x0 + r, y0 + r,
                                       fill="#ffffff", outline="#cfc6e8")
        self.balls.append({"item": item, "x0": x0, "y0": y0, "x1": tx, "y1": ty,
                           "t": 0.0, "dur": dur, "arc": arc, "r": r})

    def splat(self, x, y):
        for sm in self.snowmen:
            if abs(x - sm["x"]) <= sm["half"] and sm["top"] <= y <= sm["gy"]:
                sm["until"] = time.perf_counter() + 0.7
                break
        for _ in range(8):
            dx = random.uniform(-18, 18)
            dy = random.uniform(-16, 6)
            r = random.uniform(2, 5)
            it = self.canvas.create_oval(x + dx - r, y + dy - r,
                                         x + dx + r, y + dy + r,
                                         fill="#ffffff", outline="")
            self.extras.append(it)
            self.after(450, lambda i=it: self._safe_delete(i))

    def _safe_delete(self, item):
        try:
            self.canvas.delete(item)
        except Exception:
            pass

    # ------------------------------------------------------------- снеговик
    def spawn_random_snowman(self):
        if self._cw < 160:
            return
        self.spawn_snowman(random.randint(90, self._cw - 90))

    def spawn_snowman(self, x):
        s = random.uniform(0.85, 1.2)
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

        self.snowmen.append({
            "items": items, "x": x, "gy": gy, "s": s,
            "half": b * 1.15, "top": cy3 - hd,
            "until": 0.0, "prev": 0.0,
        })

    # ---------------------------------------------------------------- цикл
    def tick(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        now = time.perf_counter()
        dt = min(0.1, now - self._last)
        self._last = now

        h = self._ch
        w = self._cw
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
        for b in self.balls:
            b["t"] += dt / b["dur"]
            t = min(1.0, b["t"])
            bx = b["x0"] + (b["x1"] - b["x0"]) * t
            by = b["y0"] + (b["y1"] - b["y0"]) * t - b["arc"] * math.sin(math.pi * t)
            try:
                self.canvas.coords(b["item"], bx - b["r"], by - b["r"],
                                   bx + b["r"], by + b["r"])
            except Exception:
                pass
            if b["t"] >= 1.0:
                self._safe_delete(b["item"])
                self.splat(b["x1"], b["y1"])
            else:
                alive.append(b)
        self.balls = alive

        for sm in self.snowmen:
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


class DropZone(tk.Frame):
    """Область, в которую можно перетащить файл или кликнуть для выбора."""

    def __init__(self, master, title, hint, exts, on_change):
        super().__init__(master, bg=PANEL_BG, highlightbackground=ZONE_BORDER,
                         highlightthickness=2, bd=0)
        self.exts = exts
        self.on_change = on_change
        self.path = None

        self.title_lbl = tk.Label(self, text=title, bg=PANEL_BG, fg=ACCENT,
                                  font=("Segoe UI", 12, "bold"))
        self.title_lbl.pack(pady=(18, 4))

        self.hint_lbl = tk.Label(self, text=hint, bg=PANEL_BG, fg=MUTED,
                                 font=("Segoe UI", 10), justify="center")
        self.hint_lbl.pack(pady=(0, 10))

        self.file_lbl = tk.Label(self, text="—", bg=PANEL_BG, fg=MUTED,
                                 font=("Segoe UI", 10), wraplength=320, justify="center")
        self.file_lbl.pack(pady=(0, 6), padx=12)

        self.size_lbl = tk.Label(self, text="", bg=PANEL_BG, fg=MUTED,
                                 font=("Segoe UI", 9))
        self.size_lbl.pack(pady=(0, 18))

        for widget in (self, self.title_lbl, self.hint_lbl, self.file_lbl, self.size_lbl):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda e: self.browse())
            if HAS_DND:
                widget.drop_target_register(DND_FILES)
                widget.dnd_bind("<<Drop>>", self.on_drop)

    def on_drop(self, event):
        try:
            paths = self.tk.splitlist(event.data)
        except Exception:
            paths = [event.data]
        for raw in paths:
            p = raw.strip().strip("{}").strip()
            if os.path.isfile(p) and os.path.splitext(p)[1].lower() in self.exts:
                self.set_path(p)
                return
        messagebox.showwarning(
            "Не тот файл",
            "Сюда можно перетаскивать только: " + ", ".join(sorted(self.exts)),
        )

    def browse(self):
        p = filedialog.askopenfilename(
            title="Выбери файл",
            filetypes=[("Подходящие файлы", "*" + " *".join(sorted(self.exts))),
                       ("Все файлы", "*.*")],
        )
        if p:
            if os.path.splitext(p)[1].lower() not in self.exts:
                messagebox.showwarning("Не тот файл", "Формат не подходит.")
                return
            self.set_path(p)

    def set_path(self, path):
        self.path = path
        self.file_lbl.configure(text=os.path.basename(path), fg=TEXT)
        try:
            self.size_lbl.configure(text=human_size(os.path.getsize(path)))
        except OSError:
            self.size_lbl.configure(text="")
        self.configure(highlightbackground=OK_COLOR)
        self.on_change()

    def clear(self):
        self.path = None
        self.file_lbl.configure(text="—", fg=MUTED)
        self.size_lbl.configure(text="")
        self.configure(highlightbackground=ZONE_BORDER)
        self.on_change()


class App:
    def __init__(self, root):
        self.root = root
        root.title("simbet")
        root.configure(bg=APP_BG)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        win_w = min(960, sw - 40)
        win_h = min(860, sh - 150)
        root.geometry("%dx%d+%d+%d" % (win_w, win_h,
                                       max(0, (sw - win_w) // 2),
                                       max(10, (sh - win_h) // 2 - 30)))
        root.minsize(780, 620)

        self._icon = None
        self._snow = None
        try:
            self._icon = tk.PhotoImage(file=make_icon_png())
            root.iconphoto(True, self._icon)
        except Exception:
            pass

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TCombobox", fieldbackground=ENTRY_BG, background=PANEL_BG,
                        foreground=TEXT, arrowcolor=ACCENT)
        style.map("TCombobox", fieldbackground=[("readonly", ENTRY_BG)],
                  foreground=[("readonly", TEXT)])

        self._banner_job = None
        self.sky = SkyBackground(root)
        self.sky.place(x=0, y=0, relwidth=1, relheight=1)
        try:
            # Canvas.lower() — это про теги, поэтому опускаем окно вручную
            root.tk.call("lower", self.sky._w)
        except Exception:
            pass
        root.bind("<Configure>", self._on_root_resize, add="+")

        self.banner = Banner(root, height=112)
        self.banner.subtitle = ("перетащи видео в зону ниже · выбери режим и символы"
                                if HAS_DND else
                                "кликни по зонам, чтобы выбрать видео · выбери режим")
        self.banner.pack(fill="x")

        tk.Label(root, text="1 — весь кадр   ·   2 — фон символами   ·   3 — «Классика 2»: объект символами",
                 bg=APP_BG, fg=MUTED, font=("Segoe UI", 9)).pack(pady=(8, 2))

        zones = tk.Frame(root, bg=APP_BG)
        zones.pack(fill="x", padx=24, pady=(4, 0))

        self.zone_video = DropZone(
            zones, "ВИДЕО", "перетащи сюда видео\n(mp4, mkv, avi, mov, webm…)",
            VIDEO_EXT, self.refresh)
        self.zone_video.pack(side="left", fill="both", expand=True, padx=(0, 8), ipady=6)

        self.zone_audio = DropZone(
            zones, "ЗВУК", "перетащи сюда звук\n(необязательно: mp3, wav, m4a…)",
            AUDIO_EXT, self.refresh)
        self.zone_audio.pack(side="left", fill="both", expand=True, padx=(8, 0), ipady=6)

        # --- режим ---
        mode_box = tk.Frame(root, bg=PANEL_BG)
        mode_box.pack(fill="x", padx=24, pady=(14, 0))
        tk.Label(mode_box, text="РЕЖИМ:", bg=PANEL_BG, fg=ACCENT,
                 font=("Segoe UI", 10, "bold")).pack(side="left", padx=(12, 10), pady=8)

        self.mode_var = tk.IntVar(value=1)
        tk.Radiobutton(mode_box, text="1 — весь кадр",
                       variable=self.mode_var, value=1, command=self.refresh_mode,
                       bg=PANEL_BG, fg=TEXT, selectcolor=APP_BG, activebackground=PANEL_BG,
                       activeforeground=TEXT, font=("Segoe UI", 10)).pack(side="left", padx=(0, 14))
        tk.Radiobutton(mode_box, text="2 — фон символами, объект пустой",
                       variable=self.mode_var, value=2, command=self.refresh_mode,
                       bg=PANEL_BG, fg=TEXT, selectcolor=APP_BG, activebackground=PANEL_BG,
                       activeforeground=TEXT, font=("Segoe UI", 10)).pack(side="left", padx=(0, 14))
        tk.Radiobutton(mode_box, text="3 — Классика 2: объект, фон пустой",
                       variable=self.mode_var, value=3, command=self.refresh_mode,
                       bg=PANEL_BG, fg=TEXT, selectcolor=APP_BG, activebackground=PANEL_BG,
                       activeforeground=TEXT, font=("Segoe UI", 10)).pack(side="left")

        self.mode_hint = tk.Label(root, text="", bg=APP_BG, fg=MUTED,
                                  font=("Segoe UI", 9), anchor="w")
        self.mode_hint.pack(fill="x", padx=26, pady=(3, 0))

        # --- символы ---
        opts = tk.Frame(root, bg=APP_BG)
        opts.pack(fill="x", padx=24, pady=(10, 6))

        tk.Label(opts, text="Символы:", bg=APP_BG, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side="left")

        self.ramp_var = tk.StringVar(value=DEFAULT_RAMP_LABEL)
        combo = ttk.Combobox(opts, textvariable=self.ramp_var, state="normal",
                             values=list(RAMP_PRESETS.keys()), width=30,
                             font=("Segoe UI", 9))
        combo.pack(side="left", padx=(6, 8))
        combo.bind("<Return>", lambda e: self.refresh_ramp())
        combo.bind("<<ComboboxSelected>>", lambda e: self.refresh_ramp())
        tk.Label(opts, text="(можно ввести свои, от тёмного к светлому)", bg=APP_BG,
                 fg=MUTED, font=("Segoe UI", 9)).pack(side="left")

        self.show_status_var = tk.BooleanVar(value=True)
        tk.Checkbutton(opts, text="Кадр / FPS", variable=self.show_status_var,
                       bg=APP_BG, fg=TEXT, selectcolor=PANEL_BG, activebackground=APP_BG,
                       activeforeground=TEXT, font=("Segoe UI", 10)).pack(side="right")

        tk.Button(opts, text="Очистить", command=self.clear_all,
                  bg=PANEL_BG, fg=MUTED, relief="flat", padx=12, pady=4,
                  activebackground=PANEL_BG2, activeforeground=TEXT,
                  font=("Segoe UI", 9)).pack(side="right", padx=(8, 14))

        row2 = tk.Frame(root, bg=APP_BG)
        row2.pack(fill="x", padx=24, pady=(2, 0))
        tk.Label(row2, text="Куда сохранить play.py:", bg=APP_BG, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side="left")

        self.out_var = tk.StringVar(value=os.path.dirname(os.path.abspath(__file__)))
        tk.Entry(row2, textvariable=self.out_var, bg=ENTRY_BG, fg=TEXT, insertbackground=TEXT,
                 relief="flat", font=("Segoe UI", 9)).pack(side="left", fill="x", expand=True)
        tk.Button(row2, text="…", command=self.pick_out,
                  bg=PANEL_BG, fg=TEXT, relief="flat", padx=10,
                  activebackground=PANEL_BG2).pack(side="left", padx=(4, 0))

        actions = tk.Frame(root, bg=APP_BG)
        actions.pack(fill="x", padx=24, pady=(12, 8))

        self.btn_gen = tk.Button(actions, text="Сгенерировать play.py", command=self.generate,
                                 bg=ACCENT_DARK, fg="white", relief="flat", padx=18, pady=9,
                                 activebackground="#8b5cf6", activeforeground="white",
                                 font=("Segoe UI", 11, "bold"))
        self.btn_gen.pack(side="left")

        self.btn_run = tk.Button(actions, text="Сгенерировать и запустить", command=self.generate_and_run,
                                 bg="#a21caf", fg="white", relief="flat", padx=18, pady=9,
                                 activebackground="#c026d3", activeforeground="white",
                                 font=("Segoe UI", 11, "bold"))
        self.btn_run.pack(side="left", padx=(10, 0))

        self.btn_snow = tk.Button(actions, text="❄ Снежная забава", command=self.open_snow,
                                  bg="#5b21b6", fg="white", relief="flat", padx=16, pady=9,
                                  activebackground="#6d28d9", activeforeground="white",
                                  font=("Segoe UI", 11, "bold"))
        self.btn_snow.pack(side="left", padx=(10, 0))

        self.status = tk.Label(root, text="Готов. Перетащи видео.", bg=APP_BG, fg=MUTED,
                               font=("Segoe UI", 10), anchor="w")
        self.status.pack(fill="x", padx=26, pady=(0, 6))

        tk.Label(root, text="Код play.py:", bg=APP_BG, fg=TEXT, anchor="w",
                 font=("Segoe UI", 10, "bold")).pack(fill="x", padx=26)

        code_box = tk.Frame(root, bg=CODE_BG)
        code_box.pack(fill="both", expand=True, padx=24, pady=(4, 16))
        self.code = tk.Text(
            code_box, height=14, bg=CODE_BG, fg="#e9d5ff", insertbackground=TEXT,
            relief="flat", font=("Consolas", 9), wrap="none", bd=0,
            highlightthickness=0, padx=8, pady=6)
        vsb = ttk.Scrollbar(code_box, orient="vertical", command=self.code.yview,
                            style="Purple.Vertical.TScrollbar")
        self.code.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.code.pack(side="left", fill="both", expand=True)
        try:
            st = ttk.Style()
            st.configure("Purple.Vertical.TScrollbar",
                         background=PANEL_BG, troughcolor=CODE_BG,
                         arrowcolor=ACCENT, bordercolor=CODE_BG,
                         lightcolor=PANEL_BG, darkcolor=PANEL_BG,
                         relief="flat")
            st.map("Purple.Vertical.TScrollbar",
                   background=[("active", ACCENT), ("pressed", ACCENT_DARK)])
        except Exception:
            pass
        self.code.insert("1.0", "# Здесь появится готовый код после нажатия "
                                "«Сгенерировать play.py»")
        self.code.configure(state="disabled")

        if HAS_DND:
            root.drop_target_register(DND_FILES)
            root.dnd_bind("<<Drop>>", self.on_window_drop)

        self.overlay = None
        root.after(500, self._start_overlay)

        try:
            root.update_idletasks()
            self._collect_page_widgets()
            self._blend_page_bg()
        except Exception:
            pass

        self.refresh_mode()

    # ------------------------------------------------------------------ фон
    def _collect_page_widgets(self):
        self._page_widgets = []

        def walk(w):
            for ch in w.winfo_children():
                yield ch
                for sub in walk(ch):
                    yield sub

        for w in walk(self.root):
            if w is self.sky:
                continue
            try:
                if str(w.cget("bg")).lower() == APP_BG.lower():
                    self._page_widgets.append(w)
            except Exception:
                continue

    def _blend_page_bg(self):
        """Красит «страничные» виджеты в цвет градиента на их высоте."""
        try:
            h = self.root.winfo_height()
            oy = self.root.winfo_rooty()
        except Exception:
            return
        if h < 10:
            return
        for w in getattr(self, "_page_widgets", []):
            try:
                if not w.winfo_exists():
                    continue
                y = w.winfo_rooty() - oy + w.winfo_height() // 2
                w.configure(bg=gradient_hex(y / max(1, h - 1)))
            except Exception:
                pass

    def _on_root_resize(self, event):
        if event.widget is not self.root:
            return
        job = getattr(self, "_banner_job", None)
        if job:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass

        def redraw():
            self._banner_job = None
            try:
                self.root.update_idletasks()
                self.banner.redraw()
                self._blend_page_bg()
            except Exception:
                pass

        self._banner_job = self.root.after(120, redraw)

    def _start_overlay(self):
        try:
            ov = SnowOverlay(self.root)
            self.overlay = ov if ov.ok else None
            if self.overlay is None and ov.win is not None:
                pass
        except Exception:
            self.overlay = None

    # ------------------------------------------------------------------ utils
    def on_window_drop(self, event):
        try:
            paths = self.root.tk.splitlist(event.data)
        except Exception:
            paths = [event.data]
        for raw in paths:
            p = raw.strip().strip("{}").strip()
            if not os.path.isfile(p):
                continue
            ext = os.path.splitext(p)[1].lower()
            if ext in VIDEO_EXT:
                self.zone_video.set_path(p)
            elif ext in AUDIO_EXT:
                self.zone_audio.set_path(p)

    def refresh_mode(self):
        if self.mode_var.get() == 3:
            self.mode_hint.configure(
                text="Классика 2: символами рисуется только главный (движущийся) объект, "
                     "а фон остаётся пустым. Если видео статично — объект берётся по центру кадра.")
        elif self.mode_var.get() == 2:
            self.mode_hint.configure(
                text="Режим 2: символы рисуют фон, объект остаётся пустым. "
                     "Объект ищется по движению, а если видео статично — по центру кадра.")
        else:
            self.mode_hint.configure(text="Режим 1: в символы превращается весь кадр — фон и объект вместе.")

    def refresh_ramp(self):
        text = self.ramp_var.get()
        if text in RAMP_PRESETS:
            self.ramp_var.set(text)

    def refresh(self):
        v = self.zone_video.path
        a = self.zone_audio.path
        if v and a:
            self.status.configure(text="Видео и звук выбраны. Жми «Сгенерировать play.py».", fg=OK_COLOR)
        elif v:
            self.status.configure(
                text="Видео выбрано. Звук не задан — возьму дорожку из видео.", fg=WARN_COLOR)
        else:
            self.status.configure(text="Перетащи видео в левую зону.", fg=MUTED)

    def clear_all(self):
        self.zone_video.clear()
        self.zone_audio.clear()
        self.refresh()

    def pick_out(self):
        d = filedialog.askdirectory(title="Куда сохранить play.py")
        if d:
            self.out_var.set(d)

    # -------------------------------------------------------------- generate
    def current_ramp(self):
        text = self.ramp_var.get()
        if text in RAMP_PRESETS:
            return RAMP_PRESETS[text]
        return text if text else RAMP_PRESETS[DEFAULT_RAMP_LABEL]

    def build_code(self):
        video = self.zone_video.path
        audio = self.zone_audio.path
        audio_literal = 'r"%s"' % audio if audio else "None"
        mode = str(self.mode_var.get())
        code = (TEMPLATE
                .replace("__VIDEO__", video)
                .replace("__AUDIO__", audio_literal)
                .replace("__MODE__", mode)
                .replace("__RAMP__", repr(self.current_ramp())))
        if not self.show_status_var.get():
            code = code.replace("SHOW_STATUS = True", "SHOW_STATUS = False")
        return code

    def generate(self, quiet=False):
        video = self.zone_video.path
        if not video:
            messagebox.showwarning("Нет видео", "Сначала перетащи или выбери видеофайл.")
            return None

        out_dir = self.out_var.get().strip() or os.path.dirname(video)
        if not os.path.isdir(out_dir):
            try:
                os.makedirs(out_dir, exist_ok=True)
            except OSError as exc:
                messagebox.showerror("Ошибка", "Не могу создать папку:\n%s" % exc)
                return None

        script_path = os.path.join(out_dir, "play.py")
        code = self.build_code()
        try:
            with open(script_path, "w", encoding="utf-8") as fh:
                fh.write(code)
        except OSError as exc:
            messagebox.showerror("Ошибка записи", str(exc))
            return None

        self.code.configure(state="normal")
        self.code.delete("1.0", "end")
        self.code.insert("1.0", code)
        self.code.configure(state="disabled")

        self.status.configure(
            text="Готово: %s   →   запуск в cmd:  python \"%s\"" % (script_path, script_path),
            fg=OK_COLOR)
        if not quiet:
            messagebox.showinfo(
                "play.py готов",
                "Сохранено:\n%s\n\nЗапуск в cmd:\n  python \"%s\"" % (script_path, script_path))
        return script_path

    def open_snow(self):
        try:
            if self._snow is not None and self._snow.winfo_exists():
                self._snow.deiconify()
                self._snow.lift()
                self._snow.focus_force()
                return
        except Exception:
            pass
        self._snow = SnowPlay(self.root)

    @staticmethod
    def console_python():
        """Возвращает путь к python.exe (а не pythonw.exe), чтобы открылась консоль."""
        exe = sys.executable or ""
        base = os.path.basename(exe).lower()
        if "pythonw" in base:
            cand = os.path.join(os.path.dirname(exe), "python.exe")
            if os.path.isfile(cand):
                return cand
        if exe and os.path.isfile(exe) and "pythonw" not in base:
            return exe
        import shutil
        for name in ("python.exe", "python", "py.exe", "py"):
            p = shutil.which(name)
            if p and "pythonw" not in os.path.basename(p).lower():
                return p
        return "python"

    def generate_and_run(self):
        script = self.generate(quiet=True)
        if not script:
            return
        exe = self.console_python()
        try:
            proc = subprocess.Popen(
                [exe, script],
                cwd=os.path.dirname(script),
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
            )
        except Exception as exc:
            messagebox.showerror("Не удалось запустить", str(exc))
            return

        self.status.configure(text="Запущено в новом окне консоли…", fg=OK_COLOR)

        def check():
            code = proc.poll()
            if code is not None and code != 0:
                self.status.configure(text="Плеер закрылся с ошибкой, код %s" % code, fg=WARN_COLOR)
                messagebox.showerror(
                    "Плеер не запустился",
                    "Процесс завершился с кодом %s.\n\n"
                    "Проверь зависимости:\n"
                    "  pip install opencv-python numpy pygame-ce imageio-ffmpeg" % code)

        self.root.after(1500, check)


def main():
    if not HAS_DND:
        root = tk.Tk()
        messagebox.showwarning(
            "Нет drag & drop",
            "Модуль tkinterdnd2 не найден — перетаскивание недоступно, "
            "но можно выбирать файлы кликом.\n\nУстановить: pip install tkinterdnd2",
        )
    else:
        root = TkinterDnD.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
