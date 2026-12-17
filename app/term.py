# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Openseason's own terminal: a program on a pseudo-terminal, its screen kept by pyte and drawn with Openseason's
font. A Session lives on when its screen is left, so a scan keeps running while you look elsewhere.

Nothing typed into a session and nothing it prints is ever written down by Openseason."""

import fcntl
import os
import signal
import struct
import termios
import threading
import time

import pygame

import look as L

try:
    import pyte
    OK = True
except ImportError:                      # no pyte: Openseason uses the desktop's terminal instead
    pyte = None
    OK = False

C = L.C
SIZE = 13                                # the text's drawn size (it grows with the desktop's DPI like the rest)
HISTORY = 2000
MAX_SESSIONS = 4
DECCKM = 1 << 5                          # pyte keeps private mode 1 (application cursor keys) as 32

# the sixteen colours, in Openseason's tones
PALETTE = {
    "black": (10, 16, 24), "red": (255, 92, 92), "green": (110, 230, 140), "brown": (255, 182, 66),
    "blue": (120, 170, 255), "magenta": (255, 74, 176), "cyan": (104, 255, 224), "white": (196, 214, 218),
    "brightblack": (104, 140, 154), "brightred": (255, 138, 138), "brightgreen": (160, 255, 180),
    "brightbrown": (255, 214, 130), "brightblue": (160, 200, 255), "brightmagenta": (255, 130, 204),
    "brightcyan": (170, 255, 240), "brightwhite": (240, 250, 250),
}
FG, BG = (206, 226, 230), (4, 9, 15)

KEYS = {
    pygame.K_RETURN: b"\r", pygame.K_KP_ENTER: b"\r", pygame.K_BACKSPACE: b"\x7f", pygame.K_TAB: b"\t",
    pygame.K_ESCAPE: b"\x1b", pygame.K_DELETE: b"\x1b[3~", pygame.K_INSERT: b"\x1b[2~",
    pygame.K_PAGEUP: b"\x1b[5~", pygame.K_PAGEDOWN: b"\x1b[6~",
    pygame.K_F1: b"\x1bOP", pygame.K_F2: b"\x1bOQ", pygame.K_F3: b"\x1bOR", pygame.K_F4: b"\x1bOS",
    pygame.K_F5: b"\x1b[15~", pygame.K_F6: b"\x1b[17~", pygame.K_F7: b"\x1b[18~", pygame.K_F8: b"\x1b[19~",
    pygame.K_F9: b"\x1b[20~", pygame.K_F10: b"\x1b[21~", pygame.K_F11: b"\x1b[23~", pygame.K_F12: b"\x1b[24~",
}
ARROWS = {pygame.K_UP: b"A", pygame.K_DOWN: b"B", pygame.K_RIGHT: b"C", pygame.K_LEFT: b"D",
          pygame.K_HOME: b"H", pygame.K_END: b"F"}


def cell():
    """A character cell's width and height at the text scale."""
    f = L.font(SIZE, False)
    return max(1, f.size("M")[0]), f.get_linesize()


