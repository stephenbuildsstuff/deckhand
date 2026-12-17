#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Openseason: a console-style home screen for the ClockworkPi uConsole and other Linux cyberdecks.

A full-screen, D-pad launcher with live tiles: the clock, battery, temperature, memory and disk; your apps; what
is playing; the GPS; the mesh radios; the network and the SDRs plugged in. Keypad: D-pad moves, A opens, B hides
Openseason, Y opens quick settings. Keyboard: arrows, Enter, Esc, Tab, 1-9 open apps, Q quits. The trackball works
too.
"""

import argparse
import io
import json
import locale
import os
import queue
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

ORIG_ENV = dict(os.environ)          # apps started from Openseason get the environment Openseason was started with
os.environ.setdefault("SDL_VIDEO_X11_WMCLASS", "Openseason")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_FRAMEBUFFER_ACCELERATION", "0")
# SDL keeps the screen saver away while its window is open (it resets X's idle time every 30 s): this app is often
# left open, so the desktop's own screen saver and display sleep must still come on
os.environ.setdefault("SDL_VIDEO_ALLOW_SCREENSAVER", "1")
os.environ.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")

import pygame  # noqa: E402

import addons as AD  # noqa: E402
import buck as BK  # noqa: E402
import apps as A  # noqa: E402
import engine as E  # noqa: E402
import kalicat as K  # noqa: E402
import library as LB  # noqa: E402
import look as L  # noqa: E402
import screens as SC  # noqa: E402
import store as S  # noqa: E402
import sysinfo as SI  # noqa: E402
import term as T  # noqa: E402
from feeds import Feeds  # noqa: E402
from gps import GPS  # noqa: E402
import ui as U  # noqa: E402

VERSION = "0.6.0"
C = L.C
W, H = L.W, L.H
TOP_H, BOT_H, MARGIN, GAP = 46, 40, 24, 16
HERO = pygame.Rect(MARGIN, 56, 594, 176)
SYS = pygame.Rect(HERO.right + GAP, 56, W - MARGIN - HERO.right - GAP, 176)
R_DECK, R_OPEN = 0, 1                 # Home's rows, top to bottom
# Home is the deck and, while anything is open, the windows. With nothing open the deck takes the whole screen as
# two rows of four; when a window appears the deck becomes one row of eight and the windows take the room it gave
# up. Your apps are not here: they are behind the Apps tile, which is where they belong.
OPEN_MAX, STRIP_H = 4, 30             # at most four cards on Home; they share the line, so their width varies
BLEED = (1.30, 2.60)                  # a card between these shapes is filled by its picture, edge to edge
BAND_OPEN = {"deck_y": 268, "deck_h": 120, "deck_cols": 8, "icon": 48,
             "open_y": 422, "open_h": 258, "open": True}
BAND_PLAIN = {"deck_y": 268, "deck_h": 198, "deck_cols": 4, "icon": 72,
              "open_y": 0, "open_h": 0, "open": False}
# The screen in six parts that are redrawn on their own when what they show changes. Each part draws only inside
# its own rectangle (focus glows are cut at its edges), so any part can be redrawn alone.
HERO_B = 234                          # where the clock and the SITREP end
SECTIONS = {                          # with windows open: one row of tiles, then the windows
    "top": pygame.Rect(0, 0, W, TOP_H),
    "hero": pygame.Rect(0, TOP_H, HERO.right + GAP // 2, HERO_B - TOP_H),
    "sys": pygame.Rect(HERO.right + GAP // 2, TOP_H, W - HERO.right - GAP // 2, HERO_B - TOP_H),
    "ribbon": pygame.Rect(0, HERO_B, W, 388 - HERO_B),
    "open": pygame.Rect(0, 388, W, H - BOT_H - 388),
    "bottom": pygame.Rect(0, H - BOT_H, W, BOT_H),
}
SECTIONS_PLAIN = dict(SECTIONS,       # nothing open: the deck has the whole screen
                      ribbon=pygame.Rect(0, HERO_B, W, H - BOT_H - HERO_B),
                      open=pygame.Rect(0, H - BOT_H, W, 0))
POLL = 0.05                           # how often the window's own events are checked while shown (20 a second)
WINDOW_EVENTS = {pygame.WINDOWMINIMIZED: "minimized", pygame.WINDOWHIDDEN: "hidden", pygame.WINDOWRESTORED: "restored",
                 pygame.WINDOWSHOWN: "shown", pygame.WINDOWMAXIMIZED: "maximized", pygame.WINDOWEXPOSED: "exposed",
                 pygame.VIDEOEXPOSE: "videoexpose", pygame.WINDOWFOCUSGAINED: "focus in",
                 pygame.WINDOWFOCUSLOST: "focus out"}
VIOLET, GREEN = (186, 120, 255), (110, 230, 140)
u = L.u
GREEN = (110, 230, 140)
DIG_W, DIG_H = 46, 76                # the clock's digits
SPECTRAL_IDS = ("spectral", "digitalis-wireless")
# While this file says so, a helper is operating Openseason from afar with its owner watching (a "drive": the
# kit's own helper writes the file as {"until": seconds, "by": name}; it is gone at restart). Openseason shows it
# on every screen, keeps the things with consequences in its owner's hands until the drive ends, and lets the
# owner end it at once (Y on Home). Without the file nothing changes.
DRIVE_FLAG = os.environ.get("OPENSEASON_DRIVE_FLAG") or "/run/digitalis/deck-drive/flag"
RAISE = threading.Event()             # a second start asked us to come to the front (SIGUSR2)
CONFIRM = {
    "wifi_off": ("SWITCH WI-FI OFF?", "Remote connections (SSH, Remote Help, web pages) will drop."),
    "bt_off": ("SWITCH BLUETOOTH OFF?", "Bluetooth devices and any phone link will disconnect."),
    "reboot": ("RESTART THE DECK?", "Unsaved work in open apps will be lost."),
    "poweroff": ("POWER OFF THE DECK?", "Unsaved work in open apps will be lost."),
}


# --------------------------------------------------------------------------- small helpers
def make_icon(size=64):
    """The app's icon: the buck of buck.py on the deck's dark tile. Drawn large and scaled down, so it is smooth."""
    n = 1024
    s = pygame.Surface((n, n), pygame.SRCALPHA, 32)
    pygame.draw.rect(s, BK.DARK, (0, 0, n, n), border_radius=n // 5)
    pygame.draw.rect(s, BK.RIM, (0, 0, n, n), n // 32, border_radius=n // 5)
    for col, pts in BK.shapes():
        pygame.draw.polygon(s, col, [(int(round(x * n)), int(round(y * n))) for x, y in pts])
    while n > size * 2:                  # halve, then the last step: cleaner than one long jump
        n //= 2
        s = pygame.transform.smoothscale(s, (n, n))
    return s if size == n else pygame.transform.smoothscale(s, (size, size))


def maidenhead(lat, lon):
    lon, lat = max(-180.0, min(179.9999, lon)) + 180, max(-90.0, min(89.9999, lat)) + 90
    return (chr(65 + int(lon // 20)) + chr(65 + int(lat // 10)) + str(int(lon % 20 // 2)) + str(int(lat % 10)) +
            chr(97 + int(lon % 2 * 12)) + chr(97 + int(lat % 1 * 24)))


def fmt_bytes(n):
    """Bytes in the fewest words: 412 MB, 1.4 GB."""
    if not n:
        return "--"
    if n >= 1 << 30:
        return "%.1f GB" % (n / float(1 << 30))
    return "%d MB" % round(n / float(1 << 20))


def fmt_dur(sec):
    if sec is None:
        return "--"
    sec = int(sec)
    d, h, m = sec // 86400, sec % 86400 // 3600, sec % 3600 // 60
    return ("%dD %dH" % (d, h)) if d else ("%dH %02dM" % (h, m)) if h else "%dM" % m


def bars(signal_pct):
    return 0 if signal_pct is None else max(1, min(4, 1 + int(signal_pct) // 25))


def use_24h(setting):
    """The setting if there is one, else what the system's language settings use."""
    if setting is not None:
        return bool(setting)
    try:
        locale.setlocale(locale.LC_TIME, "")
        fmt = locale.nl_langinfo(locale.T_FMT)
        return not any(x in fmt for x in ("%I", "%r", "%l", "%p"))
    except (locale.Error, AttributeError, ValueError):
        return True


def use_imperial(setting):
    if setting in ("imperial", "metric"):
        return setting == "imperial"
    lang = os.environ.get("LC_ALL") or os.environ.get("LC_MEASUREMENT") or os.environ.get("LANG") or ""
    return lang.startswith(("en_US", "en_LR", "my_MM"))


def x_activate(wid):
    """Ask the window manager to show and focus our window, as a taskbar does (_NET_ACTIVE_WINDOW)."""
    try:
        from Xlib import X, display
        from Xlib.protocol import event
        d = display.Display()
        try:
            win = d.create_resource_object("window", wid)
            atom = d.intern_atom("_NET_ACTIVE_WINDOW")
            ev = event.ClientMessage(window=win, client_type=atom, data=(32, [2, X.CurrentTime, 0, 0, 0]))
            d.screen().root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
            win.map()
            d.flush()
        finally:
            d.close()
        return True
    except Exception:  # noqa: BLE001
        return False


