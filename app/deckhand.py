#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Deckhand: a console-style home screen for the ClockworkPi uConsole and other Linux cyberdecks.

A full-screen, D-pad launcher with live tiles: the clock, battery, temperature, memory and disk; your apps; what
is playing; the GPS; the mesh radios; the network and the SDRs plugged in. Keypad: D-pad moves, A opens, B hides
Deckhand, Y opens quick settings. Keyboard: arrows, Enter, Esc, Tab, 1-9 open apps, Q quits. The trackball works
too.
"""

import argparse
import io
import json
import locale
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time

ORIG_ENV = dict(os.environ)          # apps started from Deckhand get the environment Deckhand was started with
os.environ.setdefault("SDL_VIDEO_X11_WMCLASS", "Deckhand")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_FRAMEBUFFER_ACCELERATION", "0")
os.environ.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")

import pygame  # noqa: E402

import addons as AD  # noqa: E402
import apps as A  # noqa: E402
import engine as E  # noqa: E402
import kalicat as K  # noqa: E402
import library as LB  # noqa: E402
import look as L  # noqa: E402
import screens as SC  # noqa: E402
import store as S  # noqa: E402
import sysinfo as SI  # noqa: E402
from feeds import Feeds  # noqa: E402
from gps import GPS  # noqa: E402
import ui as U  # noqa: E402

VERSION = "0.4.0"
C = L.C
W, H = L.W, L.H
TOP_H, BOT_H, MARGIN, GAP = 46, 40, 24, 16
HERO = pygame.Rect(MARGIN, 62, 594, 200)
SYS = pygame.Rect(HERO.right + GAP, 62, W - MARGIN - HERO.right - GAP, 200)
RIBBON_Y, TILE_W, TILE_H, ICON = 300, 140, 150, 64
CARDS_Y, CARD_H = 492, 172
FAV_Y, FAV_W, FAV_H, FAV_ICON = 520, 140, 132, 52
# The screen in six parts that are redrawn on their own when what they show changes. Each part draws only inside
# its own rectangle (focus glows are cut at its edges), so any part can be redrawn alone.
SECTIONS = {
    "top": pygame.Rect(0, 0, W, TOP_H),
    "hero": pygame.Rect(0, TOP_H, HERO.right + GAP // 2, 268 - TOP_H),
    "sys": pygame.Rect(HERO.right + GAP // 2, TOP_H, W - HERO.right - GAP // 2, 268 - TOP_H),
    "ribbon": pygame.Rect(0, 268, W, 480 - 268),
    "cards": pygame.Rect(0, 480, W, H - BOT_H - 480),
    "bottom": pygame.Rect(0, H - BOT_H, W, BOT_H),
}
POLL = 0.05                           # how often the window's own events are checked while shown (20 a second)
WINDOW_EVENTS = {pygame.WINDOWMINIMIZED: "minimized", pygame.WINDOWHIDDEN: "hidden", pygame.WINDOWRESTORED: "restored",
                 pygame.WINDOWSHOWN: "shown", pygame.WINDOWMAXIMIZED: "maximized", pygame.WINDOWEXPOSED: "exposed",
                 pygame.VIDEOEXPOSE: "videoexpose", pygame.WINDOWFOCUSGAINED: "focus in",
                 pygame.WINDOWFOCUSLOST: "focus out"}
VIOLET = (186, 120, 255)
GREEN = (110, 230, 140)
SPECTRAL_IDS = ("spectral", "digitalis-wireless")
RAISE = threading.Event()             # a second start asked us to come to the front (SIGUSR2)
CONFIRM = {
    "wifi_off": ("SWITCH WI-FI OFF?", "Remote connections (SSH, Remote Help, web pages) will drop."),
    "bt_off": ("SWITCH BLUETOOTH OFF?", "Bluetooth devices and any phone link will disconnect."),
    "reboot": ("RESTART THE DECK?", "Unsaved work in open apps will be lost."),
    "poweroff": ("POWER OFF THE DECK?", "Unsaved work in open apps will be lost."),
}


# --------------------------------------------------------------------------- small helpers
def make_icon(size=64):
    s = pygame.Surface((size, size), pygame.SRCALPHA, 32)
    pygame.draw.rect(s, (6, 10, 20), (0, 0, size, size), border_radius=size // 5)
    pygame.draw.rect(s, C["amber2"], (0, 0, size, size), max(1, size // 32), border_radius=size // 5)
    g = size * 0.14
    w = (size - 3 * g) / 2
    for i in range(2):
        for j in range(2):
            r = pygame.Rect(int(g + i * (w + g)), int(g + j * (w + g)), int(w), int(w))
            if (i, j) == (0, 0):
                pygame.draw.rect(s, C["amber"], r, border_radius=max(2, size // 16))
            else:
                pygame.draw.rect(s, C["vfd"], r, max(1, size // 32), border_radius=max(2, size // 16))
    pygame.draw.circle(s, C["magenta"], (int(size - g - w / 2), int(size - g - w / 2)), max(2, size // 14))
    return s


def maidenhead(lat, lon):
    lon, lat = max(-180.0, min(179.9999, lon)) + 180, max(-90.0, min(89.9999, lat)) + 90
    return (chr(65 + int(lon // 20)) + chr(65 + int(lat // 10)) + str(int(lon % 20 // 2)) + str(int(lat % 10)) +
            chr(97 + int(lon % 2 * 12)) + chr(97 + int(lat % 1 * 24)))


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
    def __init__(self, args):
        self.args = args
        self.paths = S.Paths()
        self.log = S.Log(self.paths.log)
        self.set = S.load_settings(self.paths)
        self.demo = SI.demo()
        self.q = queue.Queue()
        self.wake = threading.Event()  # set by the other threads when they post news (keys, data)
        self.log("start: Deckhand %s%s" % (VERSION, " (demo values)" if self.demo else ""))
        pygame.display.init()
        pygame.font.init()
        pygame.display.set_caption("Deckhand")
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
                self.xkeys = XKeys(self.wid, self.post)
            except Exception as exc:  # noqa: BLE001
                self.log("keypad: X listener unavailable (%s)" % exc.__class__.__name__)
        self.clock24 = use_24h(self.set.get("clock24"))
        self.imperial = use_imperial(self.set.get("units"))
        self.host = "UCONSOLE" if self.demo else socket.gethostname().split(".")[0].upper()[:20]
        self.sys = SI.SysInfo(self.post)
        self.feeds = Feeds(self.post)
        self.gps = GPS(os.environ.get("DECKHAND_GPSD") or self.set.get("gpsd") or "127.0.0.1:2947", self.post, self.log)
        self.row = 0                   # 0 = apps, 1 = cards
        self.col = [0, 0]
        self.first = 0                 # first app shown in the row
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
        self.hits_ribbon, self.hits_cards, self.hits_menu = [], [], []
        self.sigs = {}                 # what each section showed when it was last drawn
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
        self.know_line = None
        self.recent = self.load_recent()
        self.load_catalogue()
        self.bg(self.count_books, lambda n: setattr(self, "know_line", ("%d BOOK%s" % (n, "" if n == 1 else "S")) if isinstance(n, int) and n else "SET UP"))
        self.hide_at = None
        self.running = True
        self.shot_req = False
        self.shot_n = 0
        signal.signal(signal.SIGTERM, lambda *a: setattr(self, "running", False))
        if os.environ.get("DECKHAND_SHOT_DIR"):
            signal.signal(signal.SIGUSR1, lambda *a: setattr(self, "shot_req", True))
        self.perf = os.environ.get("DECKHAND_PERF")
        self.debug = os.environ.get("DECKHAND_DEBUG")      # window events and every input in the log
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
        cur = self.apps[self.col[0]].id if self.apps and self.col[0] < len(self.apps) else None
        n = len(self.apps)
        self.apps = A.app_list(self.set.get("apps"))
        self.apps_t = time.time()
        self.inst = {}
        ids = [e.id for e in self.apps]
        self.col[0] = ids.index(cur) if cur in ids else min(self.col[0], max(0, len(ids) - 1))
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

    def open_entry(self, e, what=None):
        if e is None:
            self.say("%s IS NOT INSTALLED" % (what or "THAT APP"))
            return
        if A.launch(e, ORIG_ENV):
            self.log("launch: %s (%s)" % (e.id, self.src))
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
        self.dirty = True

    def open_pillar(self, i):
        key, _name, cls, _col = SC.PILLARS[i]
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
        cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "deckhand")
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
        """After an update: check that the Deckhand installed now starts, then start it and quit this one (the new
        one waits for this one's lock). This one keeps running if the new one does not answer."""
        launcher = os.path.join(AD.BINDIR, "deckhand")
        if os.access(launcher, os.X_OK):
            argv = [launcher]
        else:
            argv = [sys.executable, os.path.join(AD.BY_ID["deckhand"].prefix, "app", "deckhand.py")]

        def check():
            r = subprocess.run(argv + ["--version"], capture_output=True, text=True, timeout=30, env=ORIG_ENV,
                               stdin=subprocess.DEVNULL)
            words = r.stdout.split()
            return words[1] if r.returncode == 0 and len(words) == 2 and words[0] == "Deckhand" else None

        def done(ver):
            if not ver or isinstance(ver, Exception):
                self.log("restart: the installed Deckhand did not answer; this one keeps running")
                self.say("THE NEW DECKHAND DID NOT START: THIS ONE KEEPS RUNNING", 4)
                return
            extra = [f for f, on in (("--windowed", self.args.windowed), ("--demo", self.args.demo)) if on]
            try:
                subprocess.Popen(argv + extra + ["--wait-lock", "20"], cwd=os.path.expanduser("~"), env=ORIG_ENV,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
            except OSError:
                self.say("COULD NOT START THE NEW DECKHAND", 3)
                return
            self.log("restart: into Deckhand %s" % ver)
            self.say("RESTARTING INTO DECKHAND %s..." % ver, 5)
            self.running = False
        self.say("CHECKING THE NEW DECKHAND...", 4)
        self.bg(check, done)

    def rundir(self):
        d = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or self.paths.state, "deckhand")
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
        return rows + [
                ("addons", "ADD-ONS", ""),
                ("screen", "SCREEN OFF", ""),
                ("reboot", "RESTART", ""),
                ("poweroff", "POWER OFF", ""),
                ("quit", "QUIT DECKHAND", "")]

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
            self.menu, self.msel = "menu", 0
        elif act == "b":
            self.hide()
        elif act == "quit":
            self.running = False
        elif act in ("up", "down"):
            self.row = 0 if act == "up" else 1
        elif act in ("left", "right"):
            n = len(SC.PILLARS) if self.row == 0 else len(self.apps)
            if n:
                self.col[self.row] = max(0, min(n - 1, self.col[self.row] + (1 if act == "right" else -1)))
        elif act == "a":
            if self.row == 0:
                self.open_pillar(self.col[0])
            elif self.apps:
                self.open_entry(self.apps[self.col[1]])
        elif act.startswith("num:"):
            i = int(act[4:]) - 1
            if 0 <= i < len(self.apps):
                self.row, self.col[1] = 1, i
                self.open_entry(self.apps[i])

    def click(self, pos):
        if self.overlays or self.stack:
            return
        hits = self.hits_menu if self.menu else self.hits_ribbon + self.hits_cards
        for rect, kind, i in reversed(hits):
            if not rect.collidepoint(pos):
                continue
            if kind == "pillar":
                self.row, self.col[0] = 0, i
                self.action("a")
            elif kind == "app":
                self.row, self.col[1] = 1, i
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
            surf, lit = L.seg_number(s, 62, 104, 14, C["vfd"], C["ghost"], thick=11, slant=7, glow=True)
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
            L.grid_floor(b, (0, 470, W, 250), 2.0)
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
        wm = self.txt("DECKHAND", 19, C["amber"], spacing=4)
        s.blit(wm, (52, cy - wm.get_height() // 2))
        hn = self.txt(self.host, 13, C["muted"], spacing=2)
        hx = 52 + wm.get_width() + 18
        s.blit(hn, (hx, cy - hn.get_height() // 2 + 1))
        left_end = hx + hn.get_width() + 24
        if self.stack:
            now = time.localtime()
            clock = time.strftime("%H:%M" if self.clock24 else "%I:%M %p", now).lstrip("0")
            t = self.txt(clock, 15, C["vfd"], spacing=1)
            s.blit(t, (left_end, cy - t.get_height() // 2))
            left_end += t.get_width() + 24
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
        playing = self.now_playing()
        if playing and x - left_end > 160:
            t = self.fit(playing, 13, C["magenta"], x - left_end - 40, spacing=1)
            s.blit(t, (left_end + (x - left_end - t.get_width()) // 2, cy - t.get_height() // 2))

    def now_playing(self):
        o, mp = self.feeds.orbiter, self.feeds.mpris
        if o and o.get("num") and o.get("state") == "playing":
            return "PLAYING  CH %s  %s  -  %s" % (o.get("num"), str(o.get("artist") or "").upper(), str(o.get("title") or "").upper())
        if mp and mp.get("state") == "playing":
            return "PLAYING  %s  -  %s" % (str(mp.get("artist") or "").upper(), str(mp.get("title") or "").upper())
        return ""

    def hero_static(self, now):
        """The clock's parts that change at most once a minute (digits, date, time zone, uptime) drawn over the
        background, cached. Returns the picture and where the colon and the seconds go."""
        if self.clock24:
            hh = time.strftime("%H", now)
        else:
            hh = time.strftime("%I", now)
            hh = (" " + hh[1]) if hh[0] == "0" else hh
        mm = time.strftime("%M", now)
        ampm = "" if self.clock24 else time.strftime("%p", now).upper()
        dayname = time.strftime("%A", now).upper()
        day = time.strftime("%d", now).lstrip("0") + " " + time.strftime("%b", now).upper()
        year = time.strftime("%Y", now)
        up = self.sys.get().get("uptime")
        tz = time.strftime("%Z", now)
        foot = "  ".join(x for x in (tz[:6], ("UP " + fmt_dur(up)) if up else "") if x)
        key = (hh, mm, ampm, dayname, day, year, foot)
        if key != self.hero_key:
            R = SECTIONS["hero"]
            b = pygame.Surface(R.size, 0, 32)
            b.blit(self.background(), (0, 0), R)
            x0, y0 = HERO.left + 28 - R.x, HERO.top + 30 - R.y
            g, pad, w = self.digits(hh)
            b.blit(g, (x0 - pad, y0 - pad), special_flags=pygame.BLEND_RGB_ADD)
            cx = x0 + w + 6
            mx = cx + 26
            g, pad, w = self.digits(mm)
            b.blit(g, (mx - pad, y0 - pad), special_flags=pygame.BLEND_RGB_ADD)
            right = mx + w
            if ampm:
                b.blit(self.txt(ampm, 15, C["vfd2"], spacing=1), (right + 4, y0 + 2))
            rx = HERO.left + 414 - R.x
            b.blit(self.txt(dayname, 15, C["amber"], spacing=3), (rx, y0 + 2))
            b.blit(self.txt(day, 32, C["text"]), (rx, y0 + 26))
            b.blit(self.txt(year, 22, C["vfd2"], spacing=2), (rx, y0 + 68))
            if foot:
                b.blit(self.fit(foot, 12, C["muted"], HERO.right - R.x - rx - 16, spacing=1), (rx, y0 + 124))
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
        pygame.draw.rect(s, col, (cx + 4, y0 + 26, 10, 10))
        pygame.draw.rect(s, col, (cx - 1, y0 + 66, 10, 10))
        step = (right - x0) / 60.0            # the seconds: sixty ticks under the digits
        for i in range(60):
            h = 10 if i % 15 == 0 else 7 if i % 5 == 0 else 4
            c = C["vfd"] if i <= now.tm_sec else C["ghost"]
            pygame.draw.rect(s, c, (int(x0 + i * step), y0 + 136 - h, max(2, int(step) - 2), h))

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
        d = self.sys.get()
        cw = (SYS.width - 72) // 2
        cells = [pygame.Rect(SYS.left + 24 + i * (cw + 24), SYS.top + 16 + j * 92, cw, 86) for j in range(2) for i in range(2)]
        bat = d.get("bat")
        if bat is not None:
            st = d.get("bat_state") or ""
            sub = ("CHARGING" if st == "charging" else "FULL" if st == "full" else
                   ("ABOUT %s LEFT" % fmt_dur(d["bat_hours"] * 3600)) if d.get("bat_hours") else st.upper())
            col = C["red"] if bat < 15 else C["amber"] if bat < 30 else C["vfd"]
            self.gauge_block(cells[0], "BATTERY", "%d%%" % bat, sub, bat / 100.0, col)
        else:
            self.gauge_block(cells[0], "POWER", "AC" if d.get("ac") else "--", "NO BATTERY FOUND", None, C["muted"])
        t, cpu = d.get("temp"), d.get("cpu")
        tcol = C["red"] if t and t >= 75 else C["amber"] if t and t >= 65 else C["vfd"]
        load = ("LOAD %d%%" % round(cpu)) if cpu is not None else ""
        self.gauge_block(cells[1], "CPU", ("%d°C" % round(t)) if t is not None else "--", load, (cpu or 0) / 100.0, tcol)
        mem = d.get("mem")
        self.gauge_block(cells[2], "MEMORY", ("%d%% USED" % round(mem)) if mem is not None else "--",
                         ("OF %.1f GB" % d["mem_total_gb"]) if d.get("mem_total_gb") else "", (mem or 0) / 100.0,
                         C["amber"] if mem and mem > 85 else C["vfd"])
        free = d.get("disk_free_gb")
        big = "--" if free is None else ("%.1f TB FREE" % (free / 1000)) if free >= 1000 else ("%d GB FREE" % round(free))
        used = d.get("disk_used")
        self.gauge_block(cells[3], "STORAGE", big, ("%d%% USED" % round(used)) if used is not None else "",
                         (used or 0) / 100.0, C["amber"] if used and used > 90 else C["vfd"])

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
        bat = d.get("bat")
        power = (("%d%%  %s" % (bat, fmt_dur(d["bat_hours"] * 3600))) if d.get("bat_hours") else ("%d%%" % bat)) \
            if bat is not None else ("AC" if d.get("ac") else "--")
        return {"navigate": nav, "talk": talk, "listen": listen, "sense": self.sense_line or "RADAR",
                "secure": secure, "know": self.know_line or "LIBRARY", "power": power,
                "apps": "%d FAVORITES" % len(self.apps)}

    def draw_ribbon(self):
        """Row one: the pillars, each with its live line."""
        s = self.screen
        self.hits_ribbon = []
        s.blit(self.txt("DECK", 14, C["amber"], spacing=4), (MARGIN, RIBBON_Y - 28))
        lines = self.pillar_lines()
        for k, (key, name, _cls, col) in enumerate(SC.PILLARS):
            x = MARGIN + k * (TILE_W + GAP)
            focus = self.row == 0 and k == self.col[0] and not self.menu
            r = pygame.Rect(x, RIBBON_Y - (8 if focus else 0), TILE_W, TILE_H)
            if focus:
                glow, p = self.focus_glow(TILE_W, TILE_H, col)
                s.blit(glow, (r.left - 14 - p, r.top - 14 - p), special_flags=pygame.BLEND_RGB_ADD)
            pygame.draw.rect(s, C["glass2"] if focus else C["glass"], r, border_radius=8)
            pygame.draw.rect(s, col if focus else C["edge"], r, 2 if focus else 1, border_radius=8)
            if focus:
                pygame.draw.rect(s, C["amber"], (r.left + 12, r.bottom - 6, r.width - 24, 3))
            ic = self.graphic(("pillar", key), lambda key=key, col=col: SC.pillar_icon(key, ICON, col))
            s.blit(ic, (r.centerx - ICON // 2, r.top + 16))
            t = self.txt(name, 14, C["text"] if focus else (200, 220, 224), spacing=2)
            s.blit(t, (r.centerx - t.get_width() // 2, r.top + 92))
            ln = self.fit(lines.get(key) or "", 11, col if focus else C["muted"], TILE_W - 12, spacing=1)
            s.blit(ln, (r.centerx - ln.get_width() // 2, r.top + 116))
            self.hits_ribbon.append((r, "pillar", k))

    def draw_cards(self):
        """Row two: your Favorites, from the menu."""
        s = self.screen
        self.hits_cards = []
        s.blit(self.txt("FAVORITES", 13, C["amber"], spacing=4), (MARGIN, FAV_Y - 26))
        n = len(self.apps)
        if not n:
            s.blit(self.txt("NO FAVORITES: ADD SOME IN THE MENU, OR LIST THEM IN SETTINGS", 13, C["muted"]), (MARGIN, FAV_Y + 50))
            return
        per = (W - 2 * MARGIN + GAP) // (FAV_W + GAP)
        sel = self.col[1]
        if sel < self.first:
            self.first = sel
        elif sel >= self.first + per:
            self.first = sel - per + 1
        self.first = max(0, min(self.first, max(0, n - per)))
        t = self.txt("%d / %d" % (sel + 1, n), 12, C["muted"], spacing=2)
        s.blit(t, (W - MARGIN - t.get_width(), FAV_Y - 24))
        cy = FAV_Y + FAV_H // 2
        if self.first > 0:
            pygame.draw.polygon(s, C["amber"], [(6, cy), (16, cy - 10), (16, cy + 10)])
        if self.first + per < n:
            pygame.draw.polygon(s, C["amber"], [(W - 6, cy), (W - 16, cy - 10), (W - 16, cy + 10)])
        for k in range(self.first, min(n, self.first + per)):
            e = self.apps[k]
            x = MARGIN + (k - self.first) * (FAV_W + GAP)
            focus = self.row == 1 and k == sel and not self.menu
            r = pygame.Rect(x, FAV_Y - (6 if focus else 0), FAV_W, FAV_H)
            if focus:
                glow, p = self.focus_glow(FAV_W, FAV_H, C["vfd"])
                s.blit(glow, (r.left - 14 - p, r.top - 14 - p), special_flags=pygame.BLEND_RGB_ADD)
            pygame.draw.rect(s, C["glass2"] if focus else C["glass"], r, border_radius=8)
            pygame.draw.rect(s, C["vfd"] if focus else C["edge"], r, 2 if focus else 1, border_radius=8)
            s.blit(self.icon_for(e, FAV_ICON), (r.centerx - FAV_ICON // 2, r.top + 16))
            name = self.fit(e.name.upper(), 12, C["text"] if focus else C["muted"], FAV_W - 12, spacing=1)
            s.blit(name, (r.centerx - name.get_width() // 2, r.top + 84))
            if k < 9:
                s.blit(self.txt(str(k + 1), 11, C["vfd2"] if focus else C["ghost"]), (r.left + 8, r.top + 6))
            self.hits_cards.append((r, "app", k))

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
        items = [("d", "MOVE"), ("A", "OPEN"), ("B", "HIDE"), ("Y", "QUICK SETTINGS")]
        hx = U.hint(self, s, -1000, by + 10, items) + 1000
        U.hint(self, s, W - hx - 12, by + 10, items)
        if self.row == 1 and self.apps and not self.menu:
            e = self.apps[self.col[1]]
            about = e.comment or e.name
        elif self.row == 0 and not self.menu:
            about = SC.PILLARS[self.col[0]][2].sub
        else:
            about = "Deckhand %s" % VERSION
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
            t = self.txt(msg, 14, C["text"], bold=False)
            s.blit(t, (r.centerx - t.get_width() // 2, r.top + 78))
            for kind, letter, lab, x in (("yes", "A", "YES", r.centerx - 130), ("no", "B", "NO", r.centerx + 30)):
                L.button_glyph(s, (x, r.bottom - 42), letter, r=12)
                lt = self.txt(lab, 14, C["amber"], spacing=2)
                s.blit(lt, (x + 20, r.bottom - 42 - lt.get_height() // 2))
                self.hits_menu.append((pygame.Rect(x - 16, r.bottom - 60, 110, 36), kind, 0))
            return
        rows = self.menu_rows()
        r = pygame.Rect(W // 2 - 280, 92, 560, 112 + len(rows) * 42)
        self.hits_menu.append((r, "panel", 0))
        L.panel(s, r)
        s.blit(self.txt("QUICK SETTINGS", 18, C["amber"], spacing=4), (r.left + 24, r.top + 18))
        for i, (key, label, value) in enumerate(rows):
            y = r.top + 60 + i * 42
            sel = i == self.msel
            rr = pygame.Rect(r.left + 14, y, r.width - 28, 36)
            if sel:
                pygame.draw.rect(s, C["glass2"], rr, border_radius=4)
                pygame.draw.rect(s, C["vfd2"], rr, 1, border_radius=4)
                pygame.draw.rect(s, C["amber"], (rr.left, rr.top + 6, 4, rr.height - 12))
            col = C["red"] if key in ("reboot", "poweroff") else (C["text"] if sel else (190, 210, 214))
            s.blit(self.txt(label, 15, col, spacing=1), (r.left + 30, y + 9))
            self.hits_menu.append((rr, "row", i))
            if value:
                vcol = C["vfd"] if value == "ON" else C["muted"] if value in ("OFF", "--") else C["text"]
                vt = self.txt(value, 15, vcol)
                vx = rr.right - 16 - vt.get_width()
                if key in ("vol", "bright"):
                    vx -= 30
                    for kind, x0, sgn in (("vol-", vx - 26, -1), ("vol+", rr.right - 34, 1)):
                        cy = y + 18
                        pts = [(x0 + 9 + 5 * sgn, cy), (x0 + 9 - 5 * sgn, cy - 7), (x0 + 9 - 5 * sgn, cy + 7)]
                        pygame.draw.polygon(s, C["amber"] if sel else C["muted"], pts)
                        self.hits_menu.append((pygame.Rect(x0, y, 18, 36), kind, i))
                s.blit(vt, (vx, y + 9))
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
        """Home: between the pillars and the favorites; a pillar screen: low, above its button hints."""
        t = self.txt(self.toast[0], 15, C["text"], spacing=2)
        return t, t.get_rect(center=(W // 2, CARDS_Y - 21 if not self.stack else H - 70)).inflate(32, 12)

    def draw_toast(self):
        if not self.toast:
            return
        t, rr = self.toast_rect()
        pygame.draw.rect(self.screen, (8, 16, 26), rr, border_radius=8)
        pygame.draw.rect(self.screen, C["vfd2"], rr, 1, border_radius=8)
        self.screen.blit(t, t.get_rect(center=rr.center))

    def got_hub(self, r):
        self.hub_due = time.time() + 4
        self.hubst = None if isinstance(r, Exception) else r
        self.pokes.add("hub")

    def sig(self, name, d):
        """What a section shows, as a value to compare: it is redrawn only when this changes."""
        def rnd(v):
            return None if v is None else int(round(v))
        if name == "top":
            return (self.now_playing(), d.get("wifi_on"), d.get("wifi_ssid"), bars(d.get("wifi_signal")), d.get("bt"), d.get("volume"),
                    d.get("muted"), d.get("bat"), d.get("bat_state"), d.get("ac"))
        if name == "hero":
            return (int(time.time()), self.clock24)
        if name == "sys":
            hrs = fmt_dur(d["bat_hours"] * 3600) if d.get("bat_hours") else None
            return (d.get("bat"), d.get("bat_state"), hrs, d.get("ac"), rnd(d.get("temp")), rnd(d.get("cpu")),
                    rnd(d.get("mem")), d.get("mem_total_gb"), rnd(d.get("disk_free_gb")), rnd(d.get("disk_used")))
        if name == "ribbon":
            return (self.row, self.col[0], bool(self.menu), tuple(sorted(self.pillar_lines().items())))
        if name == "cards":
            return (self.row, self.col[1], self.first, tuple(e.id for e in self.apps), bool(self.menu))
        return (self.row, self.col[0], self.col[1], bool(self.menu), tuple(e.id for e in self.apps))   # bottom

    def render(self):
        """Draw what changed. Home: a full frame after any input, with the menu or a toast up, for a screenshot and
        once a minute; otherwise only the sections whose content changed, copied to the screen alone. A pillar
        screen or a pop-up: whole, but only after input, an answer it asked for, news it shows (its wants) or a new
        minute; otherwise the status bar alone, when what it shows changed."""
        now = time.time()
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
            names = tuple(n for n, r in SECTIONS.items() if not (tr and r.colliderect(tr))) if pokes else ()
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
                "cards": self.draw_cards, "bottom": self.draw_bottom}
        disp = pygame.display.get_surface()
        if full:
            self.dirty = False
            self.full_t = now
            self.screen.blit(bg, (0, 0))
            for name, rect in (SECTIONS.items() if not self.stack else ()):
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
                rect = SECTIONS[name]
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
            pygame.image.save(disp, os.path.join(os.environ["DECKHAND_SHOT_DIR"], "shot-%02d.png" % self.shot_n))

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
                    if os.path.exists(home):
                        try:
                            os.remove(home)
                        except OSError:
                            pass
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
                if self.visible and not self.stack and now >= self.hub_due:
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
            self.sys.stop = self.feeds.stop = self.gps.stop = True
            pygame.quit()


def main():
    ap = argparse.ArgumentParser(description="Deckhand - a console-style home screen for the uConsole and other decks")
    ap.add_argument("--windowed", action="store_true", help="run in a window instead of full screen")
    ap.add_argument("--demo", action="store_true", help="show made-up system values (for screenshots); no switch does anything")
    ap.add_argument("--home", action="store_true", help="the Home button: bring Deckhand to the front at its Home screen "
                    "(starts it when it is not running)")
    ap.add_argument("--write-icon", metavar="PNG", help="write the app icon and exit")
    ap.add_argument("--wait-lock", type=float, default=0, metavar="SECS", help=argparse.SUPPRESS)  # a restart
    ap.add_argument("--version", action="version", version="Deckhand " + VERSION)
    args = ap.parse_args()
    try:
        os.chdir(os.path.expanduser("~"))
    except OSError:
        os.chdir("/")
    if args.write_icon:
        pygame.image.save(make_icon(128), args.write_icon)
        return 0
    if args.demo:
        os.environ["DECKHAND_DEMO"] = "1"
    paths = S.Paths()
    signal.signal(signal.SIGUSR2, lambda *a: RAISE.set())    # before the lock: a second start may ask at once
    lock = S.single_instance(paths)
    end = time.time() + max(0.0, min(args.wait_lock, 60.0))
    while lock is None and time.time() < end:       # a restart after an update: the one before is quitting
        time.sleep(0.2)
        lock = S.single_instance(paths)
    if lock is None:
        if args.home:                      # the running one sees this file when the signal wakes it
            run = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or paths.state, "deckhand")
            try:
                os.makedirs(run, mode=0o700, exist_ok=True)
                open(os.path.join(run, "home"), "w").close()
            except OSError:
                pass
        asked = S.wake_running(paths, signal.SIGUSR2)
        print("Deckhand is already running%s." % ("; bringing it to the front" if asked else ""), file=sys.stderr)
        return 0
    App(args).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