def grid(rect):
    """How many columns and rows fit in rect."""
    cw, ch = cell()
    return max(20, (rect.width - 16) // cw), max(5, (rect.height - 12) // ch)


def key_bytes(e, app_cursor=False):
    """What a pygame KEYDOWN sends to the program, or b'' for a key that sends nothing by itself."""
    k, mod = e.key, e.mod
    if k in ARROWS:
        return (b"\x1bO" if app_cursor else b"\x1b[") + ARROWS[k]
    if k in KEYS:
        if k == pygame.K_TAB and mod & pygame.KMOD_SHIFT:
            return b"\x1b[Z"
        return KEYS[k]
    ch = e.unicode or ""
    if mod & pygame.KMOD_CTRL:
        if pygame.K_a <= k <= pygame.K_z:
            ch = chr(k - pygame.K_a + 1)
        elif k == pygame.K_SPACE:
            ch = "\x00"
        elif k in (pygame.K_LEFTBRACKET, pygame.K_BACKSLASH, pygame.K_RIGHTBRACKET):
            ch = chr(27 + (pygame.K_LEFTBRACKET, pygame.K_BACKSLASH, pygame.K_RIGHTBRACKET).index(k))
    if not ch:
        return b""
    out = ch.encode("utf-8", "ignore")
    return (b"\x1b" + out) if mod & pygame.KMOD_ALT else out


class _Tolerant:
    """Between pyte's parser and its screen: a sequence the screen does not take (xterm's private forms, such as
    the one vim sends) is passed over instead of ending the parser."""

    def __init__(self, screen):
        self._screen = screen

    def __getattr__(self, name):
        fn = getattr(self._screen, name)
        if not callable(fn):
            return fn

        def call(*a, **k):
            try:
                return fn(*a, **k)
            except Exception:  # noqa: BLE001
                return None
        return call


class Session:
    """One program on a pseudo-terminal. `on_news` is called (from the reader's thread) when its screen changed or
    it ended; keep it quick."""

    def __init__(self, title, argv, env, cols, rows, on_news, typed=None, tool=None):
        self.title, self.tool = title, tool
        self.cols, self.rows = cols, rows
        self.on_news = on_news
        self.lock = threading.Lock()
        self.screen = pyte.HistoryScreen(cols, rows, history=HISTORY, ratio=0.5)
        self.stream = pyte.ByteStream(_Tolerant(self.screen))
        self.screen.write_process_input = lambda data: self.send(data.encode("utf-8", "ignore"))   # "who are you?"
        self.ended = None                 # the exit status once it has ended
        self.started = time.time()
        self.news = False                 # something changed since the last draw
        self.typed = (typed or "").encode("utf-8", "ignore") or None      # typed at the first prompt, never run
        self.last_out = 0.0
        env = dict(env or os.environ)
        env.update(TERM="xterm-256color", COLORTERM="truecolor")
        for k in ("COLUMNS", "LINES"):
            env.pop(k, None)
        pid, fd = os.forkpty()
        if pid == 0:                      # the child: nothing but the program from here on
            try:
                os.chdir(os.path.expanduser("~"))
            except OSError:
                pass
            try:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
                os.execvpe(argv[0], argv, env)
            finally:
                os._exit(127)
        self.pid, self.fd = pid, fd
        self._winsize()
        threading.Thread(target=self._read, daemon=True).start()
        if self.typed:
            threading.Thread(target=self._type_when_quiet, daemon=True).start()

    def _winsize(self):
        try:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", self.rows, self.cols, 0, 0))
        except OSError:
            pass

    def _read(self):
        while True:
            try:
                data = os.read(self.fd, 16384)
            except OSError:
                data = b""
            if not data:
                break
            with self.lock:
                try:
                    self.stream.feed(data)
                except Exception:  # noqa: BLE001      # a sequence pyte trips on: start its parser afresh
                    self.stream = pyte.ByteStream(_Tolerant(self.screen))
            self.last_out = time.time()
            self._tell()
            time.sleep(0.008)             # a flood of output must not starve the rest of Openseason
        try:
            _pid, st = os.waitpid(self.pid, 0)
            self.ended = os.waitstatus_to_exitcode(st)
        except (OSError, ValueError):
            self.ended = -1
        try:
            os.close(self.fd)
        except OSError:
            pass
        self._tell()

    def _tell(self):
        if not self.news:
            self.news = True
            self.on_news()

    def _type_when_quiet(self):
        """Type the command at the shell's first prompt: once it has printed something and then been quiet for
        a moment (or after a few seconds whatever happened). No Enter is sent: its reader presses it."""
        t0 = time.time()
        while self.ended is None and time.time() - t0 < 6:
            time.sleep(0.1)
            if self.last_out and time.time() - self.last_out > 0.45:
                break
        text, self.typed = self.typed, None
        if text and self.ended is None:
            self.send(text)

    def alive(self):
        return self.ended is None

    def send(self, data):
        if self.ended is not None or not data:
            return
        try:
            os.write(self.fd, data)
        except OSError:
            pass

    def resize(self, cols, rows):
        if (cols, rows) == (self.cols, self.rows):
            return
        self.cols, self.rows = cols, rows
        with self.lock:
            self.screen.resize(rows, cols)
        self._winsize()

    def scroll(self, d):
        """Back into what scrolled away (d < 0) or forward again."""
        with self.lock:
            (self.screen.prev_page if d < 0 else self.screen.next_page)()
        self.news = True

    def bottom(self):
        with self.lock:
            h = self.screen.history
            while h.position < h.size:
                before = h.position
                self.screen.next_page()
                if h.position == before:
                    break

    def scrolled(self):
        h = self.screen.history
        return h.position < h.size

    def app_cursor(self):
        return DECCKM in self.screen.mode

    def close(self):
        """End it: hang up, as closing a terminal window does, then insist."""
        if self.ended is not None:
            return
        for sig in (signal.SIGHUP, signal.SIGTERM):
            try:
                os.killpg(os.getpgid(self.pid), sig)
            except OSError:
                try:
                    os.kill(self.pid, sig)
                except OSError:
                    return
            for _ in range(10):
                if self.ended is not None:
                    return
                time.sleep(0.05)
        try:
            os.kill(self.pid, signal.SIGKILL)
        except OSError:
            pass


# --------------------------------------------------------------------------- drawing
_rows = {}                               # a drawn row, by what is in it


def _colour(name, default):
    if name == "default":
        return default
    c = PALETTE.get(name)
    if c:
        return c
    if len(name) == 6:
        try:
            return (int(name[0:2], 16), int(name[2:4], 16), int(name[4:6], 16))
        except ValueError:
            pass
    return default


def _row(cells, cols, cw, ch):
    """One row as a picture: cells is a tuple of (data, fg, bg, bold, reverse) per column."""
    key = (cells, cw, ch)
    surf = _rows.get(key)
    if surf is not None:
        return surf
    if len(_rows) > 600:
        _rows.clear()
    surf = pygame.Surface((cols * cw, ch), 0, 32)
    surf.fill(BG)
    x = 0
    while x < len(cells):
        data, fg, bg, bold, rev = cells[x]
        n = x + 1
        run = [data]
        while n < len(cells) and cells[n][1:] == (fg, bg, bold, rev) and len(cells[n][0]) == 1 and len(data) == 1:
            run.append(cells[n][0])
            n += 1
        f, b = _colour(fg, FG), _colour(bg, BG)
        if rev:
            f, b = b, f
        if b != BG:
            surf.fill(b, (x * cw, 0, (n - x) * cw, ch))
        text = "".join(run)
        if text.strip():
            try:
                surf.blit(L.font(SIZE, bool(bold)).render(text, True, f), (x * cw, 0))
            except pygame.error:
                pass
        x = n
    _rows[key] = surf
    return surf


def draw(s, rect, sess, focus=True):
    """The session's screen in rect, with its cursor."""
    cw, ch = cell()
    x0, y0 = rect.left + 8, rect.top + 6
    with sess.lock:
        sess.news = False
        scr = sess.screen
        buf = scr.buffer
        lines = []
        for y in range(scr.lines):
            line = buf[y]
            lines.append(tuple((c.data or " ", c.fg, c.bg, c.bold, c.reverse)
                               for c in (line[x] for x in range(scr.columns))))
        cur = None if (scr.cursor.hidden or sess.scrolled() or not sess.alive()) else (scr.cursor.x, scr.cursor.y)
        cols = scr.columns
    for y, cells in enumerate(lines):
        s.blit(_row(cells, cols, cw, ch), (x0, y0 + y * ch))
    if cur and cur[0] < cols:
        r = pygame.Rect(x0 + cur[0] * cw, y0 + cur[1] * ch, cw, ch)
        if focus:
            data = lines[cur[1]][cur[0]][0]
            pygame.draw.rect(s, C["vfd"], r)
            if data.strip():
                s.blit(L.font(SIZE, False).render(data, True, BG), r.topleft)
        else:
            pygame.draw.rect(s, C["vfd2"], r, 1)