def load_icon(path, size):
    """An icon file as a size x size 32-bit surface. SVGs are drawn at twice the size first, so they stay sharp."""
    if path.endswith(".svg"):
        with open(path, "rb") as f:
            data = f.read()
        head = data[:data.find(b">", data.find(b"<svg")) + 1] if b"<svg" in data else b""
        if head and b" width=" not in head:
            data = data.replace(b"<svg", b'<svg width="%d" height="%d"' % (2 * size, 2 * size), 1)
        img = pygame.image.load(io.BytesIO(data), "icon.svg")
    else:
        img = pygame.image.load(path)
    full = pygame.Surface(img.get_size(), pygame.SRCALPHA, 32)
    full.blit(img, (0, 0))
    w, h = full.get_size()
    k = size / float(max(w, h))
    scaled = pygame.transform.smoothscale(full, (max(1, int(w * k)), max(1, int(h * k))))
    out = pygame.Surface((size, size), pygame.SRCALPHA, 32)
    out.blit(scaled, ((size - scaled.get_width()) // 2, (size - scaled.get_height()) // 2))
    return out


# --------------------------------------------------------------------------- the app
class App:
    driver = "A HELPER"
    def __init__(self, args):
        self.args = args
        self.paths = S.Paths()
        self.log = S.Log(self.paths.log)
        self.set = S.load_settings(self.paths)
        self.demo = SI.demo()
        self.q = queue.Queue()
        self.wake = threading.Event()  # set by the other threads when they post news (keys, data)
        self.log("start: Openseason %s%s" % (VERSION, " (demo values)" if self.demo else ""))
        if L.TS != 1.0:
            self.log("text: %d%% of its drawn size (the desktop's DPI, or text_scale)" % round(L.TS * 100))
        pygame.display.init()
        pygame.font.init()
        pygame.display.set_caption("Openseason")
        desk = (pygame.display.get_desktop_sizes() or [(0, 0)])[0]
        if args.windowed:
            flags = 0 if desk[0] >= W and desk[1] >= H else pygame.SCALED
        else:
            flags = pygame.FULLSCREEN if tuple(desk) == (W, H) else pygame.FULLSCREEN | pygame.SCALED
        disp = pygame.display.set_mode((W, H), flags)
        self.canvas = disp.get_bitsize() < 24          # 16-bit screens: draw at 32 bits, copy once a frame
        self.screen = pygame.Surface((W, H), 0, 32) if self.canvas else disp
        pygame.display.set_icon(make_icon(64))
        self.cursor = bool(args.windowed)
        pygame.mouse.set_visible(self.cursor)
        pygame.key.set_repeat(300, 70)
        self.wid = None
        self.sdlwin = None
        self.xkeys = None
        try:
            self.wid = pygame.display.get_wm_info().get("window")
        except Exception:  # noqa: BLE001
            self.wid = None
        if self.wid:
            try:
                from keys import XKeys
                self.xkeys = XKeys(self.wid, self.post, home_key=self.set.get("escape_home", True), log=self.log)
            except Exception as exc:  # noqa: BLE001
                self.log("keypad: X listener unavailable (%s)" % exc.__class__.__name__)
        self.clock24 = use_24h(self.set.get("clock24"))
        self.imperial = use_imperial(self.set.get("units"))
        self.host = "UCONSOLE" if self.demo else socket.gethostname().split(".")[0].upper()[:20]
        self.sys = SI.SysInfo(self.post)
        self.feeds = Feeds(self.post)
        self.gps = GPS(os.environ.get("OPENSEASON_GPSD") or self.set.get("gpsd") or "127.0.0.1:2947", self.post, self.log)
        self.row = R_DECK              # which of Home's rows has the focus
        self.col = [0, 0]
        self.band = BAND_PLAIN         # where the rows sit this frame
        self.apps, self.apps_t, self.inst = [], 0.0, {}
        self.load_apps()
        self.icons = {}
        self.menu = None               # None, "menu" or ("confirm", what)
        self.msel = 0
        self.toast = None
        self.dirty = True
        self.visible = True
        self.swallow = False           # the key that wakes the screen after "screen off" does nothing else
        self.tcache, self.gcache = {}, {}
        self.hits_ribbon, self.hits_open, self.hits_menu = [], [], []
        self.open_wins = []            # the windows the OPEN row shows, taken once a frame
        self.sel_wid = 0               # the window the row's cursor is on, by its own id
        self.sects = SECTIONS_PLAIN
        self.wfirst = 0                # first window shown in the row
        self.sigs = {}                 # what each section showed when it was last drawn
        self.terms = []                # Openseason's own terminals (the Kali card): they run on when their screen is left
        self.pokes = {"start"}         # news since the last frame, by kind: "tick", "minute", "bg", "sys", "gps", ...
        self.full_t = 0.0
        self.hero_key = self.hero_base = self.hero_geom = None
        self.stats = {"full": [0, 0.0], "part": [0, 0.0]}
        self.why = {}                  # what caused the full frames (for the perf line)
        self.stack = []                # pillar screens over Home (the last one is shown)
        self.overlays = []             # a pop-up choice or the on-screen keyboard, on top of everything
        self.hub = E.Hub()             # Spectral, the radio engine
        self.hubst = None              # what Spectral last said (for the pillar tiles)
        self.hub_due = 0.0
        self.catalogue = None          # Kali's tools, read in the background
        self.sense_line = None
        self.sense_view = None         # (when, what Sense last showed of the radar), for the SITREP
        self.wx_seen = None            # the alerts already announced (None until Spectral first answers)
        self.know_line = None
        self.recent = self.load_recent()
        self.load_catalogue()
        self.wins = None               # the windows that are open, with a picture of each
        self.winfit = None             # how a picture is scaled into a card
        try:
            from openwins import Windows
            self.wins = Windows(self.wid, self.open_entry_for, self.log, self.post)
            self.winfit = Windows.fit
        except Exception as exc:  # noqa: BLE001
            self.log("windows: no previews (%s)" % exc.__class__.__name__)
        self.bg(self.count_books, lambda n: setattr(self, "know_line", ("%d BOOK%s" % (n, "" if n == 1 else "S")) if isinstance(n, int) and n else "SET UP"))
        self.hide_at = None
        self.running = True
        self.shot_req = False
        self.shot_n = 0
        signal.signal(signal.SIGTERM, lambda *a: setattr(self, "running", False))
        if os.environ.get("OPENSEASON_SHOT_DIR"):
            signal.signal(signal.SIGUSR1, lambda *a: setattr(self, "shot_req", True))
        if getattr(args, "windows", False):           # started with --windows: open on the switcher
            self.push(SC.Windows(self))
        self.perf = os.environ.get("OPENSEASON_PERF")
        self.debug = os.environ.get("OPENSEASON_DEBUG")      # window events and every input in the log
        self.src = "start"
        self.version = VERSION

    # ------------------------------------------------------------------ plumbing
    def post(self, ev):
        self.q.put(ev)
        self.wake.set()                # the main loop stops waiting at once

    def say(self, msg, secs=2.0):
        self.toast = (msg, time.time() + secs)
        self.dirty = True

    def load_apps(self):
        n = len(self.apps)
        self.apps = A.app_list(self.set.get("apps"))
        self.apps_t = time.time()
        self.inst = {}
        ids = [e.id for e in self.apps]
        if len(self.apps) != n:
            self.log("apps: %d in the row" % len(self.apps))
        if tuple(ids) != getattr(self, "_ids", None):
            self._ids = tuple(ids)
            self.dirty = True

    def entry(self, ids):
        for i in ids:
            for e in self.apps:
                if e.id == i:
                    return e
        for i in ids:
            e = A.load(i)
            if e:
                return e
        return None

    def driven(self):
        """Until when a helper operates Openseason (0: nobody does). Read at most once a second. The flag is written by
        the kit's own drive helper and names who drives ("by"); only letters, digits and spaces of it are shown."""
        now = time.time()
        if now - getattr(self, "_drive_t", 0) >= 1:
            self._drive_t = now
            try:
                with open(DRIVE_FLAG) as f:
                    d = json.load(f)
                u = float(d.get("until", 0))
                by = "".join(c for c in str(d.get("by") or "") if c.isalnum() or c == " ").strip()[:16].upper()
            except (OSError, ValueError, TypeError, AttributeError):
                u, by = 0, ""
            self.driver = by or "A HELPER"
            self._drive = u if u > now else 0
        return self._drive

    def held(self, what):
        """True, with a word on the screen, when this must wait for the drive to end: it stays its owner's."""
        if not self.driven():
            return False
        self.say("%s IS OPERATING: %s IS LEFT TO YOU. END THE DRIVE FIRST (Y ON HOME)" % (self.driver, what.upper()), 5)
        self.log("drive: %s held" % what)
        return True

    def end_drive(self):
        try:
            os.remove(DRIVE_FLAG)
        except OSError:
            pass
        self._drive_t = 0
        self.log("drive: ended here")
        self.say("THE DRIVE HAS ENDED: OPENSEASON IS YOURS", 4)
        self.dirty = True

    def open_entry(self, e, what=None):
        if e is None:
            self.say("%s IS NOT INSTALLED" % (what or "THAT APP"))
            return
        if self.held("opening apps"):
            return
        if A.launch(e, ORIG_ENV):
            self.log("launch: %s (%s)" % (e.id, self.src))
            self.remember("apps", e.id)              # the Apps page offers what you started last, first
            self.say("OPENING %s" % e.name.upper()[:40], 1.5)
            if self.set.get("hide_after_launch", True):
                self.hide_at = time.time() + 0.7
        else:
            self.log("launch failed: %s" % e.id)
            self.say("COULD NOT START %s" % e.name.upper()[:40])

    # ------------------------------------------------------------------ helpers for the pillars
    def bg(self, fn, done=None):
        """Run fn on a worker thread; done(result) runs later on the main loop (an exception is passed as the result)."""
        def run():
            try:
                r = fn()
            except Exception as exc:  # noqa: BLE001
                r = exc
            self.post(("bg", done, r))
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------ Openseason's own terminal
    def term_ok(self):
        """Do tools open in Openseason's own terminal? ("kali_terminal": "desktop" in the settings says no.)"""
        return T.OK and self.set.get("kali_terminal") != "desktop"

    def open_term(self, title, argv, typed=None, tool=None):
        """A program in Openseason's own terminal, shown at once. False: the caller uses the desktop's terminal."""
        if not self.term_ok():
            return False
        if self.held("the terminal"):
            return True
        self.terms = [t for t in self.terms if t.alive() or t.news]      # an ended one nobody has seen yet stays
        if sum(1 for t in self.terms if t.alive()) >= T.MAX_SESSIONS:
            self.say("%d TERMINALS ARE OPEN: END ONE FIRST (Y IN KALI)" % T.MAX_SESSIONS, 4)
            return True
        cols, rows = T.grid(SC.Terminal.box())
        try:
            sess = T.Session(title, argv, self.child_env(), cols, rows, lambda: self.post(("term",)), typed=typed, tool=tool)
        except OSError:
            return False
        self.terms.append(sess)
        self.push(SC.Terminal(self, sess))
        return True

    def show_term(self, sess):
        if sess in self.terms and not self.held("the terminal"):
            self.push(SC.Terminal(self, sess))

    def end_term(self, sess):
        if sess in self.terms:
            self.terms.remove(sess)
        if sess.alive():
            self.bg(sess.close)
        self.dirty = True

    def choose(self, title, options, note=None, default=0):
        self.overlays.append(U.Choice(title, options, note, default))
        self.dirty = True

    def keyboard(self, title, text, on_done, maxlen=200, note=None):
        self.overlays.append(U.Keyboard(title, text, on_done, maxlen, note))
        self.dirty = True

    def confirm(self, title, msg, fn):
        self.choose(title, [("Yes", fn, C["red"]), ("No", lambda: None)], note=msg, default=1)   # No unless chosen

    def push(self, screen):
        if self.stack:
            self.stack[-1].leave()
        self.stack.append(screen)
        screen.seen.clear()
        screen.enter()
        self.dirty = True

    def pop(self):
        if self.stack:
            self.stack.pop().leave()
        if self.stack:
            self.stack[-1].seen.clear()
            self.stack[-1].enter()
        else:
            self.hub_due = 0.0                       # Home again: its tiles and SITREP ask Spectral at once
        self.dirty = True

    def open_pillar(self, i):
        key, _name, cls, _col = SC.PILLARS[i]
        if key == "secure" and self.held("Kali's tools"):
            return
        self.log("pillar: %s" % key)
        self.push(cls(self))

    def open_spectral(self):
        self.src = "a pillar"
        self.open_entry(self.entry(SPECTRAL_IDS), "SPECTRAL")

    def open_starfix(self, wp):
        e = self.entry(["starfix"])
        if e is None:
            self.say("STARFIX IS NOT INSTALLED")
            return
        argv = A.argv_of(e) or []
        if wp and argv:
            argv = argv + ["--goto", "%.6f,%.6f,16" % (wp["lat"], wp["lon"])]
        try:
            subprocess.Popen(argv, cwd=os.path.expanduser("~"), env=ORIG_ENV, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self.log("launch: starfix (%s)" % ("a waypoint" if wp else "a pillar"))
            self.say("OPENING STARFIX", 1.5)
            if self.set.get("hide_after_launch", True):
                self.hide_at = time.time() + 0.7
        except OSError:
            self.say("COULD NOT START STARFIX")

    def load_catalogue(self):
        def done(r):
            if not isinstance(r, K.Catalogue):
                r = K.Catalogue.__new__(K.Catalogue)
                r.groups, r.tools = [], {}
            self.catalogue = r
            if self.stack and isinstance(self.stack[-1], SC.Secure):
                self.stack[-1].fill_groups()
        cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "openseason")
        self.bg(lambda: K.Catalogue(cache), done)

    def brighter(self, step):
        """One step of brightness, through the root helper, off the drawing loop."""
        def done(ok):
            self.sys.refresh()
            if ok is not True:
                self.say("COULD NOT CHANGE THE BRIGHTNESS")
        self.bg(lambda: SI.change_brightness(step), done)

    def go_home(self):
        """The Home button: every screen and pop-up closed, the pillars in front."""
        self.overlays.clear()
        self.menu = None
        while self.stack:
            self.stack.pop().leave()
        self.row = 0
        self.dirty = True

    def count_books(self):
        return len(LB.books())

    def open_url(self, url, what):
        """A page in the desktop's browser (xdg-open); the address itself is not written down."""
        try:
            subprocess.Popen(["xdg-open", url], cwd=os.path.expanduser("~"), env=ORIG_ENV, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            self.say("NO BROWSER FOUND")
            return
        self.log("launch: browser for %s (%s)" % (what, self.src))
        if self.set.get("hide_after_launch", True):
            self.hide_at = time.time() + 0.9

    def restart(self):
        """After an update: check that the Openseason installed now starts, then start it and quit this one (the new
        one waits for this one's lock). This one keeps running if the new one does not answer."""
        launcher = os.path.join(AD.BINDIR, "openseason")
        if os.access(launcher, os.X_OK):
            argv = [launcher]
        else:
            argv = [sys.executable, os.path.join(AD.BY_ID["openseason"].prefix, "app", "openseason.py")]

        def check():
            r = subprocess.run(argv + ["--version"], capture_output=True, text=True, timeout=30, env=ORIG_ENV,
                               stdin=subprocess.DEVNULL)
            words = r.stdout.split()
            return words[1] if r.returncode == 0 and len(words) == 2 and words[0] == "Openseason" else None

        def done(ver):
            if not ver or isinstance(ver, Exception):
                self.log("restart: the installed Openseason did not answer; this one keeps running")
                self.say("THE NEW OPENSEASON DID NOT START: THIS ONE KEEPS RUNNING", 4)
                return
            extra = [f for f, on in (("--windowed", self.args.windowed), ("--demo", self.args.demo)) if on]
            try:
                subprocess.Popen(argv + extra + ["--wait-lock", "20"], cwd=os.path.expanduser("~"), env=ORIG_ENV,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
            except OSError:
                self.say("COULD NOT START THE NEW OPENSEASON", 3)
                return
            self.log("restart: into Openseason %s" % ver)
            self.say("RESTARTING INTO OPENSEASON %s..." % ver, 5)
            self.running = False
        self.say("CHECKING THE NEW OPENSEASON...", 4)
        self.bg(check, done)

    def rundir(self):
        d = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or self.paths.state, "openseason")
        os.makedirs(d, mode=0o700, exist_ok=True)
        return d

    def child_env(self):
        return ORIG_ENV

    def load_recent(self):
        try:
            with open(os.path.join(self.paths.state, "recent.json")) as f:
                v = json.load(f)
            return {k: [str(x) for x in v[k]][:8] for k in v if isinstance(v.get(k), list)}
        except (OSError, ValueError, AttributeError):
            return {}

    def remember(self, field, value):
        """Targets typed into presets, for next time (this user's state folder only, never the log)."""
        lst = [v for v in self.recent.get(field, []) if v != value]
        self.recent[field] = [value] + lst[:7]
        try:
            S.write_private(os.path.join(self.paths.state, "recent.json"), json.dumps(self.recent))
        except OSError:
            pass

    def hide(self, why="B"):
        self.log("hide (%s)" % why)
        if self.wins:
            self.wins.set_hidden(True)       # out of the way: now a window's own pixels are its own
        pygame.display.iconify()

    def show(self):
        try:
            if self.sdlwin is None:
                # pygame keeps a raw pointer to this wrapper in the SDL window: it must live as long as the window
                from pygame._sdl2.video import Window
                self.sdlwin = Window.from_display_module()
            self.sdlwin.restore()
            self.sdlwin.focus()
        except Exception:  # noqa: BLE001
            pass
        if self.wid:
            x_activate(self.wid)
        self.set_visible(True)
        self.dirty = True

    def set_visible(self, on):
        """Shown or minimized, as the window manager says (WM_STATE). Only a change redraws: the same news comes
        again with every focus change, and an uncovered window gets an expose event of its own."""
        if on != self.visible:
            self.visible = on
            self.sys.idle = self.feeds.idle = not on
            if self.wins:
                self.wins.set_hidden(not on)
            if on:
                self.sys.refresh()
                self.feeds.refresh()
                if time.time() - self.apps_t > 20:
                    self.load_apps()
            self.dirty = True

    # ------------------------------------------------------------------ input
    def menu_rows(self):
        d = self.sys.get()

        def onoff(v):
            return "ON" if v else "OFF" if v is False else "--"
        vol, br, brm = d.get("volume"), d.get("brightness"), d.get("brightness_max")
        rows = [("wifi", "WI-FI", onoff(d.get("wifi_on"))),
                ("bt", "BLUETOOTH", onoff(d.get("bt"))),
                ("vol", "VOLUME", ("%d%%" % vol) if vol is not None else "--")]
        if SI.helper_ready() and br is not None and brm:
            rows.append(("bright", "BRIGHTNESS", "%d / %d" % (br, brm)))
        if self.driven():
            rows.insert(0, ("enddrive", "END THE DRIVE (%s)" % self.driver, time.strftime("UNTIL %H:%M", time.localtime(self.driven()))))
        if self.open_wins:
            rows.insert(0, ("windows", "WINDOWS", "%d OPEN" % len(self.open_wins)))
        return rows + [
                ("addons", "ADD-ONS", ""),
                ("screen", "SCREEN OFF", ""),
                ("reboot", "RESTART", ""),
                ("poweroff", "POWER OFF", ""),
                ("quit", "QUIT OPENSEASON", "")]

    def key(self, act, src="key"):
        self.src = src
        if self.debug:
            self.log("input: %s -> %s" % (src, act))
        if self.swallow:
            self.swallow = False
            return
        if self.cursor and not self.args.windowed:
            self.cursor = False
            pygame.mouse.set_visible(False)
        self.action(act)

    def confirmed(self, what):
        if what == "wifi_off":
            ok = SI.set_wifi(False)
            self.say("WI-FI OFF" if ok else "COULD NOT SWITCH WI-FI")
            self.log("wifi: off (%s)" % ("done" if ok else "failed"))
        elif what == "bt_off":
            ok = SI.set_bluetooth(False)
            self.say("BLUETOOTH OFF" if ok else "COULD NOT SWITCH BLUETOOTH")
            self.log("bluetooth: off (%s)" % ("done" if ok else "failed"))
        elif what in ("reboot", "poweroff"):
            res = SI.power(what)
            if res == "demo":
                self.log("power: %s asked (demo mode: nothing done)" % what)
                self.say("DEMO MODE: NOTHING WAS %s" % ("RESTARTED" if what == "reboot" else "SWITCHED OFF"), 3)
            elif res:
                self.log("power: %s" % what)
                self.say("RESTARTING..." if what == "reboot" else "POWERING OFF...", 10)
            else:
                self.log("power: %s refused" % what)
                self.say("THE SYSTEM DID NOT ALLOW IT")
        self.sys.refresh()

    def menu_select(self, key):
        d = self.sys.get()
        if key == "windows":
            self.open_windows()
            return
        if key == "enddrive":
            self.end_drive()
            return
        if key in ("wifi", "bt", "screen", "reboot", "poweroff", "addons", "quit") and self.held(
                {"wifi": "Wi-Fi", "bt": "Bluetooth", "screen": "the screen", "addons": "add-ons", "quit": "quitting"}.get(key, "power")):
            self.menu = None
            return
        if key == "wifi":
            if d.get("wifi_on"):
                self.menu = ("confirm", "wifi_off")
            else:
                ok = SI.set_wifi(True)
                self.log("wifi: on (%s)" % ("done" if ok else "failed"))
                self.say("WI-FI ON" if ok else "COULD NOT SWITCH WI-FI")
        elif key == "bt":
            if d.get("bt"):
                self.menu = ("confirm", "bt_off")
            else:
                ok = SI.set_bluetooth(True)
                self.log("bluetooth: on (%s)" % ("done" if ok else "failed"))
                self.say("BLUETOOTH ON" if ok else "COULD NOT SWITCH BLUETOOTH")
        elif key == "screen":
            self.menu = None
            self.dirty = True
            self.render()                 # close the panel before the screen goes dark
            if SI.screen_off():
                self.swallow = True
                self.log("screen: off")
        elif key in ("reboot", "poweroff"):
            self.menu = ("confirm", key)
        elif key == "addons":
            self.menu = None
            self.push(SC.Addons(self))
        elif key == "quit":
            self.running = False
        self.sys.refresh()

    def action(self, act):
        self.dirty = True
        if self.overlays:
            top = self.overlays[-1]
            top.key(act, self)
            if top.done and top in self.overlays:
                self.overlays.remove(top)
            return
        if isinstance(self.menu, tuple):
            what = self.menu[1]
            if act == "a":
                self.menu = None
                self.confirmed(what)
            elif act in ("b", "y"):
                self.menu = "menu"
            return
        if self.menu == "menu":
            rows = self.menu_rows()
            if act in ("b", "y"):
                self.menu = None
            elif act in ("up", "down"):
                self.msel = (self.msel + (1 if act == "down" else -1)) % len(rows)
            elif act in ("left", "right", "vol-", "vol+") and rows[self.msel][0] == "vol":
                SI.change_volume(5 if act in ("right", "vol+") else -5)
                self.sys.refresh()
            elif act in ("left", "right", "vol-", "vol+") and rows[self.msel][0] == "bright":
                self.brighter(1 if act in ("right", "vol+") else -1)
            elif act == "a":
                self.menu_select(rows[self.msel][0])
            return
        if self.stack:
            scr = self.stack[-1]
            if scr.key(act):
                return
            if act == "b":
                self.pop()
            elif act == "y":
                acts = scr.actions()
                if acts:
                    self.choose(scr.name, acts)
            elif act == "quit":
                self.running = False
            return
        if act == "y":
            if self.row == R_OPEN and self.open_wins:
                self.win_menu()                      # what can be done with the window in focus
            else:
                self.quick_menu()
        elif act == "b":
            self.hide()
        elif act == "quit":
            self.running = False
        elif act in ("up", "down"):
            self.walk(1 if act == "down" else -1)
        elif act in ("left", "right"):
            n = self.row_len(self.row)
            if n:
                self.col[self.row] = max(0, min(n - 1, self.col[self.row] + (1 if act == "right" else -1)))
                self.mark()
        elif act == "a":
            if self.row == R_DECK:
                self.open_pillar(self.col[R_DECK])
            elif self.open_wins:
                self.switch_to_win(self.open_wins[min(self.col[R_OPEN], len(self.open_wins) - 1)])
        elif act.startswith("num:"):
            i = int(act[4:]) - 1                         # the numbers switch to what is open
            if 0 <= i < min(len(self.open_wins), OPEN_MAX):
                self.row, self.col[R_OPEN] = R_OPEN, i
                self.mark()
                self.switch_to_win(self.open_wins[i])

    def walk(self, d):
        """Up or down: through the deck's own rows first, then on to the windows."""
        cols = self.band["deck_cols"]
        if self.row == R_DECK:
            to = self.col[R_DECK] + d * cols
            if 0 <= to < len(SC.PILLARS):
                self.col[R_DECK] = to
                return
            if d > 0 and self.open_wins:
                self.row = R_OPEN
                self.col[R_OPEN] = min(self.col[R_OPEN], len(self.open_wins) - 1)
                self.mark()
            return
        if d < 0:                                        # from the windows back to the nearest tile above
            self.row = R_DECK
            self.col[R_DECK] = min(len(SC.PILLARS) - 1, max(0, self.col[R_DECK]))

    def mark(self):
        """Remember which window the row's cursor is on, so it stays there when the list changes."""
        if self.row == R_OPEN and self.open_wins:
            self.sel_wid = self.open_wins[min(self.col[R_OPEN], len(self.open_wins) - 1)].wid

    def switch_to_win(self, w):
        """Bring a window that is already open to the front, and stand out of its way."""
        if not self.wins:
            return
        self.log("switch: %s" % w.cls)
        self.wins.activate(w.wid)
        self.hide(why="switch")

    def close_win(self, w):
        """Ask a window to close itself, the way a taskbar does. The program decides: it may ask about its work
        first, and it may refuse."""
        if not self.wins:
            return
        ok = self.wins.close(w.wid)
        self.log("close: %s (%s)" % (w.cls, "asked" if ok else "could not ask"))
        self.say(("ASKED %s TO CLOSE" % w.title.upper()) if ok else "COULD NOT ASK IT TO CLOSE")

    @staticmethod
    def drop(path):
        try:
            os.remove(path)
        except OSError:
            pass

    def open_windows(self):
        """The screen that shows every open window as large as the screen allows."""
        self.menu = None
        self.push(SC.Windows(self))

    def win_menu(self):
        """Y on a window card: what can be done with it, and the way on to the quick settings."""
        wins = self.open_wins
        if not wins:
            return
        w = wins[min(self.col[R_OPEN], len(wins) - 1)]
        self.choose(w.title, [("See every window", self.open_windows),
                              ("Switch to it", lambda w=w: self.switch_to_win(w)),
                              ("Close it", lambda w=w: self.close_win(w), C["red"]),
                              ("Quick settings", self.quick_menu)])

    def quick_menu(self):
        self.menu, self.msel = "menu", 0
        self.dirty = True

    def click(self, pos):
        if self.overlays or self.stack:
            return
        hits = self.hits_menu if self.menu else self.hits_ribbon + self.hits_open
        for rect, kind, i in reversed(hits):
            if not rect.collidepoint(pos):
                continue
            if kind == "pillar":
                self.row, self.col[R_DECK] = R_DECK, i
                self.action("a")
            elif kind == "win":
                self.row, self.col[R_OPEN] = R_OPEN, i
                self.mark()
                self.action("a")
            elif kind == "row":
                self.msel = i
                self.action("a")
            elif kind in ("vol-", "vol+"):
                self.msel = i
                self.action(kind)
            elif kind in ("yes", "no"):
                self.action("a" if kind == "yes" else "b")
            return
        if self.menu:
            self.action("b")           # a click outside the panel closes it

    def pygame_event(self, e):
        t = e.type
        if self.stack and not self.overlays and not self.menu and isinstance(self.stack[-1], SC.Terminal) and \
                self.stack[-1].raw_event(e):
            self.dirty = True                 # the keyboard belongs to the program in the terminal
            return
        if self.overlays and isinstance(self.overlays[-1], U.Keyboard) and t in (pygame.TEXTINPUT, pygame.KEYDOWN):
            kb = self.overlays[-1]
            if kb.text_event(e):
                if kb.done and kb in self.overlays:
                    self.overlays.remove(kb)
                self.dirty = True
                return
        if t == pygame.QUIT:
            self.running = False
        elif t == pygame.KEYDOWN:
            k = e.key
            act = {pygame.K_UP: "up", pygame.K_DOWN: "down", pygame.K_LEFT: "left", pygame.K_RIGHT: "right",
                   pygame.K_RETURN: "a", pygame.K_KP_ENTER: "a", pygame.K_ESCAPE: "b", pygame.K_TAB: "y",
                   pygame.K_q: "quit"}.get(k)
            if act is None and e.scancode == 155 and not self.xkeys:
                act = "b"
            if act is None and pygame.K_1 <= k <= pygame.K_9:
                act = "num:%d" % (k - pygame.K_0)
            if act:
                self.key(act, "key " + pygame.key.name(k))
        elif t == pygame.MOUSEMOTION:
            self.swallow = False
            if not self.cursor:
                self.cursor = True
                pygame.mouse.set_visible(True)
        elif t == pygame.MOUSEBUTTONDOWN and e.button == 1:
            self.swallow = False
            self.src = "click"
            if self.debug:
                self.log("input: click")
            self.click(e.pos)
        elif t == pygame.MOUSEWHEEL and e.y:
            self.src = "wheel"
            if self.menu == "menu":
                self.action("up" if e.y > 0 else "down")
            elif not self.menu:
                self.action("left" if e.y > 0 else "right")
        elif t in (pygame.WINDOWMINIMIZED, pygame.WINDOWHIDDEN):
            self.set_visible(False)
        elif t in (pygame.WINDOWRESTORED, pygame.WINDOWSHOWN, pygame.WINDOWMAXIMIZED):
            self.set_visible(True)
        elif t in (pygame.WINDOWEXPOSED, pygame.VIDEOEXPOSE, pygame.WINDOWFOCUSGAINED):
            if self.visible:
                self.dirty = True
        if self.debug and t in WINDOW_EVENTS:
            self.log("window: %s" % WINDOW_EVENTS[t])

    def handle_queue(self):
        while True:
            try:
                ev = self.q.get_nowait()
            except queue.Empty:
                return
            if ev[0] == "key":
                self.key(ev[1], "keypad " + ev[1].upper())
            elif ev[0] == "bg":
                if (ev[1](ev[2]) if ev[1] else None) is not False:    # False: the answer changed nothing shown
                    self.pokes.add("bg")
            elif ev[0] == "home":
                self.log("show: escape")                 # Escape, from whatever was in front
                self.show()
            elif ev[0] == "iconic":
                if self.debug:
                    self.log("window: %s (WM_STATE)" % ("minimized" if ev[1] else "normal"))
                self.set_visible(not ev[1])
            else:
                self.pokes.add(ev[0])                                 # "sys", "feeds", "gps"

    # ------------------------------------------------------------------ cached drawing
    def txt(self, s, size, col, spacing=0, bold=True):
        key = (s, size, col, spacing, bold)
        t = self.tcache.get(key)
        if t is None:
            if len(self.tcache) > 1500:
                self.tcache.clear()
            t = self.tcache[key] = L.text(s, size, col, bold=bold, spacing=spacing)
        return t

    def fit(self, s, size, col, maxw, bold=True, spacing=0):
        key = ("fit", s, size, col, maxw, bold, spacing)
        t = self.tcache.get(key)
        if t is None:
            if len(self.tcache) > 1500:
                self.tcache.clear()
            t = self.tcache[key] = L.fit(s, size, col, maxw, bold=bold, spacing=spacing)
        return t

    def graphic(self, key, make):
        g = self.gcache.get(key)
        if g is None:
            g = self.gcache[key] = make()
        return g

    def digits(self, s):
        def make():
            surf, lit = L.seg_number(s, DIG_W, DIG_H, 11, C["vfd"], C["ghost"], thick=9, slant=7, glow=True)
            pad = 14
            out = pygame.Surface((surf.get_width() + 2 * pad, surf.get_height() + 2 * pad), 0, 32)
            out.fill((0, 0, 0))
            lp = pygame.Surface(out.get_size(), pygame.SRCALPHA, 32)
            lp.blit(lit, (pad, pad))
            glow = L.bloom(lp, 5)
            glow.fill((150, 150, 150), special_flags=pygame.BLEND_RGB_MULT)
            out.blit(glow, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            out.blit(surf, (pad, pad))
            return out, pad, surf.get_width()
        return self.graphic(("digits", s), make)

    def focus_glow(self, w, h, col):
        def make():
            g = pygame.Surface((w + 28, h + 28), pygame.SRCALPHA, 32)
            pygame.draw.rect(g, col, (14, 14, w, h), 3, border_radius=8)
            return L.glowing(g, pad=8, scale=4, amount=0.55)
        return self.graphic(("glow", w, h, col), make)

    def icon_for(self, e, size):
        key = (e.id, e.icon, size)
        if key in self.icons:
            return self.icons[key]
        surf = None
        p = A.icon_path(e.icon)
        if p:
            try:
                surf = load_icon(p, size)
                if surf is not None and pygame.mask.from_surface(surf).count() < size * size // 40:
                    surf = None       # an icon that draws next to nothing (a blank or near-clear file): monogram
            except (pygame.error, ValueError, OSError):
                surf = None
        if surf is None:          # a monogram in the deck's own style
            surf = pygame.Surface((size, size), pygame.SRCALPHA, 32)
            pygame.draw.rect(surf, (8, 18, 30), (0, 0, size, size), border_radius=size // 5)
            pygame.draw.rect(surf, C["vfd2"], (0, 0, size, size), 2, border_radius=size // 5)
            words = [w for w in e.name.replace("-", " ").split() if w[:1].isalnum()]
            letters = ("".join(w[0] for w in words[:2]) if len(words) > 1 else e.name[:2]).upper() or "?"
            t = L.text(letters, int(size * 0.4), C["vfd"], spacing=1)
            surf.blit(t, t.get_rect(center=(size // 2, size // 2)))
        self.icons[key] = surf
        return surf

    def background(self, plain=False):
        def make():
            b = pygame.Surface((W, H), 0, 32)
            for y in range(H):
                f = y / H
                b.fill(tuple(int(C["bg0"][i] + (C["bg1"][i] - C["bg0"][i]) * f) for i in range(3)), (0, y, W, 1))
            L.starfield(b, (0, 0, W, H), 240, seed=5)
            b.blit(L.scanline_mask(W, H), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
            for r in (() if plain else (HERO, SYS)):
                L.panel(b, r)
            strip = pygame.Surface((W, TOP_H), pygame.SRCALPHA, 32)
            strip.fill((3, 7, 14, 225))
            b.blit(strip, (0, 0))
            b.blit(strip, (0, H - BOT_H), (0, 0, W, BOT_H))
            pygame.draw.line(b, C["edge"], (0, TOP_H - 1), (W, TOP_H - 1))
            pygame.draw.line(b, C["edge"], (0, H - BOT_H), (W, H - BOT_H))
            b.blit(pygame.transform.smoothscale(make_icon(128), (30, 30)), (14, 8))
            return b.convert(self.screen)
        return self.graphic("bg-plain" if plain else "bg", make)

    # ------------------------------------------------------------------ parts of the screen
    def draw_top(self):
        s = self.screen
        cy = TOP_H // 2
        wm = self.txt("OPENSEASON", 19, C["amber"], spacing=4)
        s.blit(wm, (52, cy - wm.get_height() // 2))
        drv = self.driven()
        hn = self.txt(("* %s IS OPERATING UNTIL " % self.driver + time.strftime("%H:%M", time.localtime(drv))) if drv else self.host,
                      13, C["magenta"] if drv else C["muted"], spacing=2)
        hx = 52 + wm.get_width() + 18
        s.blit(hn, (hx, cy - hn.get_height() // 2 + 1))
        left_end = hx + hn.get_width() + 24
        clock_t = None
        if self.stack:
            now = time.localtime()
            clock = time.strftime("%H:%M" if self.clock24 else "%I:%M %p", now).lstrip("0")
            clock_t = self.txt(clock, 15, C["vfd"], spacing=1)
            clock_x = left_end
            left_end += clock_t.get_width() + 24
        d = self.sys.get()
        x = W - 16
        bat = d.get("bat")
        if bat is not None:
            col = C["red"] if bat < 15 else C["amber"] if bat < 30 else C["vfd"]
            t = self.txt("%d%%" % bat, 14, col)
            x -= t.get_width()
            s.blit(t, (x, cy - t.get_height() // 2))
            x -= 36
            pygame.draw.rect(s, col, (x, cy - 7, 26, 14), 2, border_radius=2)
            pygame.draw.rect(s, col, (x + 26, cy - 3, 3, 6))
            pygame.draw.rect(s, col, (x + 3, cy - 4, max(1, int(20 * bat / 100)), 8))
            if d.get("bat_state") == "charging":
                pygame.draw.polygon(s, (4, 8, 14), [(x + 15, cy - 6), (x + 9, cy + 1), (x + 13, cy + 1),
                                                     (x + 11, cy + 7), (x + 18, cy - 1), (x + 14, cy - 1)])
            x -= 26
        elif d.get("ac"):
            t = self.txt("AC POWER", 13, C["muted"], spacing=1)
            x -= t.get_width()
            s.blit(t, (x, cy - t.get_height() // 2))
            x -= 26
        vol = d.get("volume")
        if vol is not None:
            t = self.txt("VOL %d%%%s" % (vol, " MUTED" if d.get("muted") else ""), 13, C["muted"], spacing=1)
            x -= t.get_width()
            s.blit(t, (x, cy - t.get_height() // 2))
            x -= 26
        bt = d.get("bt")
        if bt is not None:
            t = self.txt("BT", 13, C["vfd"] if bt else C["ghost"], spacing=1)
            x -= t.get_width()
            s.blit(t, (x, cy - t.get_height() // 2))
            x -= 26
        wifi = d.get("wifi_on")
        if wifi is not None:
            label, col = ((d.get("wifi_ssid") or "WI-FI"), C["vfd"]) if wifi else ("WI-FI OFF", C["muted"])
            t = self.fit(label, 13, col, 220)
            x -= t.get_width()
            s.blit(t, (x, cy - t.get_height() // 2))
            if wifi:
                x -= 40
                L.signal_bars(s, (x, cy - 12), bars(d.get("wifi_signal")))
        if clock_t is not None:
            if clock_x + clock_t.get_width() + 12 <= x:      # the clock gives way when the line is full (a drive's notice)
                s.blit(clock_t, (clock_x, cy - clock_t.get_height() // 2))
            else:
                left_end = clock_x
        words, col = self.banner()
        if words and x - left_end > 160:
            t = self.fit(words, 13, col, x - left_end - 40, spacing=1)
            s.blit(t, (left_end + (x - left_end - t.get_width()) // 2, cy - t.get_height() // 2))

    def banner(self):
        """The middle of the top bar, on every screen: an alert in force, else what is playing."""
        al = self.alerts()
        if al:
            return "! " + self.alert_words(al[0]), C["red"] if al[0].get("kind") == "warning" else C["amber"]
        return self.now_playing(), C["magenta"]

    def now_playing(self):
        o, mp = self.feeds.orbiter, self.feeds.mpris
        if o and o.get("num") and o.get("state") == "playing":
            return "PLAYING  CH %s  %s  -  %s" % (o.get("num"), str(o.get("artist") or "").upper(), str(o.get("title") or "").upper())
        if mp and mp.get("state") == "playing":
            return "PLAYING  %s  -  %s" % (str(mp.get("artist") or "").upper(), str(mp.get("title") or "").upper())
        return ""

    def gauges(self, d):
        """The deck's own vitals for the clock panel: [(label, words, fraction 0..1 or None, level)]."""
        def lvl(v, warn, bad):
            return "off" if v is None else "bad" if v >= bad else "warn" if v >= warn else "ok"
        out = []
        cpu, temp = d.get("cpu"), d.get("temp")
        words = " ".join(x for x in (("%d%%" % round(cpu)) if cpu is not None else "", ("%dC" % round(temp)) if temp is not None else "") if x)
        worst = max((lvl(cpu, 85, 97), lvl(temp, 72, 82)), key=("off", "ok", "warn", "bad").index)
        out.append(("CPU", words or "--", None if cpu is None else cpu / 100.0, worst))
        mem, tot = d.get("mem"), d.get("mem_total_gb")
        out.append(("RAM", ("%.1f/%.1fG" % (mem * tot / 100.0, tot)) if mem is not None and tot else ("%d%%" % round(mem)) if mem is not None else "--",
                    None if mem is None else mem / 100.0, lvl(mem, 80, 92)))
        free, used = d.get("disk_free_gb"), d.get("disk_used")
        out.append(("DISK", ("%dG FREE" % round(free)) if free is not None else "--", None if used is None else used / 100.0,
                    lvl(used, 85, 95)))
        w = d.get("power_w")
        if d.get("bat_state") == "charging":
            out.append(("POWER", "CHARGING", None if d.get("bat") is None else d["bat"] / 100.0, "ok"))
        elif w is not None:
            out.append(("POWER", "%.1f W" % w, min(1.0, w / 10.0), lvl(w, 7, 9)))
        elif d.get("ac"):
            out.append(("POWER", "AC", None, "ok"))
        else:
            out.append(("POWER", "--", None, "off"))
        return out

    def hero_static(self, now):
        """The clock panel's parts that change at most every few seconds (digits, date, uptime, the vitals) drawn over
        the background, cached. Returns the picture and where the colon and the seconds go."""
        if self.clock24:
            hh = time.strftime("%H", now)
        else:
            hh = time.strftime("%I", now)
            hh = (" " + hh[1]) if hh[0] == "0" else hh
        mm = time.strftime("%M", now)
        ampm = "" if self.clock24 else time.strftime("%p", now).upper()
        dayname = time.strftime("%A", now).upper()
        day = time.strftime("%d", now).lstrip("0") + " " + time.strftime("%b", now).upper() + " " + time.strftime("%Y", now)
        d = self.sys.get()
        up = d.get("uptime")
        tz = time.strftime("%Z", now)
        foot = "  ".join(x for x in (tz[:6], ("UP " + fmt_dur(up)) if up else "") if x)
        vit = self.gauges(d)
        key = (hh, mm, ampm, dayname, day, foot, tuple(vit))
        if key != self.hero_key:
            R = SECTIONS["hero"]
            b = pygame.Surface(R.size, 0, 32)
            b.blit(self.background(), (0, 0), R)
            x0, y0 = HERO.left + 24 - R.x, HERO.top + 22 - R.y
            g, pad, w = self.digits(hh)
            b.blit(g, (x0 - pad, y0 - pad), special_flags=pygame.BLEND_RGB_ADD)
            cx = x0 + w + 4
            mx = cx + 20
            g, pad, w = self.digits(mm)
            b.blit(g, (mx - pad, y0 - pad), special_flags=pygame.BLEND_RGB_ADD)
            right = mx + w
            rx = right + 16
            if ampm:
                at = self.txt(ampm, 13, C["vfd2"], spacing=1)
                b.blit(at, (right + 4, y0))
                rx = right + 4 + at.get_width() + 12
            room = HERO.right - R.x - rx - 14
            dn = self.fit(dayname, 15, C["amber"], room, spacing=3)
            b.blit(dn, (rx, y0))
            dt = self.fit(day, 26, C["text"], room)
            b.blit(dt, (rx, y0 + dn.get_height()))
            if foot:
                ft = self.fit(foot, 11, C["muted"], room, spacing=1)
                b.blit(ft, (rx, min(y0 + dn.get_height() + dt.get_height() + 1, y0 + DIG_H + 14 - ft.get_height())))
            # the vitals: a row under the clock, each a label, its words and a bar
            gy = y0 + DIG_H + 24
            left, wide = HERO.left + 24 - R.x, HERO.width - 48
            pygame.draw.line(b, C["edge"], (left, gy - 6), (left + wide, gy - 6))
            gap = 14
            cw = (wide - gap * (len(vit) - 1)) // len(vit)
            cols = {"ok": C["vfd"], "warn": C["amber"], "bad": C["red"], "off": C["muted"]}
            for k, (label, words, frac, level) in enumerate(vit):
                x = left + k * (cw + gap)
                col = cols[level]
                lt = self.txt(label, 11, C["amber"], spacing=2)
                b.blit(lt, (x, gy))
                wt = self.fit(words, 14, C["text"] if level in ("ok", "off") else col, cw)
                wy = gy + lt.get_height() - 2
                b.blit(wt, (x, wy))
                by = min(wy + wt.get_height() + 2, HERO.bottom - R.y - 13)
                segs = 12
                sw = (cw - (segs - 1) * 2) / segs
                lit = 0 if frac is None else max(1 if frac > 0 else 0, int(round(max(0.0, min(1.0, frac)) * segs)))
                for i in range(segs):
                    pygame.draw.rect(b, col if i < lit else C["ghost"], (int(x + i * (sw + 2)), by, max(2, int(sw)), 7))
            self.hero_base = b.convert(self.screen)
            self.hero_key = key
            self.hero_geom = (x0 + R.x, y0 + R.y, cx + R.x, right + R.x)
        return self.hero_base, self.hero_geom

    def draw_clock(self):
        s = self.screen
        now = time.localtime()
        base, (x0, y0, cx, right) = self.hero_static(now)
        s.blit(base, SECTIONS["hero"].topleft)
        col = C["vfd"] if now.tm_sec % 2 == 0 else C["ghost"]
        pygame.draw.rect(s, col, (cx + 3, y0 + int(DIG_H * 0.25), 8, 8))
        pygame.draw.rect(s, col, (cx - 1, y0 + int(DIG_H * 0.64), 8, 8))
        step = (right - x0) / 60.0            # the seconds: sixty ticks under the digits
        for i in range(60):
            h = 8 if i % 15 == 0 else 6 if i % 5 == 0 else 3
            c = C["vfd"] if i <= now.tm_sec else C["ghost"]
            pygame.draw.rect(s, c, (int(x0 + i * step), y0 + DIG_H + 12 - h, max(2, int(step) - 1), h))

    def gauge_block(self, r, title, big, sub, frac, col):
        s = self.screen
        s.blit(self.txt(title, 12, C["amber"], spacing=3), (r.left, r.top))
        s.blit(self.fit(big, 26, col, r.width), (r.left, r.top + 17))
        if sub:
            s.blit(self.fit(sub, 12, C["muted"], r.width, spacing=1), (r.left, r.top + 53))
        segs = 16
        sw = (r.width - (segs - 1) * 3) / segs
        lit = 0 if frac is None else int(round(max(0.0, min(1.0, frac)) * segs))
        for i in range(segs):
            pygame.draw.rect(s, col if i < lit else C["ghost"], (int(r.left + i * (sw + 3)), r.top + 74, max(2, int(sw)), 10))

    def draw_system(self):
        """The SITREP: five lines, each with a light. Green is fine, amber wants a look, red wants you now."""
        s = self.screen
        rows = self.sitrep()
        cols = {"ok": GREEN, "warn": C["amber"], "bad": C["red"], "off": C["ghost"]}
        worst = "bad" if any(r[1] == "bad" for r in rows) else "warn" if any(r[1] == "warn" for r in rows) else "ok"
        s.blit(self.txt("SITREP", 13, C["amber"], spacing=4), (SYS.left + 24, SYS.top + 14))
        word = {"ok": "ALL CLEAR", "warn": "HEADS UP", "bad": "ACT NOW"}[worst]
        t = self.txt(word, 13, cols[worst], spacing=3)
        s.blit(t, (SYS.right - 24 - t.get_width(), SYS.top + 14))
        y = SYS.top + 14 + t.get_height() + 8
        step = (SYS.bottom - 8 - y) // max(1, len(rows))
        labs = [self.txt(label, 12, C["muted"], spacing=2) for label, _l, _w in rows]
        wx = SYS.left + 48 + max(lt.get_width() for lt in labs) + 16
        for (label, level, words), lt in zip(rows, labs):
            col = cols[level]
            cy = y + step // 2
            if level == "off":
                pygame.draw.circle(s, col, (SYS.left + 31, cy), 6, 2)
            else:
                pygame.draw.circle(s, col, (SYS.left + 31, cy), 6)
            s.blit(lt, (SYS.left + 48, cy - lt.get_height() // 2 + 1))
            tcol = C["muted"] if level == "off" else C["text"] if level == "ok" else col
            wt = self.fit(words, 15, tcol, SYS.right - 20 - wx)
            s.blit(wt, (wx, cy - wt.get_height() // 2))
            y += step

    def pillar_lines(self):
        """Each pillar tile's live line, from what the threads already know (nothing slow here)."""
        d = self.sys.get()
        fx = self.gps.fix
        nav = ("%dD  %s" % (fx.mode, maidenhead(fx.lat, fx.lon)[:4])) if fx.ok() else \
            ("NO FIX" if self.gps.state == "up" else "NO GPS")
        m = self.feeds.mesh
        unread = sum(v["unread"] for v in m.values())
        talk = ("%d NEW" % unread) if unread else ("ON AIR" if any(v["on"] for v in m.values()) else "MESH OFF") if m else "MESH OFF"
        hs = self.hubst
        if hs is None:
            listen = "NO SPECTRAL"
        else:
            mode = (hs.get("mode") or {}).get("mode") or "idle"
            data = hs.get("data") or {}
            listen = ("%.3f %s" % (data["freq"], str(data.get("mode") or "").upper())) if mode == "listen" and \
                isinstance(data.get("freq"), (int, float)) else ("SCANNER" if mode in ("p25", "dv") else mode.upper())
        cat = self.catalogue
        secure = ("%d TOOLS" % len(cat.tools)) if cat is not None and cat.tools else ("KALI" if cat is None else "NO KALI MENU")
        live = sum(1 for t in self.terms if t.alive())
        if live:
            secure = "%d RUNNING" % live
        bat = d.get("bat")
        power = (("%d%%  %s" % (bat, fmt_dur(d["bat_hours"] * 3600))) if d.get("bat_hours") else ("%d%%" % bat)) \
            if bat is not None else ("AC" if d.get("ac") else "--")
        return {"navigate": nav, "talk": talk, "listen": listen, "sense": self.sense_line or "RADAR",
                "secure": secure, "know": self.know_line or "LIBRARY", "power": power,
                "apps": ("%d RUNNING" % len(self.open_wins)) if self.open_wins else
                        ("%d FAVORITES" % len(self.apps)) if self.apps else "EVERYTHING"}

    def head(self, y, name, col=None, right=None):
        """A row's heading: its name, a hairline to the right of it, and anything the row wants on the far side."""
        s = self.screen
        t = self.txt(name, 13, col or C["amber"], spacing=4)
        s.blit(t, (MARGIN, y))
        x1 = W - MARGIN
        if right:
            rt = self.txt(right, 12, C["muted"], spacing=2)
            s.blit(rt, (W - MARGIN - rt.get_width(), y + 1))
            x1 -= rt.get_width() + 12
        ly = y + t.get_height() // 2
        x0 = MARGIN + t.get_width() + 12
        if x1 > x0:
            pygame.draw.line(s, C["edge"], (x0, ly), (x1, ly))
        return t.get_height()

    def deck_cells(self):
        """Where each tile of the deck sits: one row of eight while something is open, two rows of four when
        nothing is, so the deck spends whatever Home has."""
        b = self.band
        cols, y, th = b["deck_cols"], b["deck_y"], b["deck_h"]
        tw = (W - 2 * MARGIN - (cols - 1) * GAP) // cols
        out = []
        for k in range(len(SC.PILLARS)):
            row, col = divmod(k, cols)
            out.append(pygame.Rect(MARGIN + col * (tw + GAP), y + row * (th + GAP), tw, th))
        return out

    def draw_ribbon(self):
        """The deck: the eight pillars, each with its live line."""
        s = self.screen
        icon = self.band["icon"]
        self.hits_ribbon = []
        self.head(self.band["deck_y"] - 12 - self.txt("DECK", 13, C["amber"], spacing=4).get_height(), "DECK")
        lines = self.pillar_lines()
        for k, (cell, (key, name, _cls, col)) in enumerate(zip(self.deck_cells(), SC.PILLARS)):
            focus = self.row == R_DECK and k == self.col[R_DECK] and not self.menu
            r = cell.move(0, -8 if focus else 0)
            if focus:
                glow, p = self.focus_glow(r.width, r.height, col)
                s.blit(glow, (r.left - 14 - p, r.top - 14 - p), special_flags=pygame.BLEND_RGB_ADD)
            pygame.draw.rect(s, C["glass2"] if focus else C["glass"], r, border_radius=8)
            pygame.draw.rect(s, col if focus else C["edge"], r, 2 if focus else 1, border_radius=8)
            if focus:
                pygame.draw.rect(s, C["amber"], (r.left + 12, r.bottom - 6, r.width - 24, 3))
            ic = self.graphic(("pillar", key, icon), lambda key=key, col=col, icon=icon: SC.pillar_icon(key, icon, col))
            t = self.fit(name, 16 if r.width > 200 else 14, C["text"] if focus else (200, 220, 224), r.width - 10, spacing=2)
            ln = self.fit(lines.get(key) or "", 12 if r.width > 200 else 11, col if focus else C["muted"],
                          r.width - 12, spacing=1)
            iy = r.top + max(10, (r.height - (icon + 10 + t.get_height() + ln.get_height())) // 2)
            s.blit(ic, (r.centerx - icon // 2, iy))      # the icon and its words as one block, centred in the tile
            ty = iy + icon + 10
            s.blit(t, (r.centerx - t.get_width() // 2, ty))
            s.blit(ln, (r.centerx - ln.get_width() // 2, ty + t.get_height() + 2))
            self.hits_ribbon.append((r, "pillar", k))

    def draw_open(self):
        """Row two: the windows that are open. The cards share the line, so fewer windows mean larger cards and
        the row is never part empty. A on one brings it to the front."""
        s = self.screen
        self.hits_open = []
        wins = self.open_wins
        if not wins:
            return
        y, ch = self.band["open_y"], self.band["open_h"]
        self.head(y - 12 - 16, "OPEN", col=C["vfd"],
                  right="%d WINDOW%s  ·  1-%d SWITCHES" % (len(wins), "" if len(wins) == 1 else "S",
                                                           min(len(wins), OPEN_MAX)))
        n = len(wins)
        per = min(n, OPEN_MAX)
        sel = min(self.col[R_OPEN], n - 1)
        self.wfirst = max(0, min(self.wfirst, n - per if n > per else 0))
        if sel < self.wfirst:
            self.wfirst = sel
        elif sel >= self.wfirst + per:
            self.wfirst = sel - per + 1
        side = 20 if n > per else 0                       # room for the arrows, when there are more than fit
        cw = (W - 2 * MARGIN - 2 * side - (per - 1) * GAP) // per
        cy = y + ch // 2
        if self.wfirst > 0:
            pygame.draw.polygon(s, C["vfd"], [(6, cy), (16, cy - 10), (16, cy + 10)])
        if self.wfirst + per < n:
            pygame.draw.polygon(s, C["vfd"], [(W - 6, cy), (W - 16, cy - 10), (W - 16, cy + 10)])
        for k in range(self.wfirst, min(n, self.wfirst + per)):
            x = MARGIN + side + (k - self.wfirst) * (cw + GAP)
            focus = self.row == R_OPEN and k == sel and not self.menu
            r = pygame.Rect(x, y - (6 if focus else 0), cw, ch)
            self.win_card(s, r, wins[k], focus, number=k + 1 if k < 9 else None)
            self.hits_open.append((r, "win", k))

    def win_card(self, s, r, w, focus, rad=10, number=None):
        """One open window as a card: a picture of it, and - when the card is a different shape from the window -
        what the window is, written in the room the picture does not want. No part of a card is left blank."""
        ar = r.width / float(r.height)
        if BLEED[0] <= ar <= BLEED[1]:                    # near enough the window's own shape: picture alone
            pic, info, corners = pygame.Rect(r), None, (1, 1, 1, 1)
        elif ar > BLEED[1]:                               # a wide card: the picture, then what it is beside it
            pw = max(r.height, min(r.width - u(130), int(r.height * BLEED[1])))
            pic = pygame.Rect(r.left, r.top, pw, r.height)
            info, corners = pygame.Rect(pic.right, r.top, r.right - pic.right, r.height), (1, 0, 0, 1)
        else:                                             # a tall card: the picture across the top, the rest under
            ph = max(r.width // 3, min(r.height - u(74), int(r.width * 9 / 16.0)))
            pic = pygame.Rect(r.left, r.top, r.width, ph)
            info, corners = pygame.Rect(r.left, pic.bottom, r.width, r.bottom - pic.bottom), (1, 1, 0, 0)
        if focus:
            glow, p = self.focus_glow(r.width, r.height, C["vfd"])
            s.blit(glow, (r.left - 14 - p, r.top - 14 - p), special_flags=pygame.BLEND_RGB_ADD)
        pygame.draw.rect(s, C["glass2"] if focus else C["glass"], r, border_radius=rad)
        size = (pic.width, pic.height)
        if w.shot is not None:
            s.blit(w.pic((size, corners, rad), lambda sh: self.rounded(self.winfit(sh, size), rad, corners)),
                   pic.topleft)
        else:                                             # no picture yet: its icon, large, on the glass
            ic = max(32, min(72, pic.height // 2))
            icon = self.icon_for(w.entry, ic) if w.entry else None
            if icon:
                s.blit(icon, (pic.centerx - ic // 2, pic.centery - ic // 2 - (STRIP_H // 2 if info is None else 0)))
        if info is None:                                  # the name on a glass strip over the foot of the picture
            s.blit(self.graphic(("strip", pic.width), lambda pw=pic.width: self._strip(pw)),
                   (pic.left, pic.bottom - STRIP_H))
            ic = self.icon_for(w.entry, 18) if w.entry else None
            tx = pic.left + 10
            if ic:
                s.blit(ic, (tx, pic.bottom - STRIP_H + (STRIP_H - 18) // 2))
                tx += 24
            right = pic.right - 10
            if w.cpu is not None and pic.width > u(190):  # what it is costing, small, at the end of the strip
                load = C["red"] if w.cpu >= 85 else C["amber"] if w.cpu >= 50 else C["vfd2"]
                bits = [("%d%%" % round(w.cpu), load)]
                if w.mem and pic.width > u(260):
                    bits.append((fmt_bytes(w.mem), C["muted"]))
                for words, col in reversed(bits):
                    t = self.txt(words, 11, col, spacing=1)
                    right -= t.get_width()
                    s.blit(t, (right, pic.bottom - STRIP_H + (STRIP_H - t.get_height()) // 2))
                    right -= 10
            nm = self.fit(w.title.upper(), 12, C["text"] if focus else (200, 220, 224), right - 6 - tx, spacing=1)
            s.blit(nm, (tx, pic.bottom - STRIP_H + (STRIP_H - nm.get_height()) // 2))
        else:
            self.win_info(s, info, w, focus)
        pygame.draw.rect(s, C["vfd"] if focus else C["edge"], r, 2 if focus else 1, border_radius=rad)
        if focus:
            pygame.draw.rect(s, C["amber"], (r.left + 12, r.bottom - 4, r.width - 24, 3))
        if number:
            n = self.txt(str(number), 12, C["vfd"] if focus else C["vfd2"])
            nr = pygame.Rect(pic.left + 8, pic.top + 8, n.get_width() + 12, n.get_height() + 6)
            g = pygame.Surface(nr.size, pygame.SRCALPHA)
            pygame.draw.rect(g, (3, 10, 15, 225), g.get_rect(), border_radius=5)
            pygame.draw.rect(g, (*(C["vfd"] if focus else C["edge"]), 200), g.get_rect(), 1, border_radius=5)
            s.blit(g, nr.topleft)
            s.blit(n, (nr.left + 6, nr.top + 3))
        if w.iconic:
            hid = self.txt("HIDDEN", 10, C["amber"], spacing=2)
            hr = pygame.Rect(pic.right - hid.get_width() - 18, pic.top + 8, hid.get_width() + 10, hid.get_height() + 6)
            pygame.draw.rect(s, (8, 16, 22), hr, border_radius=4)
            pygame.draw.rect(s, C["amber"], hr, 1, border_radius=4)
            s.blit(hid, (hr.left + 5, hr.top + 3))

    def _strip(self, width):
        """The band a preview's name sits on: dark at the bottom, clear at the top, so the picture shows through."""
        g = pygame.Surface((width, STRIP_H), pygame.SRCALPHA)
        for i in range(STRIP_H):         # solid enough at the foot to read over a bright window, soft at its top
            a = int(110 + 145 * (i / max(1, STRIP_H - 1)) ** 0.5)
            pygame.draw.line(g, (4, 10, 16, a), (0, i), (width, i))
        return g

    def rounded(self, surf, rad=10, corners=(1, 1, 1, 1)):
        """A picture with its outside corners taken off, so it sits in the card instead of over it. Only the
        corners that are on the card's own edge are rounded: a picture that shares the card keeps its inner ones."""
        z = surf.get_size()
        m = self.graphic(("mask", z, rad, corners), lambda z=z: self._mask(z, rad, corners))
        out = surf.copy().convert_alpha()
        out.blit(m, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        return out

    @staticmethod
    def _mask(size, rad, corners=(1, 1, 1, 1)):
        tl, tr, br, bl = corners
        m = pygame.Surface(size, pygame.SRCALPHA)
        pygame.draw.rect(m, (255, 255, 255, 255), m.get_rect(), border_radius=0,
                         border_top_left_radius=rad if tl else 0, border_top_right_radius=rad if tr else 0,
                         border_bottom_right_radius=rad if br else 0, border_bottom_left_radius=rad if bl else 0)
        return m

    def win_info(self, s, r, w, focus):
        """What a window is, in the room its picture does not fill: its icon and name, how long the program has
        been running, what the app itself says it is doing when Openseason can ask it, and what it is costing the
        machine - the processor and memory of the program and everything it started, with a minute of history."""
        pad = 12
        ic = max(26, min(44 if r.height < 200 else 56, min(r.width - 2 * pad, (r.height - 2 * pad) // 2)))
        icon = self.icon_for(w.entry, ic) if w.entry else None
        x, y = r.left + pad, r.top + pad
        nx = x + ic + 10 if icon else x
        if icon:
            s.blit(icon, (x, y))
        big = r.width >= 300
        name = self.fit(w.title.upper(), 20 if big else 16, C["text"] if focus else (200, 220, 224),
                        r.right - pad - nx, spacing=1)
        s.blit(name, (nx, y))
        if w.iconic:
            sub, col = "HIDDEN", C["amber"]
        elif w.since:
            sub, col = "OPEN %s" % fmt_dur(max(0.0, time.time() - w.since)), C["vfd2"]
        else:
            sub, col = "", C["muted"]
        said = (w.name or "").strip()                     # what the window calls itself, when it adds anything
        detail = said if said.lower() not in ("", w.title.lower()) else ((w.entry.comment if w.entry else "") or "")
        st = self.app_state(w)
        if st and r.bottom - r.top - 2 * pad - max(ic, name.get_height()) - 8 < self.body_h(st):
            st = None                                     # no room for what the app says: its vitals instead
        used = name.get_height()
        if not st:                                        # what it is, unless the app itself has more to say
            line = "  ·  ".join(t for t in (sub, detail) if t)
            if line:
                t = self.fit(line, 12, col if not detail else C["muted"], r.right - pad - nx, spacing=1, bold=False)
                s.blit(t, (nx, y + used + 4))
                used += t.get_height() + 4
        y += max(ic, used) + 8
        if st:
            y = self.draw_app_state(s, pygame.Rect(x, y, r.width - 2 * pad, self.body_h(st)), st, big)
            if sub:                                       # how long it has been running, stamped in the corner
                t = self.txt(sub, 11, col, spacing=2)
                if r.bottom - pad - y >= t.get_height():
                    s.blit(t, (r.right - pad - t.get_width(), r.bottom - pad - t.get_height()))
        room = r.bottom - pad - y
        if room >= self.vitals_h() and r.width >= 2 * pad + 230:
            self.draw_vitals(s, pygame.Rect(x, y, r.width - 2 * pad, min(self.vitals_h() + 8, room)), w)
        elif not st and room >= u(15) and w.cpu is not None:
            s.blit(self.txt("%d%% CPU  ·  %s" % (round(w.cpu), fmt_bytes(w.mem)), 12, C["vfd2"], spacing=1), (x, y))

    def body_h(self, st):
        """How tall an app's own state needs to be."""
        h = self.txt(st["head"], 11, C["amber"], spacing=3).get_height() + 4
        h += self.txt("Ag", 18, C["text"]).get_height() + 2
        if st.get("sub"):
            h += self.txt("Ag", 13, C["vfd2"], bold=False).get_height()
        return h

    def draw_app_state(self, s, r, st, big):
        """What the app itself says it is doing. Returns where it ends."""
        y = r.top
        t = self.txt(st["head"], 11, st.get("tint") or C["amber"], spacing=3)
        s.blit(t, (r.left, y))
        y += t.get_height() + 4
        t = self.fit(st["big"], 18 if big else 15, C["text"], r.width)
        s.blit(t, (r.left, y))
        y += t.get_height() + 2
        if st.get("sub"):
            t = self.fit(st["sub"], 13, C["vfd2"], r.width, bold=False)
            s.blit(t, (r.left, y))
            y += t.get_height()
        return y + 6

    def vitals_h(self):
        """How tall a window's gauges need to be: a name, the segments, and the reading."""
        return self.txt("CPU", 11, C["amber"], spacing=2).get_height() + u(13) + \
            self.txt("0%", 12, C["vfd2"]).get_height() + 4

    def app_state(self, w):
        """What an app says it is doing, for the apps Openseason already talks to. None for anything else, which
        is then shown by what it is costing the machine instead."""
        app = (w.entry.id if w.entry else (w.cls or "")).lower()
        if "orbiter" in app:
            o = self.feeds.orbiter
            if o and o.get("state") == "playing" and (o.get("title") or o.get("name")):
                return {"head": "NOW PLAYING", "tint": C["magenta"], "big": str(o.get("title") or o.get("name")),
                        "sub": "  ·  ".join(t for t in (str(o.get("artist") or ""),
                                                        ("CH %s  %s" % (o["num"], o.get("name") or "")).strip()
                                                        if o.get("num") else "") if t.strip())}
            if o and o.get("state"):
                return {"head": "ORBITER", "tint": C["magenta"], "big": str(o["state"]).upper(),
                        "sub": "LINK %s" % str(o.get("link") or "?").upper()}
            return None
        if "spectral" in app:
            hs = self.hubst
            if not isinstance(hs, dict):
                return None
            mode = (hs.get("mode") or {}).get("mode") or "idle"
            data = hs.get("data") or {}
            if mode == "listen" and isinstance(data.get("freq"), (int, float)):
                return {"head": "LISTENING", "tint": C["vfd"], "big": "%.3f MHz" % data["freq"],
                        "sub": "  ·  ".join(t for t in (str(data.get("mode") or "").upper(),
                                                        str(data.get("name") or "")) if t)}
            return {"head": "SPECTRAL", "tint": C["vfd"], "big": mode.upper(), "sub": ""}
        return None

    def draw_vitals(self, s, r, w):
        """The processor and memory of the program behind a window, and the last minute of its load. The deck
        draws its own vitals this way, so a window's read the same."""
        if w.cpu is None and w.mem is None:
            return
        gaps = []
        if w.cpu is not None:
            gaps.append(("CPU", min(1.0, w.cpu / 100.0), "%d%%" % round(w.cpu)))
        if w.mem is not None:
            gaps.append(("MEM", min(1.0, w.mem / float(w.ram)) if w.ram else 0.0, fmt_bytes(w.mem)))
        lab_h = self.txt("CPU", 11, C["amber"], spacing=2).get_height()
        cw = u(112)
        x = r.left
        for lab, frac, val in gaps:
            s.blit(self.txt(lab, 11, C["amber"], spacing=2), (x, r.top))
            L.gauge(s, (x, r.top + lab_h + 2), frac, segs=7, sw=u(8), sh=u(10), gap=3)
            s.blit(self.txt(val, 12, C["vfd2"]), (x, r.top + lab_h + u(13)))
            x += cw
        if r.right - x < u(130) or len(w.trace) < 2:
            return
        s.blit(self.txt("LAST MINUTE", 10, C["muted"], spacing=2), (x, r.top))
        self.draw_trace(s, pygame.Rect(x, r.top + lab_h + 2, r.right - x, r.bottom - r.top - lab_h - 2),
                        list(w.trace))

    def draw_trace(self, s, r, vals):
        """A minute of readings, drawn the way the deck draws a trace: a dim grid and a line over it."""
        pygame.draw.rect(s, (6, 14, 20), r, border_radius=4)
        for i in range(0, r.width, u(22)):
            pygame.draw.line(s, (12, 26, 34), (r.left + i, r.top), (r.left + i, r.bottom))
        if len(vals) < 2:
            return
        n = min(len(vals), r.width)
        vals = vals[-n:]
        step = r.width / float(n - 1)
        pts = [(r.left + i * step, r.bottom - 2 - v * (r.height - 5)) for i, v in enumerate(vals)]
        pygame.draw.lines(s, C["vfd"], False, pts, 2)

    def draw_bottom(self):
        s = self.screen
        by = H - BOT_H
        if self.overlays:
            return
        if self.stack:
            scr = self.stack[-1]
            hx = U.hint(self, s, -1000, by + 10, scr.hints()) + 1000       # measure, then draw at the right edge
            U.hint(self, s, W - hx - 12, by + 10, scr.hints())
            s.blit(self.fit(scr.about() or "", 13, C["muted"], W - hx - 60, bold=False), (18, by + 11))
            return
        on_win = self.row == R_OPEN and self.open_wins and not self.menu
        items = [("d", "MOVE"), ("A", "SWITCH TO" if on_win else "OPEN"), ("B", "HIDE"),
                 ("Y", "MORE" if on_win else "QUICK SETTINGS")]
        hx = U.hint(self, s, -1000, by + 10, items) + 1000
        U.hint(self, s, W - hx - 12, by + 10, items)
        if on_win:
            w = self.open_wins[min(self.col[R_OPEN], len(self.open_wins) - 1)]
            about = "%s%s" % (w.name or w.title, " (hidden)" if w.iconic else "")
        elif self.row == R_DECK and not self.menu:
            about = SC.PILLARS[self.col[R_DECK]][2].sub
        else:
            about = "Openseason %s" % VERSION
        s.blit(self.fit(about, 13, C["muted"], W - hx - 60, bold=False), (18, by + 11))

    def draw_menu(self):
        s = self.screen
        self.hits_menu = []
        s.blit(self.graphic("shade", lambda: self._shade()), (0, 0))
        if isinstance(self.menu, tuple):
            title, msg = CONFIRM[self.menu[1]]
            r = pygame.Rect(W // 2 - 340, H // 2 - 100, 680, 200)
            L.panel(s, r, accent=C["magenta"])
            t = self.txt(title, 20, C["magenta"], spacing=3)
            s.blit(t, (r.centerx - t.get_width() // 2, r.top + 28))
            for i, t in enumerate(U.wrap_lines(self, msg, 14, C["text"], r.width - 48, maxlines=2)):
                s.blit(t, (r.centerx - t.get_width() // 2, r.top + 72 + i * u(20)))
            for kind, letter, lab, x in (("yes", "A", "YES", r.centerx - 130), ("no", "B", "NO", r.centerx + 30)):
                L.button_glyph(s, (x, r.bottom - 42), letter, r=12)
                lt = self.txt(lab, 14, C["amber"], spacing=2)
                s.blit(lt, (x + 20, r.bottom - 42 - lt.get_height() // 2))
                self.hits_menu.append((pygame.Rect(x - 16, r.bottom - 60, 110, 36), kind, 0))
            return
        rows = self.menu_rows()
        rp = 42 + u(18) - 18                      # a row's pitch
        mw = min(W - 80, u(560))
        r = pygame.Rect(W // 2 - mw // 2, max(TOP_H + 8, min(92, H - BOT_H - 8 - (112 + len(rows) * rp))), mw, 112 + len(rows) * rp)
        self.hits_menu.append((r, "panel", 0))
        L.panel(s, r)
        s.blit(self.txt("QUICK SETTINGS", 18, C["amber"], spacing=4), (r.left + 24, r.top + 18))
        for i, (key, label, value) in enumerate(rows):
            y = r.top + 60 + i * rp
            sel = i == self.msel
            rr = pygame.Rect(r.left + 14, y, r.width - 28, rp - 6)
            if sel:
                pygame.draw.rect(s, C["glass2"], rr, border_radius=4)
                pygame.draw.rect(s, C["vfd2"], rr, 1, border_radius=4)
                pygame.draw.rect(s, C["amber"], (rr.left, rr.top + 6, 4, rr.height - 12))
            col = C["red"] if key in ("reboot", "poweroff") else (C["text"] if sel else (190, 210, 214))
            lt = self.txt(label, 15, col, spacing=1)
            s.blit(lt, (r.left + 30, rr.centery - lt.get_height() // 2))
            self.hits_menu.append((rr, "row", i))
            if value:
                vcol = C["vfd"] if value == "ON" else C["muted"] if value in ("OFF", "--") else C["text"]
                vt = self.txt(value, 15, vcol)
                vx = rr.right - 16 - vt.get_width()
                if key in ("vol", "bright"):
                    vx -= 30
                    for kind, x0, sgn in (("vol-", vx - 26, -1), ("vol+", rr.right - 34, 1)):
                        cy = rr.centery
                        pts = [(x0 + 9 + 5 * sgn, cy), (x0 + 9 - 5 * sgn, cy - 7), (x0 + 9 - 5 * sgn, cy + 7)]
                        pygame.draw.polygon(s, C["amber"] if sel else C["muted"], pts)
                        self.hits_menu.append((pygame.Rect(x0, y, 18, rp - 6), kind, i))
                s.blit(vt, (vx, rr.centery - vt.get_height() // 2))
        hy = r.bottom - 40
        hx = r.left + 24
        for letter, lab in (("A", "CHOOSE"), ("B", "CLOSE")):
            L.button_glyph(s, (hx + 11, hy + 12), letter, r=11)
            t = self.txt(lab, 12, C["amber"], spacing=2)
            s.blit(t, (hx + 28, hy + 12 - t.get_height() // 2))
            hx += 28 + t.get_width() + 24
        L.dpad_glyph(s, (hx + 11, hy + 12), 11, axis="h")
        t = self.txt("ADJUST", 12, C["amber"], spacing=2)
        s.blit(t, (hx + 28, hy + 12 - t.get_height() // 2))

    def _shade(self):
        shade = pygame.Surface((W, H), pygame.SRCALPHA, 32)
        shade.fill((0, 0, 0, 165))
        return shade

    def toast_rect(self):
        """Home: just above the hint bar, where the eye already is; a pillar screen: on its bottom bar, over the line
        about what has focus, so it never covers what the screen shows (a menu's last rows, a terminal's prompt)."""
        if not self.stack:
            t = self.txt(self.toast[0], 15, C["text"], spacing=2)
            return t, t.get_rect(center=(W // 2, H - BOT_H - 20)).inflate(32, 12)
        t = self.fit(self.toast[0], 15, C["text"], W - 80, spacing=2)
        return t, pygame.Rect(0, H - BOT_H + 1, W, BOT_H - 1)      # the whole bar, for as long as it lasts

    def draw_toast(self):
        if not self.toast:
            return
        t, rr = self.toast_rect()
        if self.stack:                           # on a pillar screen's bottom bar: the bar itself turns into the notice
            pygame.draw.rect(self.screen, (8, 16, 26), rr)
            pygame.draw.line(self.screen, C["vfd2"], rr.topleft, rr.topright)
        else:
            pygame.draw.rect(self.screen, (8, 16, 26), rr, border_radius=8)
            pygame.draw.rect(self.screen, C["vfd2"], rr, 1, border_radius=8)
        self.screen.blit(t, t.get_rect(center=rr.center))

    def got_hub(self, r):
        self.hub_due = time.time() + (4 if self.visible and not self.stack else 20)
        self.hubst = None if isinstance(r, Exception) else r
        self.pokes.add("hub")
        self.new_alerts()

    # ------------------------------------------------------------------ weather and emergency alerts
    def alerts(self):
        """The alerts in force that Spectral's weather watch heard, loudest first (tests are not alerts)."""
        wx = (self.hubst or {}).get("wx") or {}
        now = time.time()
        return [a for a in wx.get("active") or [] if isinstance(a, dict) and a.get("kind") != "test"
                and (a.get("expires") or 0) > now]

    def alert_words(self, a, until=True):
        t = time.localtime(a.get("expires") or 0)
        when = time.strftime("%H:%M" if self.clock24 else "%I:%M %p", t).lstrip("0")
        return "%s%s" % (str(a.get("event_name") or "ALERT").upper(), ("  UNTIL %s" % when) if until else "")

    def new_alerts(self):
        """Say a new alert once: a long toast here, and a desktop notice so it is seen over any other app."""
        if self.hubst is None:
            return
        cur = {a.get("raw") for a in self.alerts()}
        first, seen = self.wx_seen is None, self.wx_seen or set()
        self.wx_seen = cur | (seen & cur)
        for a in self.alerts():
            if a.get("raw") in seen:
                continue
            self.log("alert: %s (%s)" % (a.get("event"), a.get("kind")))
            if first and time.time() - (a.get("heard") or 0) > 120:
                continue                             # heard before Openseason started: shown, not announced again
            words = self.alert_words(a)
            self.say(words, 12)
            self.dirty = True
            if shutil.which("notify-send") and not self.demo:
                try:
                    subprocess.Popen(["notify-send", "-u", "critical" if a.get("kind") == "warning" else "normal",
                                      "-a", "Openseason", words.title(), "Heard on the weather radio. Open Openseason for the details."],
                                     env=self.child_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except OSError:
                    pass

    # ------------------------------------------------------------------ the SITREP
    def sitrep(self):
        """Five lines that answer: am I powered, can I talk, is weather coming, where am I, is something with me.
        Each is (label, level, words); level is "ok", "warn", "bad" or "off". Only from what is already known."""
        d = self.sys.get()
        rows = []
        bat = d.get("bat")
        if bat is None:
            rows.append(("POWER", "ok" if d.get("ac") else "off", "ON AC POWER" if d.get("ac") else "NO BATTERY FOUND"))
        else:
            st = d.get("bat_state") or ""
            more = "CHARGING" if st == "charging" else "FULL" if st == "full" else \
                ("ABOUT %s LEFT" % fmt_dur(d["bat_hours"] * 3600)) if d.get("bat_hours") else "ON BATTERY"
            low = st not in ("charging", "full")
            rows.append(("POWER", "bad" if bat < 15 and low else "warn" if bat < 30 and low else "ok", "%d%%  %s" % (bat, more)))
        m = self.feeds.mesh
        on = [k for k, v in m.items() if v["on"]]
        unread = sum(v["unread"] for v in m.values())
        if on:
            names = " + ".join({"mc": "MESHCORE", "mt": "MESHTASTIC"}[k] for k in sorted(on))
            rows.append(("COMMS", "ok", "%s ON AIR%s" % (names, ("  %d NEW" % unread) if unread else "")))
        elif m:
            rows.append(("COMMS", "warn", "MESH RADIO OFF"))
        else:
            rows.append(("COMMS", "off", "NO MESH  (SPECTRAL'S MESH IS NOT RUNNING)"))
        hs = self.hubst
        wx = (hs or {}).get("wx")
        al = self.alerts()
        if al:
            a = al[0]
            rows.append(("WEATHER", "bad" if a.get("kind") == "warning" else "warn",
                         self.alert_words(a) + (("  +%d MORE" % (len(al) - 1)) if len(al) > 1 else "")))
        elif hs is None:
            rows.append(("WEATHER", "off", "NO WATCH  (SPECTRAL IS NOT RUNNING)"))
        elif not isinstance(wx, dict) or not wx.get("have"):
            rows.append(("WEATHER", "off", "NO WATCH  (NEEDS SPECTRAL 0.3)"))
        elif not wx.get("on"):
            rows.append(("WEATHER", "off", "WATCH OFF  (LISTEN TURNS IT ON)"))
        elif not wx.get("tuned"):
            rows.append(("WEATHER", "warn", "WATCH PAUSED: THE RECEIVER IS ELSEWHERE"))
        elif not wx.get("hearing"):
            rows.append(("WEATHER", "warn", "WATCH ON, BUT NO SOUND FROM THE RECEIVER"))
        elif wx.get("station") is False:
            rows.append(("WEATHER", "warn", "WATCH ON, BUT NO NOAA STATION IS HEARD"))
        else:
            rows.append(("WEATHER", "ok", "WATCHING NOAA  NO ALERTS"))
        fx = self.gps.fix
        if fx.ok():
            sats = ("  %d SATS" % fx.used) if getattr(fx, "used", None) else ""
            rows.append(("POSITION", "ok", "%dD FIX  GRID %s%s" % (fx.mode, maidenhead(fx.lat, fx.lon), sats)))
        else:
            rows.append(("POSITION", "warn", "NO FIX YET") if self.gps.state == "up" else ("POSITION", "off", "NO GPS"))
        rd = (hs or {}).get("radar")
        v = SC.Sense.view(rd) if isinstance(rd, dict) and rd.get("devs") is not None else None
        if v is None and self.sense_view and time.time() - self.sense_view[0] < 600:
            v = self.sense_view[1]
        if v is None:
            rows.append(("AROUND", "off", "NOT LOOKING  (SENSE LOOKS)"))
        elif v["sep"]:
            near = ""
            if v["near"]:
                near = "  NEAREST %s" % (("%d FT" % round(v["near"] * 3.28084)) if self.imperial else "%.1f M" % v["near"])
            rows.append(("AROUND", "warn", "%d TRACKER%s AWAY FROM %s OWNER%s" % (
                v["sep"], "" if v["sep"] == 1 else "S", "ITS" if v["sep"] == 1 else "THEIR", near)))
        else:
            rows.append(("AROUND", "ok", "NO STRAY TRACKERS  %d BLUETOOTH  %d WI-FI" % (v["bt"], v["wifi"])))
        return rows

    def frame(self):
        """What the rows hold this frame: the windows that are open, and where the three rows sit because of them.
        Taken once a frame so a window appearing mid-frame cannot move a row that is already drawn."""
        self.open_wins = self.wins.open() if (self.wins and not self.stack) else []
        if self.open_wins:                               # the cursor stays on the window it was on, wherever the
            at = [w.wid for w in self.open_wins]         # row has had to put it
            if self.sel_wid in at:
                self.col[R_OPEN] = at.index(self.sel_wid)
            else:
                self.col[R_OPEN] = min(self.col[R_OPEN], len(at) - 1)
                self.sel_wid = at[self.col[R_OPEN]]
        band = BAND_OPEN if self.open_wins else BAND_PLAIN
        if band is not self.band:        # the first window opened, or the last one closed: every row has moved, and
            self.dirty = True            # a row whose own content did not change would otherwise keep its old place
        self.band = band
        self.sects = SECTIONS if self.open_wins else SECTIONS_PLAIN
        if self.row == R_OPEN and not self.open_wins:   # the last window closed: the focus comes back to the deck
            self.row = R_DECK

    def row_len(self, row):
        return len(SC.PILLARS) if row == R_DECK else len(self.open_wins)

    def open_entry_for(self, cls):
        """The .desktop entry a window belongs to, for its icon: by its class, then by what started it."""
        c = (cls or "").lower()
        if not c:
            return None
        for e in self.apps:
            if e.id.lower() == c or os.path.basename((e.exec or "").split(" ")[0] or "").lower() == c:
                return e
        for i in (c, c.replace(" ", "-"), "org.kde." + c, c.split(".")[-1]):
            e = A.load(i)
            if e:
                return e
        return None

    def sig(self, name, d):
        """What a section shows, as a value to compare: it is redrawn only when this changes."""
        def rnd(v):
            return None if v is None else int(round(v))
        if name == "top":
            return (self.banner(), bool(self.driven()), d.get("wifi_on"), d.get("wifi_ssid"), bars(d.get("wifi_signal")), d.get("bt"), d.get("volume"),
                    d.get("muted"), d.get("bat"), d.get("bat_state"), d.get("ac"))
        if name == "hero":
            return (int(time.time()), self.clock24)
        if name == "sys":
            return tuple(self.sitrep())
        if name == "ribbon":
            return (self.row, self.col[R_DECK], self.band["deck_cols"], bool(self.menu),
                    tuple(sorted(self.pillar_lines().items())))
        if name == "open":
            return (self.row, self.col[R_OPEN], self.wfirst, bool(self.menu),
                    tuple((w.wid, w.title, w.iconic, w.gen, None if w.cpu is None else round(w.cpu),
                           (w.mem or 0) >> 22) for w in self.open_wins))        # memory in steps of 4 MB
        return (self.row, tuple(self.col), bool(self.menu),
                tuple(w.wid for w in self.open_wins))                                                  # bottom

    def render(self):
        """Draw what changed. Home: a full frame after any input, with the menu or a toast up, for a screenshot and
        once a minute; otherwise only the sections whose content changed, copied to the screen alone. A pillar
        screen or a pop-up: whole, but only after input, an answer it asked for, news it shows (its wants) or a new
        minute; otherwise the status bar alone, when what it shows changed."""
        now = time.time()
        self.frame()
        pokes, self.pokes = self.pokes, set()
        stale = now - self.full_t > 60
        if self.stack or self.overlays or self.menu:
            # a layer covers Home: draw it whole, but only when something it shows may have changed
            want = {"bg", "minute"} | (self.stack[-1].wants if self.stack else {"sys"} if self.menu else set())
            full = bool(self.dirty or self.shot_req or stale or (pokes & want))
            names = ("top",) if (pokes and not full and self.stack and not (self.overlays or self.menu)) else ()
        else:
            # Home: the sections whose content changed, around a toast (it sits over the ribbon)
            want = set()
            full = bool(self.dirty or self.shot_req or stale)
            tr = self.toast_rect()[1] if self.toast else None
            names = tuple(n for n, r in self.sects.items() if not (tr and r.colliderect(tr))) if pokes else ()
        if not (full or names):
            return
        if full and self.perf:
            why = "input" if self.dirty else "shot" if self.shot_req else "minute" if stale else \
                "+".join(sorted(pokes & want)) or "?"
            self.why[why] = self.why.get(why, 0) + 1
        t0 = time.perf_counter()
        d = self.sys.get()
        bg = self.background(plain=bool(self.stack))
        draw = {"top": self.draw_top, "hero": self.draw_clock, "sys": self.draw_system, "ribbon": self.draw_ribbon,
                "open": self.draw_open, "bottom": self.draw_bottom}
        disp = pygame.display.get_surface()
        if full:
            self.dirty = False
            self.full_t = now
            self.screen.blit(bg, (0, 0))
            for name, rect in (self.sects.items() if not self.stack else ()):
                self.sigs[name] = self.sig(name, d)
                self.screen.set_clip(rect)
                draw[name]()
            self.screen.set_clip(None)
            if self.stack:
                self.sigs.clear()                   # Home is drawn whole when it comes back
                self.sigs["top"] = self.sig("top", d)
                self.draw_top()
                self.stack[-1].draw(self.screen)
                self.draw_bottom()
            if self.menu:
                self.draw_menu()
            for ov in self.overlays:
                self.screen.blit(self.graphic("shade", lambda: self._shade()), (0, 0))
                ov.draw(self, self.screen)
            self.draw_toast()
            if self.canvas:
                disp.blit(self.screen, (0, 0))
            pygame.display.flip()
            kind = "full"
        else:
            rects = []
            for name in names:
                rect = self.sects[name]
                if not rect.height:
                    continue
                sg = self.sig(name, d)
                if sg == self.sigs.get(name):
                    continue
                self.sigs[name] = sg
                self.screen.set_clip(rect)
                self.screen.blit(bg, rect, rect)
                draw[name]()
                rects.append(rect)
            self.screen.set_clip(None)
            if not rects:
                return
            if self.canvas:
                for r in rects:
                    disp.blit(self.screen, r, r)
            pygame.display.update(rects)
            kind = "part"
        st = self.stats[kind]
        st[0] += 1
        st[1] += time.perf_counter() - t0
        if self.shot_req:
            self.shot_req = False
            self.shot_n += 1
            pygame.image.save(disp, os.path.join(os.environ["OPENSEASON_SHOT_DIR"], "shot-%02d.png" % self.shot_n))

    # ------------------------------------------------------------------ loop
    def run(self):
        last_sec, last_min, mark = -1, -1, time.time()
        try:
            while self.running:
                now = time.time()
                wait = min(POLL if self.visible else 0.25, 1.0 - now % 1.0 + 0.002)
                for t in ((self.toast or (0, 0))[1], self.hide_at or 0):
                    if t > now:
                        wait = min(wait, t - now + 0.002)
                self.wake.wait(max(0.001, wait))       # pygame's own event.wait() spins: never use it here
                self.wake.clear()
                for e in pygame.event.get():
                    self.pygame_event(e)
                self.handle_queue()
                now = time.time()
                if RAISE.is_set():
                    RAISE.clear()
                    home = os.path.join(self.rundir(), "home")
                    wins = os.path.join(self.rundir(), "windows")
                    if os.path.exists(wins):
                        self.drop(wins)
                        self.go_home()
                        self.open_windows()
                        self.log("show: every window, asked for")
                    elif os.path.exists(home):
                        self.drop(home)
                        self.go_home()
                        self.log("show: the Home button")
                    else:
                        self.log("show: asked by a second start")
                    self.show()
                if self.toast and now > self.toast[1]:
                    self.toast = None
                    self.dirty = True
                if self.hide_at and now >= self.hide_at:
                    self.hide_at = None
                    self.hide("an app was opened")
                if self.visible and now - self.apps_t > 300:
                    self.load_apps()
                if int(now) != last_sec:
                    last_sec = int(now)
                    self.pokes.add("tick")
                    if last_sec // 60 != last_min:
                        last_min = last_sec // 60
                        self.pokes.add("minute")
                if self.visible and self.stack:
                    self.stack[-1].tick(now)
                if now >= self.hub_due:                   # Spectral: for Home's tiles, and for alerts wherever we are
                    self.hub_due = now + 3600
                    self.bg(lambda: self.hub.get("/api/state", timeout=3), self.got_hub)
                if self.visible or self.shot_req:
                    self.render()
                if self.perf and now - mark > 10:
                    f, p_ = self.stats["full"], self.stats["part"]
                    self.log("perf: %d full frames %.1f ms, %d partial %.1f ms, over %d s%s" % (
                        f[0], 1000 * f[1] / max(1, f[0]), p_[0], 1000 * p_[1] / max(1, p_[0]), round(now - mark),
                        ("; full for " + ", ".join("%s %d" % kv for kv in sorted(self.why.items()))) if self.why else ""))
                    self.stats = {"full": [0, 0.0], "part": [0, 0.0]}
                    self.why = {}
                    mark = now
        finally:
            self.log("quit")
            for t in self.terms:              # as closing a terminal window does: its programs are hung up
                t.close()
            self.sys.stop = self.feeds.stop = self.gps.stop = True
            if self.wins:
                self.wins.stop()
            pygame.quit()


def main():
    ap = argparse.ArgumentParser(description="Openseason - a console-style home screen for the uConsole and other decks")
    ap.add_argument("--windowed", action="store_true", help="run in a window instead of full screen")
    ap.add_argument("--demo", action="store_true", help="show made-up system values (for screenshots); no switch does anything")
    ap.add_argument("--home", action="store_true", help="the Home button: bring Openseason to the front at its Home screen "
                    "(starts it when it is not running)")
    ap.add_argument("--windows", action="store_true", help="bring Openseason to the front showing every open window "
                    "(starts it when it is not running)")
    ap.add_argument("--write-icon", metavar="PNG", help="write the app icon and exit")
    ap.add_argument("--wait-lock", type=float, default=0, metavar="SECS", help=argparse.SUPPRESS)  # a restart
    ap.add_argument("--version", action="version", version="Openseason " + VERSION)
    args = ap.parse_args()
    try:
        os.chdir(os.path.expanduser("~"))
    except OSError:
        os.chdir("/")
    if args.write_icon:
        if args.write_icon.lower().endswith(".svg"):
            with open(args.write_icon, "w") as f:
                f.write(BK.svg())
        else:
            pygame.image.save(make_icon(128), args.write_icon)
        return 0
    if args.demo:
        os.environ["OPENSEASON_DEMO"] = "1"
    paths = S.Paths()
    signal.signal(signal.SIGUSR2, lambda *a: RAISE.set())    # before the lock: a second start may ask at once
    lock = S.single_instance(paths)
    end = time.time() + max(0.0, min(args.wait_lock, 60.0))
    while lock is None and time.time() < end:       # a restart after an update: the one before is quitting
        time.sleep(0.2)
        lock = S.single_instance(paths)
    if lock is None:
        if args.home or args.windows:      # the running one sees this file when the signal wakes it
            run = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or paths.state, "openseason")
            try:
                os.makedirs(run, mode=0o700, exist_ok=True)
                open(os.path.join(run, "windows" if args.windows else "home"), "w").close()
            except OSError:
                pass
        asked = S.wake_running(paths, signal.SIGUSR2)
        print("Openseason is already running%s." % ("; bringing it to the front" if asked else ""), file=sys.stderr)
        return 0
    App(args).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
