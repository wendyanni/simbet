# -*- coding: utf-8 -*-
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

VIDEO = r"C:/Users/Дом/Downloads/VID_20261210_213344_313.mp4"
AUDIO = None          # путь к отдельному аудио или None
MODE = 1            # 1 = весь кадр, 2 = фон символами, 3 = объект символами
RAMP = ' ░▒▓█'            # символы от тёмного к светлому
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
