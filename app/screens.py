# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Deckhand's pillars: one screen each, driven by the same few keys.

D-pad moves (Left/Right between panes), A acts, B goes back, Y lists what can be done here. Slow work (asking
Spectral, the mesh engines, reading files) runs on the app's background worker, never in the drawing loop.
"""

import datetime
import glob
import json
import math
import os
import shutil
import time

import pygame

import addons as AD
import apps as A
import engine as E
import kalicat as K
import library as LB
import look as L
import presets as P
import sysinfo as SI
import ui as U

C = L.C
W, H = L.W, L.H
TOP_H, BOT_H = 46, 40
AREA = pygame.Rect(24, TOP_H + 12, W - 48, H - TOP_H - BOT_H - 22)     # the content under the status bar
BODY_Y = AREA.top + 50
VIOLET, GREEN, BLUE = (186, 120, 255), (110, 230, 140), (120, 170, 255)


class Screen:
    name, sub, accent = "", "", C["vfd"]
    wants = frozenset()                    # the app's own news this screen shows ("sys", "gps", "feeds"): redraw on it

    def __init__(self, app):
        self.app = app
        self.focus = 0
        self.due = {}                      # background refreshes: name -> next time
        self.seen = {}                     # background refreshes: name -> the last answer, to skip a repeat

    def enter(self):
        pass

    def leave(self):
        pass

    def every(self, key, secs, fn, done):
        """Run fn in the background every secs seconds while this screen is shown (one at a time)."""
        now = time.time()
        if self.due.get(key, 0) <= now:
            self.due[key] = now + 3600              # not again until this one has answered
            def finish(r, key=key):
                self.due[key] = time.time() + secs
                sg = repr(r)
                if self.seen.get(key) == sg:
                    return False                    # the same answer as last time: nothing to redraw
                self.seen[key] = sg
                return done(r)
            self.app.bg(fn, finish)

    def tick(self, now):
        pass

    def key(self, act):
        return False

    def actions(self):
        return []

    def hints(self):
        return [("d", "MOVE"), ("A", "OPEN"), ("B", "BACK"), ("Y", "MORE")]

    def draw(self, s):
        U.header(self.app, s, AREA, self.name, self.sub, self.accent)

    def about(self):
        """The bottom bar's line for what has focus."""
        return self.sub


# --------------------------------------------------------------------------- Talk
QUICK = ("OK", "Yes", "No", "Copy that", "On my way", "All good here", "Need help", "Call me when you can")


class Talk(Screen):
    name, sub, accent = "Talk", "Mesh messages, MeshCore and Meshtastic, through Spectral's engines", VIOLET

    def __init__(self, app):
        super().__init__(app)
        self.mesh = E.Mesh()
        self.lv = U.ListView()
        self.states = {}
        self.msgs, self.msgs_for = [], None
        self.scroll = 0
        self.loaded = False

    def enter(self):
        self.due.clear()

    def tick(self, now):
        self.every("threads", 5, self.mesh.threads, self.got_threads)
        cur = self.lv.cur()
        if cur:
            tid = cur["key"]
            if tid != self.msgs_for:
                self.msgs_for, self.msgs, self.scroll = tid, [], 0
                self.due.pop("msgs", None)
            self.every("msgs", 3, lambda: (tid, self.mesh.messages(tid)), self.got_msgs)

    def got_threads(self, r):
        if isinstance(r, Exception):
            return
        threads, self.states = r
        self.loaded = True
        items = []
        for t in threads:
            badge = ("%d NEW" % t["unread"]) if t.get("unread") else E.since(t.get("last"))
            items.append({"key": t["id"], "title": ("%s  %s" % ("MC" if t["mesh"] == "mc" else "MT", t.get("name") or t["id"])),
                          "sub": t.get("prev") or ("direct messages" if t.get("kind") == "dm" else "channel"),
                          "right": badge, "rcolor": C["amber"] if t.get("unread") else None, "thread": t})
        self.lv.set(items)

    def got_msgs(self, r):
        if isinstance(r, Exception) or r[0] != self.msgs_for:
            return
        self.msgs = r[1]

    def send(self, text):
        cur = self.lv.cur()
        text = (text or "").strip()
        if not cur or not text:
            return
        tid = cur["key"]
        self.app.say("SENDING...", 3)

        def done(r):
            if isinstance(r, Exception):
                r = (False, str(r))
            self.app.say("SENT" if r[0] else ("NOT SENT: %s" % r[1]).upper()[:60], 3)
            self.due.pop("msgs", None)
            self.due.pop("threads", None)
        self.app.bg(lambda: self.mesh.send(tid, text), done)

    def reply(self):
        cur = self.lv.cur()
        if not cur:
            return
        self.app.bg(lambda: self.mesh.mark_read(cur["key"]))
        opts = [(q, (lambda q=q: self.send(q))) for q in QUICK]
        opts.append(("Type a message...", lambda: self.app.keyboard(
            "Message to " + cur["thread"].get("name", ""), "", self.send, note="Text only: Deckhand never sends a position.")))
        self.app.choose("Reply to " + (cur["thread"].get("name") or ""), opts)

    def key(self, act):
        if act in ("left", "right"):
            self.focus = 1 if act == "right" else 0
            return True
        if self.focus == 0 and act in ("up", "down"):
            self.lv.move(-1 if act == "up" else 1)
            return True
        if self.focus == 1 and act in ("up", "down"):
            self.scroll = max(0, self.scroll + (1 if act == "up" else -1))
            return True
        if act == "a":
            self.reply()
            return True
        return False

    def actions(self):
        cur = self.lv.cur()
        out = []
        if cur:
            out += [("Reply", self.reply),
                    ("Mark as read", lambda: self.app.bg(lambda: self.mesh.mark_read(cur["key"]),
                                                         lambda r: self.due.pop("threads", None)))]
        out += [("Refresh", self.due.clear), ("Open Spectral's Mesh screen", self.app.open_spectral)]
        return out

    def draw(self, s):
        super().draw(s)
        left = pygame.Rect(AREA.left, BODY_Y, 460, AREA.bottom - BODY_Y)
        right = pygame.Rect(left.right + 16, BODY_Y, AREA.right - left.right - 16, left.height)
        U.pane(s, left, self.focus == 0, self.accent)
        U.pane(s, right, self.focus == 1, self.accent)
        if self.loaded and not self.lv.items:
            on = [m for m, st in self.states.items() if st.get("ok")]
            msg = ("NO CONVERSATIONS YET" if on else "NO MESH ENGINE RUNNING")
            s.blit(self.app.txt(msg, 15, C["muted"]), (left.left + 16, left.top + 18))
            if not on:
                for i, ln in enumerate(U.wrap_lines(self.app, "Spectral runs the MeshCore and Meshtastic engines. "
                                                    "Open its Mesh screen (Y) to switch one on.", 13, C["muted"], left.width - 32)):
                    s.blit(ln, (left.left + 16, left.top + 50 + i * 20))
        else:
            self.lv.draw(self.app, s, left.inflate(-12, -12), self.focus == 0, row_h=52,
                         empty="ASKING THE MESH ENGINES..." if not self.loaded else "NOTHING HERE")
        cur = self.lv.cur()
        if not cur:
            return
        t = cur["thread"]
        s.blit(self.app.fit((t.get("name") or t["id"]).upper(), 16, self.accent, right.width - 40, spacing=2),
               (right.left + 18, right.top + 14))
        # the messages, newest at the bottom; Up scrolls back
        y = right.bottom - 16
        shown = 0
        for m in reversed(self.msgs[:len(self.msgs) - self.scroll] if self.scroll else self.msgs):
            who = "ME" if m.get("out") else str(m.get("name") or m.get("from") or "?")
            st = m.get("status") if m.get("out") else None
            meta = "%s  %s%s" % (who.upper()[:24], E.since(m.get("t")), ("  " + st.upper()) if st else "")
            lines = U.wrap_lines(self.app, m.get("text") or "", 14, C["text"] if not m.get("out") else C["vfd"],
                                 right.width - 60, maxlines=6)
            h = 20 + len(lines) * 19 + 10
            if y - h < right.top + 46:
                break
            y -= h
            x = right.left + (40 if m.get("out") else 18)
            s.blit(self.app.txt(meta, 11, C["muted"] if not m.get("out") else C["vfd2"], spacing=1), (x, y))
            for i, ln in enumerate(lines):
                s.blit(ln, (x, y + 18 + i * 19))
            shown += 1
        if not self.msgs:
            s.blit(self.app.txt("NO MESSAGES IN THIS CONVERSATION YET", 13, C["muted"], spacing=1),
                   (right.left + 18, right.top + 60))

    def hints(self):
        return [("d", "MOVE"), ("A", "REPLY"), ("B", "BACK"), ("Y", "MORE")]


# --------------------------------------------------------------------------- Listen
class Listen(Screen):
    name, sub, accent = "Listen", "The receiver on Spectral's radio: weather, aviation, marine, CB, FRS and more", C["vfd"]

    def __init__(self, app):
        super().__init__(app)
        self.lv = U.ListView()
        self.state = None
        self.bands_loaded = False

    def enter(self):
        self.due.clear()

    def tick(self, now):
        if not self.bands_loaded:
            self.every("bands", 10, self.app.hub.bands, self.got_bands)
        self.every("state", 1, lambda: self.app.hub.get("/api/state"), self.got_state)

    def got_bands(self, r):
        if isinstance(r, Exception) or not r:
            return
        self.bands_loaded = True
        items = [{"head": True, "title": "Bands"}]
        for key, label, mode, n, _d in r:
            items.append({"key": "band:" + key, "title": label, "sub": "%d channels  %s" % (n, str(mode).upper())})
        items += [{"head": True, "title": "More"}, {"key": "tune", "title": "Tune a frequency..."},
                  {"key": "stop", "title": "Stop the radio", "color": C["red"]}]
        self.lv.set(items)

    @staticmethod
    def shown(st):
        st = st or {}
        mode = (st.get("mode") or {}).get("mode")
        return mode, (st.get("data") if mode == "listen" else None), st.get("running")

    def got_state(self, r):
        if isinstance(r, Exception):
            return False                            # keep what is shown; the next answer may come
        same = self.state is not None and self.shown(r) == self.shown(self.state)
        self.state = r
        return False if same else None

    def do(self, action, ok_msg=None):
        def done(r):
            if isinstance(r, Exception):
                r = (False, str(r), None)
            msg = r[1] or (ok_msg if r[0] else "")
            if msg:
                self.app.say(msg.upper()[:60], 2.5)
            self.due.pop("state", None)
        self.app.bg(lambda: self.app.hub.do(action), done)

    def lcmd(self, c):
        self.do({"a": "lcmd", "c": c})

    def listening(self):
        st = self.state or {}
        return (st.get("mode") or {}).get("mode") == "listen" and st.get("data")

    def tune_typed(self, text):
        try:
            mhz = float(text.replace(",", "."))
        except ValueError:
            self.app.say("NOT A FREQUENCY")
            return
        self.do({"a": "tune", "mhz": mhz}, "TUNING %.4f MHZ" % mhz)

    def key(self, act):
        if act in ("left", "right") and self.focus == 0:
            if act == "right" and self.listening():
                self.focus = 1
            return True
        if self.focus == 1:
            if act in ("left", "right"):
                self.lcmd({"cmd": "next", "d": 1 if act == "right" else -1})
            elif act in ("up", "down"):
                self.lcmd({"cmd": "adj", "k": "vol", "d": 1 if act == "up" else -1})
            elif act == "a":
                self.lcmd({"cmd": "scan"})
            elif act == "b":
                self.focus = 0
            else:
                return False
            return True
        if act in ("up", "down"):
            self.lv.move(-1 if act == "up" else 1)
            return True
        if act == "a":
            cur = self.lv.cur()
            if not cur:
                return True
            k = cur["key"]
            if k.startswith("band:"):
                self.do({"a": "listen", "g": k[5:]}, "STARTING THE RECEIVER")
                self.focus = 1
            elif k == "tune":
                self.app.keyboard("Frequency in MHz", "", self.tune_typed, maxlen=12, note="0.5 to 1766 MHz, for example 162.55")
            elif k == "stop":
                self.do({"a": "quiet"}, "RADIO STOPPED")
                self.focus = 0
            return True
        return False

    def actions(self):
        out = []
        if self.listening():
            out += [("Scan on or off", lambda: self.lcmd({"cmd": "scan"})),
                    ("Squelch up", lambda: self.lcmd({"cmd": "adj", "k": "sql", "d": 1})),
                    ("Squelch down", lambda: self.lcmd({"cmd": "adj", "k": "sql", "d": -1})),
                    ("Stop the radio", lambda: self.do({"a": "quiet"}, "RADIO STOPPED"), C["red"])]
        out += [("Tune a frequency...", lambda: self.app.keyboard("Frequency in MHz", "", self.tune_typed, maxlen=12)),
                ("Open Spectral's Listen screen", self.app.open_spectral)]
        return out

    def hints(self):
        if self.focus == 1:
            return [("d", "CHANNEL / VOLUME"), ("A", "SCAN"), ("B", "BANDS"), ("Y", "MORE")]
        return [("d", "MOVE"), ("A", "LISTEN"), ("B", "BACK"), ("Y", "MORE")]

    def draw(self, s):
        super().draw(s)
        left = pygame.Rect(AREA.left, BODY_Y, 400, AREA.bottom - BODY_Y)
        right = pygame.Rect(left.right + 16, BODY_Y, AREA.right - left.right - 16, left.height)
        U.pane(s, left, self.focus == 0, self.accent)
        U.pane(s, right, self.focus == 1, self.accent)
        if not self.bands_loaded:
            for i, ln in enumerate(U.wrap_lines(self.app, "ASKING SPECTRAL... The receiver runs in Spectral's radio "
                                                "server; start Spectral if this stays empty.", 13, C["muted"], left.width - 32)):
                s.blit(ln, (left.left + 16, left.top + 18 + i * 20))
        else:
            self.lv.draw(self.app, s, left.inflate(-12, -12), self.focus == 0, row_h=48)
        st = self.state or {}
        mode = (st.get("mode") or {}).get("mode") or ("NO SPECTRAL" if self.state is None else "idle")
        d = st.get("data") if mode == "listen" else None
        x, y = right.left + 24, right.top + 20
        if d:
            f = d.get("freq")
            big = self.app.txt(("%.4f" % f) if isinstance(f, (int, float)) else "--", 44, C["vfd"])
            s.blit(big, (x, y + 10))
            s.blit(self.app.txt("MHZ  %s" % str(d.get("mode") or "").upper(), 16, C["vfd2"], spacing=2),
                   (x + big.get_width() + 14, y + 34))
            name = d.get("chl") or d.get("name") or ""
            grp = (d.get("g") or {}).get("name") or d.get("blabel") or ""
            s.blit(self.app.fit(name or "-", 20, C["text"], right.width - 48), (x, y + 76))
            s.blit(self.app.fit(grp.upper(), 13, C["amber"], right.width - 48, spacing=2), (x, y + 106))
            lvl, flo = d.get("level"), d.get("floor")
            frac = 0.0 if lvl is None or flo is None else max(0.0, min(1.0, (lvl - flo) / 40.0))
            s.blit(self.app.txt("SIGNAL", 12, C["amber"], spacing=3), (x, y + 150))
            segs = 24
            for i in range(segs):
                c = (C["vfd"] if i < int(frac * segs) else C["ghost"]) if d.get("open") else (C["vfd2"] if i < int(frac * segs) else C["ghost"])
                pygame.draw.rect(s, c, (x + i * 22, y + 172, 16, 18))
            info = "VOL %d%%   SQUELCH %s   %s" % (round(100 * (d.get("vol") or 0)), d.get("sql"),
                                                    "SCANNING" if d.get("scan") else ("OPEN" if d.get("open") else "QUIET"))
            s.blit(self.app.txt(info, 13, C["muted"], spacing=1), (x, y + 206))
            rds = d.get("rds") or {}
            if isinstance(rds, dict) and rds.get("ps"):
                s.blit(self.app.fit("RDS  %s  %s" % (rds.get("ps"), rds.get("rt") or ""), 13, C["vfd2"], right.width - 48),
                       (x, y + 232))
        else:
            s.blit(self.app.txt("THE RADIO IS " + str(mode).upper(), 22, C["muted"]), (x, y + 10))
            running = st.get("running") or []
            if running:
                s.blit(self.app.fit("IN USE BY: " + ", ".join(str(r) for r in running)[:80], 13, C["amber"], right.width - 48),
                       (x, y + 50))
            for i, ln in enumerate(U.wrap_lines(self.app, "Choose a band on the left and press A. Then Left and Right step "
                                                "through its channels, Up and Down change the volume, and A starts or stops the scan.",
                                                14, C["muted"], right.width - 48)):
                s.blit(ln, (x, y + 90 + i * 22))


# --------------------------------------------------------------------------- Navigate
def sun_times(lat, lon, day):
    """Sunrise and sunset (UTC datetimes) by the NOAA approximation; None in polar day or night."""
    n = day.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g)
                    - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(lat)
    c = (math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(decl))) - math.tan(la) * math.tan(decl)
    if not -1 <= c <= 1:
        return None
    ha = math.degrees(math.acos(c))
    base = datetime.datetime(day.year, day.month, day.day, tzinfo=datetime.timezone.utc)
    rise = base + datetime.timedelta(minutes=720 - 4 * (lon + ha) - eqt)
    sset = base + datetime.timedelta(minutes=720 - 4 * (lon - ha) - eqt)
    return rise, sset


def moon_phase(t):
    """(age in days, fraction lit, name) from the mean synodic month."""
    days = (t - 947182440.0) / 86400.0                   # new moon 2000-01-06 18:14 UTC
    age = days % 29.530588853
    lit = (1 - math.cos(2 * math.pi * age / 29.530588853)) / 2
    names = ("NEW MOON", "WAXING CRESCENT", "FIRST QUARTER", "WAXING GIBBOUS", "FULL MOON", "WANING GIBBOUS",
             "LAST QUARTER", "WANING CRESCENT")
    return age, lit, names[int((age / 29.530588853) * 8 + 0.5) % 8]


def dist_bearing(lat1, lon1, lat2, lon2):
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    d = 2 * 6371008.8 * math.asin(math.sqrt(a))
    b = math.degrees(math.atan2(math.sin(dl) * math.cos(p2), math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)))
    return d, (b + 360) % 360


def compass(b):
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[int((b + 22.5) // 45) % 8]


class Navigate(Screen):
    name, sub, accent = "Navigate", "GPS, waypoints from Starfix, the sun and the moon", C["amber"]
    wants = frozenset({"gps"})

    def __init__(self, app):
        super().__init__(app)
        self.lv = U.ListView()
        self.wps = []

    def wp_file(self):
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        return os.path.join(base, "starfix", "waypoints.json")

    def tick(self, now):
        self.every("wps", 10, self.read_wps, self.got_wps)

    def read_wps(self):
        try:
            with open(self.wp_file()) as f:
                v = json.load(f)
            return [w for w in v if isinstance(w, dict) and isinstance(w.get("lat"), (int, float))]
        except (OSError, ValueError):
            return []

    def got_wps(self, r):
        if not isinstance(r, Exception):
            self.wps = r

    def dist(self, m):
        if self.app.imperial:
            mi = m / 1609.344
            return ("%.1f MI" % mi) if mi >= 0.1 else "%d FT" % round(m * 3.28084)
        return ("%.1f KM" % (m / 1000)) if m >= 1000 else "%d M" % round(m)

    def key(self, act):
        if act in ("up", "down"):
            self.lv.move(-1 if act == "up" else 1)
            return True
        if act == "a":
            cur = self.lv.cur()
            if cur:
                self.app.open_starfix(cur["wp"])
            else:
                self.app.open_starfix(None)
            return True
        return False

    def actions(self):
        return [("Open Starfix", lambda: self.app.open_starfix(None)), ("Read the waypoints again", self.due.clear)]

    def hints(self):
        return [("d", "MOVE"), ("A", "SHOW ON THE MAP"), ("B", "BACK"), ("Y", "MORE")]

    def draw(self, s):
        super().draw(s)
        left = pygame.Rect(AREA.left, BODY_Y, 560, AREA.bottom - BODY_Y)
        right = pygame.Rect(left.right + 16, BODY_Y, AREA.right - left.right - 16, left.height)
        U.pane(s, left, False, self.accent)
        U.pane(s, right, True, self.accent)
        fx, g = self.app.gps.fix, self.app.gps
        x, y = left.left + 22, left.top + 16
        ok = fx.ok()
        if ok:
            s.blit(self.app.txt("%dD FIX" % fx.mode, 30, C["vfd"]), (x, y))
            s.blit(self.app.txt("GRID " + maidenhead6(fx.lat, fx.lon), 18, C["text"], spacing=2), (x + 190, y + 8))
            s.blit(self.app.txt("%.5f  %.5f" % (fx.lat, fx.lon), 16, C["vfd2"], bold=False), (x, y + 48))
            rows = [("SATELLITES", "%d USED OF %d" % (fx.used, fx.seen))]
            if fx.alt is not None:
                rows.append(("ALTITUDE", ("%d FT" % round(fx.alt * 3.28084)) if self.app.imperial else "%d M" % round(fx.alt)))
            if fx.speed is not None:
                rows.append(("SPEED", ("%.0f MPH" % (fx.speed * 2.23694)) if self.app.imperial else "%.0f KM/H" % (fx.speed * 3.6)))
            if fx.track is not None and (fx.speed or 0) > 0.5:
                rows.append(("HEADING", "%03d  %s" % (round(fx.track) % 360, compass(fx.track))))
        else:
            s.blit(self.app.txt("NO FIX YET" if g.state == "up" else "NO GPS", 30, C["amber"] if g.state == "up" else C["muted"]), (x, y))
            rows = [("SATELLITES", "%d USED OF %d" % (fx.used, fx.seen))] if g.state == "up" else \
                [("GPSD", "NOT ANSWERING")]
        yy = y + 86
        for k, v in rows:
            s.blit(self.app.txt(k, 12, C["amber"], spacing=3), (x, yy))
            s.blit(self.app.txt(v, 15, C["text"]), (x + 170, yy - 2))
            yy += 30
        # the sun and the moon
        yy += 10
        now = time.time()
        if ok:
            st = sun_times(fx.lat, fx.lon, datetime.datetime.now(datetime.timezone.utc).date())
            if st:
                rise, sset = (t.astimezone().strftime("%I:%M %p" if not self.app.clock24 else "%H:%M").lstrip("0") for t in st)
                s.blit(self.app.txt("SUNRISE", 12, C["amber"], spacing=3), (x, yy))
                s.blit(self.app.txt(rise, 15, C["text"]), (x + 170, yy - 2))
                s.blit(self.app.txt("SUNSET", 12, C["amber"], spacing=3), (x, yy + 30))
                s.blit(self.app.txt(sset, 15, C["text"]), (x + 170, yy + 28))
                yy += 60
        age, lit, pname = moon_phase(now)
        s.blit(self.app.txt("MOON", 12, C["amber"], spacing=3), (x, yy))
        s.blit(self.app.txt("%s  %d%% LIT" % (pname, round(lit * 100)), 15, C["text"]), (x + 170, yy - 2))
        # waypoints, nearest first
        items = []
        for w in self.wps:
            it = {"key": "%s|%s|%s" % (w.get("name"), w["lat"], w["lon"]), "title": str(w.get("name") or "WAYPOINT"), "wp": w}
            if ok:
                d, b = dist_bearing(fx.lat, fx.lon, w["lat"], w["lon"])
                it["right"] = "%s  %s" % (self.dist(d), compass(b))
                it["d"] = d
            items.append(it)
        if ok:
            items.sort(key=lambda it: it.get("d", 0))
        self.lv.set(items)
        s.blit(self.app.txt("WAYPOINTS", 13, C["amber"], spacing=3), (right.left + 18, right.top + 14))
        self.lv.draw(self.app, s, (right.left + 8, right.top + 40, right.width - 16, right.height - 50), True, row_h=44,
                     empty="NO WAYPOINTS: MARK SOME IN STARFIX")


def maidenhead6(lat, lon):
    lon, lat = max(-180.0, min(179.9999, lon)) + 180, max(-90.0, min(89.9999, lat)) + 90
    return (chr(65 + int(lon // 20)) + chr(65 + int(lat // 10)) + str(int(lon % 20 // 2)) + str(int(lat % 10)) +
            chr(97 + int(lon % 2 * 12)) + chr(97 + int(lat % 1 * 24)))


# --------------------------------------------------------------------------- Sense
class Sense(Screen):
    name, sub, accent = "Sense", "What the radios hear around you, by kind: no names, no addresses", C["magenta"]

    def __init__(self, app):
        super().__init__(app)
        self.radar = None
        self.err = None

    def enter(self):
        self.due.clear()

    def tick(self, now):
        # asking with radar=1 runs Spectral's passive listener (it stops by itself when nobody asks)
        self.every("radar", 2, lambda: self.app.hub.get("/api/state?radar=1", timeout=8), self.got)

    @staticmethod
    def view(rd):
        """What the screen shows of the radar: counts by kind, the nearest tracker (0.1 m), the kinds by its words."""
        devs = rd.get("devs") or []
        tags = [d for d in devs if d.get("tag")]
        near = min((d.get("m") for d in tags if isinstance(d.get("m"), (int, float)) and d.get("m") > 0), default=None)
        kinds = {}
        for d in devs:
            w = (d.get("h") or ("Wi-Fi network" if d.get("k") == "wifi" else "Bluetooth device")).strip() or "unknown"
            kinds[w] = kinds.get(w, 0) + 1
        return {"bt": sum(1 for d in devs if d.get("k") != "wifi"), "wifi": sum(1 for d in devs if d.get("k") == "wifi"),
                "tags": len(tags), "sep": sum(1 for d in tags if (d.get("tag") or {}).get("sep")),
                "near": None if near is None else round(near, 1),
                "kinds": tuple(sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))[:14])}

    def got(self, r):
        if isinstance(r, Exception) or r is None:
            if self.err:
                return False
            self.err = "SPECTRAL IS NOT ANSWERING"
            return None
        rd = r.get("radar")
        if not isinstance(rd, dict):
            rd = next((v for v in r.values() if isinstance(v, dict) and "devs" in v), None)
        v = self.view(rd) if rd else None
        if v == self.radar and self.err is None:
            return False
        self.err, self.radar = None, v
        if v:
            self.app.sense_line = "%d BT  %d TAGS" % (v["bt"], v["tags"])
        return None

    def key(self, act):
        if act == "a":
            self.app.open_spectral()
            return True
        return False

    def actions(self):
        return [("Open Spectral's Radar for the details", self.app.open_spectral)]

    def hints(self):
        return [("A", "OPEN THE RADAR"), ("B", "BACK"), ("Y", "MORE")]

    def draw(self, s):
        super().draw(s)
        body = pygame.Rect(AREA.left, BODY_Y, AREA.width, AREA.bottom - BODY_Y)
        U.pane(s, body, False, self.accent)
        x, y = body.left + 24, body.top + 18
        v = self.radar
        if not v or self.err:
            s.blit(self.app.txt(self.err or "STARTING THE LISTENER...", 20, C["muted"]), (x, y))
            return
        cards = (("BLUETOOTH", v["bt"], C["vfd"]), ("WI-FI", v["wifi"], BLUE), ("TRACKERS", v["tags"], C["amber"]),
                 ("AWAY FROM OWNER", v["sep"], C["red"] if v["sep"] else C["muted"]))
        cw = (body.width - 48 - 3 * 16) // 4
        for i, (lab, n, col) in enumerate(cards):
            r = pygame.Rect(x + i * (cw + 16), y, cw, 110)
            pygame.draw.rect(s, C["glass2"], r, border_radius=6)
            pygame.draw.rect(s, col, r, 1, border_radius=6)
            s.blit(self.app.txt(str(n), 40, col), (r.left + 18, r.top + 12))
            s.blit(self.app.txt(lab, 12, C["amber"], spacing=2), (r.left + 18, r.bottom - 30))
        nm = v["near"]
        if v["tags"] and nm:
            txt = "NEAREST TRACKER ABOUT %s" % (("%d FT" % round(nm * 3.28084)) if self.app.imperial else "%.1f M" % nm)
            s.blit(self.app.txt(txt, 16, C["amber"]), (x, y + 130))
        # kinds, by the radar's own short words (a maker or a class, never a name or an address)
        s.blit(self.app.txt("WHAT KIND", 13, C["amber"], spacing=3), (x, y + 172))
        top = v["kinds"]
        colw = (body.width - 48) // 2
        for i, (w, n) in enumerate(top):
            cx, cy = x + (i % 2) * colw, y + 200 + (i // 2) * 30
            s.blit(self.app.fit(w, 15, C["text"], colw - 90, bold=False), (cx, cy))
            t = self.app.txt(str(n), 15, C["vfd"])
            s.blit(t, (cx + colw - 40 - t.get_width(), cy))
        s.blit(self.app.txt("LISTEN ONLY. NOTHING IS SAVED. A MATCH IS A HINT, NOT PROOF.", 12, C["muted"], spacing=1),
               (x, body.bottom - 30))


# --------------------------------------------------------------------------- Secure (Kali)
class Secure(Screen):
    name, sub, accent = "Secure", "Every Kali tool, in Kali's own order. Use them on systems you own or may test.", C["red"]

    def __init__(self, app):
        super().__init__(app)
        self.groups = U.ListView()
        self.tools = U.ListView()
        self.detail = U.ListView()
        self.search = None

    def enter(self):
        cat = self.app.catalogue
        if cat is None:
            self.app.load_catalogue()
        self.fill_groups()

    def fill_groups(self):
        cat = self.app.catalogue
        items = []
        if self.search is not None:
            items.append({"key": "search", "title": 'SEARCH: "%s"' % self.search, "right": str(len(self.results())),
                          "color": C["amber"]})
        if cat:
            for g in cat.groups:
                items.append({"key": g.key, "title": g.name, "right": str(g.count())})
        self.groups.set(items)
        self.fill_tools()

    def results(self):
        return self.app.catalogue.search(self.search) if (self.app.catalogue and self.search) else []

    def fill_tools(self):
        cat = self.app.catalogue
        g = self.groups.cur()
        items = []
        if cat and g:
            if g["key"] == "search":
                items = [{"key": t.id, "title": t.name, "sub": t.desc or t.cmd, "tool": t} for t in self.results()]
            else:
                grp = next((x for x in cat.groups if x.key == g["key"]), None)
                for head, ts in (grp.sections if grp else []):
                    if head:
                        items.append({"head": True, "title": head})
                    items += [{"key": t.id + "@" + (head or ""), "title": t.name, "sub": t.desc or t.cmd, "tool": t} for t in ts]
        self.tools.set(items)
        self.fill_detail()

    def fill_detail(self):
        t = (self.tools.cur() or {}).get("tool")
        items = []
        if t:
            if t.installer:
                items.append({"key": "open", "title": "Install it with Kali's installer", "sub": "In a terminal: " + t.cmd,
                              "color": C["amber"]})
            else:
                items.append({"key": "open", "title": "Open it as root (asks for your password)" if t.root else "Open it",
                              "sub": "In a terminal, as Kali's menu does: " + t.cmd, "color": C["amber"]})
            ps = P.PRESETS.get(t.binary.lower()) or P.PRESETS.get(t.name.lower()) or []
            if ps:
                items.append({"head": True, "title": "Presets: typed for you, you press Enter"})
            for i, (label, cmd) in enumerate(ps):
                items.append({"key": "p%d" % i, "title": label, "sub": cmd, "preset": cmd})
        self.detail.set(items, keep="open")

    def run_preset(self, cmd):
        need = P.fields(cmd)
        values = {}

        def ask(i):
            if i == len(need):
                full = P.fill(cmd, values)
                for k, v in values.items():
                    self.app.remember(k, v)
                ok = K.type_command(full, self.app.rundir(), self.app.child_env())
                self.app.say("TYPED IN A TERMINAL: CHECK IT, THEN PRESS ENTER" if ok else "NO TERMINAL FOUND", 3.5)
                self.app.log("secure: preset typed for %s" % cmd.split()[0 if cmd.split()[0] != "sudo" else 1])
                return
            f = need[i]

            def put(v, f=f):
                v = (v or "").strip()
                if v:
                    values[f] = v
                    ask(i + 1)
            opts = [(v, (lambda v=v: put(v))) for v in P.suggestions(f, self.app.recent)]
            opts.append(("Type it...", lambda: self.app.keyboard("The " + P.FIELD_LABEL[f], "", put, maxlen=120)))
            if len(opts) == 1:
                self.app.keyboard("The " + P.FIELD_LABEL[f], "", put, maxlen=120)
            else:
                self.app.choose("Which " + P.FIELD_LABEL[f] + "?", opts, note=cmd)
        ask(0)

    def key(self, act):
        lvs = (self.groups, self.tools, self.detail)
        if act in ("left", "right"):
            self.focus = max(0, min(2, self.focus + (1 if act == "right" else -1)))
            return True
        if act in ("up", "down"):
            if lvs[self.focus].move(-1 if act == "up" else 1):
                if self.focus == 0:
                    self.fill_tools()
                elif self.focus == 1:
                    self.fill_detail()
            return True
        if act == "a":
            if self.focus < 2:
                self.focus += 1
                return True
            cur = self.detail.cur()
            t = (self.tools.cur() or {}).get("tool")
            if not cur or not t:
                return True
            if cur["key"] == "open":
                ok = K.open_tool(t, self.app.rundir(), self.app.child_env())
                self.app.say(("OPENING %s" % t.name.upper())[:50] if ok else "NO TERMINAL FOUND", 2)
                self.app.log("secure: opened %s" % t.id)
            elif cur.get("preset"):
                self.run_preset(cur["preset"])
            return True
        if act == "b" and self.focus > 0:
            self.focus -= 1
            return True
        return False

    def find(self, text):
        self.search = text.strip() or None
        self.fill_groups()
        self.groups.sel = 0
        self.fill_tools()
        self.focus = 1 if self.search else 0

    def actions(self):
        out = [("Search the tools...", lambda: self.app.keyboard("Search Kali's tools", self.search or "", self.find, maxlen=40))]
        if self.search:
            out.append(("Clear the search", lambda: self.find("")))
        return out

    def hints(self):
        return [("d", "MOVE"), ("A", "OPEN" if self.focus == 2 else "NEXT"), ("B", "BACK"), ("Y", "SEARCH")]

    def about(self):
        t = (self.tools.cur() or {}).get("tool")
        return (t.desc or t.cmd) if t and self.focus >= 1 else self.sub

    def draw(self, s):
        super().draw(s)
        cat = self.app.catalogue
        w0, w1 = 330, 420
        r0 = pygame.Rect(AREA.left, BODY_Y, w0, AREA.bottom - BODY_Y)
        r1 = pygame.Rect(r0.right + 12, BODY_Y, w1, r0.height)
        r2 = pygame.Rect(r1.right + 12, BODY_Y, AREA.right - r1.right - 12, r0.height)
        for i, r in enumerate((r0, r1, r2)):
            U.pane(s, r, self.focus == i, self.accent)
        if cat is None:
            s.blit(self.app.txt("READING KALI'S MENU...", 14, C["muted"], spacing=1), (r0.left + 16, r0.top + 16))
            return
        if not cat.groups:
            for i, ln in enumerate(U.wrap_lines(self.app, "No Kali menu on this system. Deckhand reads the tools from "
                                                "Kali's own menu (the kali-menu package).", 13, C["muted"], r0.width - 32)):
                s.blit(ln, (r0.left + 16, r0.top + 16 + i * 20))
            return
        self.groups.draw(self.app, s, r0.inflate(-10, -10), self.focus == 0, row_h=40)
        self.tools.draw(self.app, s, r1.inflate(-10, -10), self.focus == 1, row_h=48)
        t = (self.tools.cur() or {}).get("tool")
        if t:
            x, y = r2.left + 16, r2.top + 14
            s.blit(self.app.fit(t.name, 20, C["text"], r2.width - 32), (x, y))
            lines = U.wrap_lines(self.app, t.desc or "No manual page summary.", 13, C["muted"], r2.width - 32, maxlines=3)
            for i, ln in enumerate(lines):
                s.blit(ln, (x, y + 32 + i * 18))
            top = y + 40 + len(lines) * 18
            self.detail.draw(self.app, s, (r2.left + 6, top, r2.width - 12, r2.bottom - top - 8), self.focus == 2, row_h=48)


# --------------------------------------------------------------------------- Know
class Know(Screen):
    name, sub, accent = "Know", "An offline library: articles you can read with no internet", BLUE

    def __init__(self, app):
        super().__init__(app)
        self.lv = U.ListView()
        self.res = U.ListView()
        self.article = None          # (title, text, book, entry path)
        self.scroll = 0
        self.zims = []
        self.libzim = None
        self.titles = {}             # book -> (its own title, articles), read in the background

    def dirs(self):
        return LB.dirs()

    def enter(self):
        self.zims = LB.books()
        self.libzim = LB.have_reader()
        self.fill()
        self.app.know_line = ("%d BOOK%s" % (len(self.zims), "" if len(self.zims) == 1 else "S")) if self.zims else "SET UP"
        if self.libzim and any(p not in self.titles for p in self.zims):
            self.app.bg(lambda zs=tuple(self.zims): self.read_titles(zs), self.got_titles)

    @staticmethod
    def read_titles(zs):
        out = {}
        for p in zs:
            try:
                out[p] = LB.info(p)
            except Exception:  # noqa: BLE001 - a damaged book keeps its file name
                out[p] = None
        return out

    def got_titles(self, r):
        if isinstance(r, dict):
            self.titles.update({p: t for p, t in r.items() if t})
            self.fill()

    def documents(self, p):
        """A library of documents (Kiwix's survival guides): one page that lists PDFs, nothing to search by title.
        It opens in the browser, where the documents are."""
        t = self.titles.get(p)
        return bool(t) and t[1] <= 2 and LB.have_server()

    def fill(self):
        items = []
        for p in self.zims:
            t = self.titles.get(p)
            try:
                size = LB.size_text(os.path.getsize(p))
            except OSError:
                size = ""
            what = "DOCUMENTS, IN THE BROWSER" if self.documents(p) else ("%s ARTICLES" % format(t[1], ",")) if t else ""
            items.append({"key": p, "title": t[0] if t else os.path.basename(p)[:-4].replace("_", " "),
                          "sub": (what + "  " if what else "") + size})
        self.lv.set(items)

    def search_book(self, p, title):
        self.app.keyboard("Search " + title, "", lambda t: self.search_in(p, t), maxlen=60)

    def search_in(self, path, text):
        def done(r):
            if isinstance(r, Exception):
                self.app.say("COULD NOT SEARCH THAT BOOK")
                return
            self.res.set([{"key": p, "title": t, "right": k, "rcolor": C["amber"], "path": path, "kind": k}
                          for p, t, k in r], keep="")
            self.res.sel = 0
            self.focus = 1
            if not r:
                self.app.say("NOTHING FOUND FOR THAT", 2)
        self.app.bg(lambda: LB.search(path, text), done)

    def open_result(self, c):
        if c.get("kind"):
            self.open_in_browser(c["path"], c["key"])
            return

        def done(r):
            if isinstance(r, ValueError):
                self.open_in_browser(c["path"], c["key"])
            elif isinstance(r, Exception):
                self.app.say("COULD NOT OPEN THAT ARTICLE")
            else:
                self.article, self.scroll, self.focus = (r[0], r[1], c["path"], c["key"]), 0, 2
        self.app.bg(lambda: LB.read(c["path"], c["key"]), done)

    def open_in_browser(self, book=None, entry=None):
        """Pictures, documents and whole pages open in the browser, served by kiwix-serve on this computer only."""
        if not LB.have_server():
            self.app.say("THE BROWSER VIEW NEEDS KIWIX-TOOLS", 3)
            return
        rundir, env = self.app.rundir(), self.app.child_env()

        def work():
            if not LB.start(rundir, env):
                raise OSError("it did not start")
            return LB.url(book, entry)

        def done(r):
            if isinstance(r, Exception):
                self.app.say(("COULD NOT START THE LIBRARY SERVER: %s" % r).upper()[:60], 3)
                return
            self.app.open_url(r, "the library")
        self.app.say("OPENING IT IN THE BROWSER...", 1.5)
        self.app.bg(work, done)

    def stop_server(self):
        ok = LB.stop(self.app.rundir())
        self.app.say("LIBRARY SERVER STOPPED" if ok else "THE LIBRARY SERVER WAS NOT RUNNING", 2)

    def key(self, act):
        if self.focus == 2:
            if act in ("up", "down"):
                self.scroll = max(0, self.scroll + (-3 if act == "up" else 3))
            elif act in ("left", "right"):
                self.scroll = max(0, self.scroll + (-25 if act == "left" else 25))
            elif act == "b":
                self.focus, self.article = 1, None
            else:
                return False
            return True
        if act in ("left", "right"):
            self.focus = 1 if act == "right" and self.res.items else 0
            return True
        if act in ("up", "down"):
            (self.lv if self.focus == 0 else self.res).move(-1 if act == "up" else 1)
            return True
        if act == "a":
            if self.focus == 0 and self.lv.cur() and self.libzim:
                p, title = self.lv.cur()["key"], self.lv.cur()["title"]
                if self.documents(p):
                    self.open_in_browser(p)
                else:
                    self.search_book(p, title)
            elif self.focus == 1 and self.res.cur():
                self.open_result(self.res.cur())
            return True
        if act == "b" and self.focus == 1:
            self.focus = 0
            return True
        return False

    def actions(self):
        out = []
        if self.focus == 2 and self.article:
            out.append(("Open this page in the browser (pictures, links)",
                        lambda a=self.article: self.open_in_browser(a[2], a[3])))
        cur = self.lv.cur() if self.focus == 0 else None
        if cur and self.libzim:
            out.append(("Search " + cur["title"], lambda c=cur: self.search_book(c["key"], c["title"])))
            if LB.have_server():
                out.append(("Open " + cur["title"] + " in the browser", lambda c=cur: self.open_in_browser(c["key"])))
        if self.zims and LB.have_server():
            out.append(("Open the whole library in the browser", lambda: self.open_in_browser()))
            if LB.serving(self.app.rundir()):
                out.append(("Stop the library server", self.stop_server))
        return out

    def hints(self):
        if self.focus == 2:
            return [("d", "SCROLL / PAGE"), ("B", "RESULTS"), ("Y", "MORE")]
        if self.focus == 1:
            return [("d", "MOVE"), ("A", "OPEN"), ("B", "BOOKS"), ("Y", "MORE")]
        cur = self.lv.cur()
        return [("d", "MOVE"), ("A", "OPEN" if cur and self.documents(cur["key"]) else "SEARCH"), ("B", "BACK"), ("Y", "MORE")]

    def about(self):
        c = self.res.cur() if self.focus == 1 else None
        if c and c.get("kind"):
            return "A %s: A opens it in the browser" % ("picture" if c["kind"] == "PICTURE" else "document" if c["kind"] == "PDF" else "file")
        return self.sub

    def draw(self, s):
        super().draw(s)
        body = pygame.Rect(AREA.left, BODY_Y, AREA.width, AREA.bottom - BODY_Y)
        if self.focus == 2 and self.article:
            U.pane(s, body, True, self.accent)
            title, text = self.article[0], self.article[1]
            s.blit(self.app.fit(title, 22, C["text"], body.width - 48), (body.left + 24, body.top + 14))
            lines = U.wrap_lines(self.app, text, 15, (214, 230, 232), body.width - 48, maxlines=4000)
            rows = (body.height - 70) // 21
            self.scroll = min(self.scroll, max(0, len(lines) - rows))
            for i, ln in enumerate(lines[self.scroll:self.scroll + rows]):
                s.blit(ln, (body.left + 24, body.top + 52 + i * 21))
            return
        left = pygame.Rect(AREA.left, BODY_Y, 460, body.height)
        right = pygame.Rect(left.right + 16, BODY_Y, AREA.right - left.right - 16, body.height)
        U.pane(s, left, self.focus == 0, self.accent)
        U.pane(s, right, self.focus == 1, self.accent)
        if not self.zims or not self.libzim:
            msg = ("No books yet. " if not self.zims else "") + ("The reader needs python3-libzim (in Kali's repository). "
                                                                   if not self.libzim else "")
            msg += ("Books are .zim files - Wikipedia, medical, repair guides and many more from the Kiwix library - "
                    "kept in ~/Library or ~/.local/share/deckhand/library.")
            for i, ln in enumerate(U.wrap_lines(self.app, msg, 14, C["muted"], left.width - 32)):
                s.blit(ln, (left.left + 16, left.top + 16 + i * 21))
            if self.zims:
                self.lv.draw(self.app, s, (left.left + 6, left.top + 180, left.width - 12, left.height - 186), False)
            return
        self.lv.draw(self.app, s, left.inflate(-12, -12), self.focus == 0, row_h=48)
        self.res.draw(self.app, s, right.inflate(-12, -12), self.focus == 1, row_h=40, empty="A ON A BOOK SEARCHES IT")


# --------------------------------------------------------------------------- Power and kit
RAIL_WORDS = {"GPS": "the GPS", "LORA": "the LoRa radio (the mesh)", "SDR": "the SDR (the receiver)", "USB": "the inside USB port"}


class Power(Screen):
    name, sub, accent = "Power", "Battery, the radios' power, Wi-Fi, Bluetooth and the screen", GREEN
    wants = frozenset({"sys"})

    def __init__(self, app):
        super().__init__(app)
        self.lv = U.ListView()
        self.kit = None

    def enter(self):
        self.due.clear()

    def tick(self, now):
        self.every("kit", 3, lambda: self.app.hub.get("/api/state"), self.got)

    def got(self, r):
        kit = (r or {}).get("kit") if not isinstance(r, Exception) else None
        kit = kit if isinstance(kit, dict) else None
        same = (kit is None) == (self.kit is None) and (kit or {}).get("rails") == (self.kit or {}).get("rails")
        self.kit = kit
        return False if same else None

    def rail(self, name, on):
        def go():
            def done(r):
                if isinstance(r, Exception):
                    r = (False, str(r), None)
                self.app.say((r[1] or ("%s %s" % (name, "ON" if on else "OFF"))).upper()[:60], 2.5)
                self.due.clear()
            self.app.bg(lambda: self.app.hub.do({"a": "rail", "name": name, "on": on}), done)
        if on:
            go()
        else:
            self.app.confirm("SWITCH %s OFF?" % name, "This cuts the power to %s until you switch it on again." % RAIL_WORDS.get(name, name), go)

    def speed(self):
        cur = SI.GOV_MODE.get(self.app.sys.get().get("governor") or "")

        def pick(mode):
            def go():
                ok = SI.set_mode(mode)
                self.app.sys.refresh()
                self.app.say(("SPEED: %s" % mode.upper()) if ok else "COULD NOT CHANGE THE SPEED", 2)
                self.app.log("power: speed %s (%s)" % (mode, "done" if ok else "failed"))
            return go
        opts = [("Saver: slowest, the longest battery", pick("saver")),
                ("Balanced: fast when busy (the usual)", pick("balanced")),
                ("Full: always fastest, warmer, the shortest battery", pick("full"))]
        self.app.choose("Speed", opts, note="Back to Balanced when the kit restarts.",
                        default=[m for m, _g in SI.MODES].index(cur) if cur in dict(SI.MODES) else 1)

    def key(self, act):
        cur = self.lv.cur()
        if act in ("up", "down"):
            self.lv.move(-1 if act == "up" else 1)
            return True
        if act in ("left", "right") and cur and cur["key"] == "bright":
            self.app.brighter(1 if act == "right" else -1)
            return True
        if act == "a":
            if not cur:
                return True
            k = cur["key"]
            if k.startswith("rail:"):
                self.rail(k[5:], not cur.get("on"))
            elif k in ("wifi", "bt", "screen"):
                self.app.menu_select(k)
            elif k == "speed":
                if SI.helper_ready():
                    self.speed()
                else:
                    self.app.say("NEEDS DECKHAND'S POWER HELPER", 2.5)
            elif k == "bright":
                self.app.say("LEFT AND RIGHT CHANGE THE BRIGHTNESS", 2)
            return True
        return False

    def hints(self):
        cur = self.lv.cur() or {}
        if cur.get("key") == "bright":
            return [("dv", "MOVE"), ("dh", "DIMMER / BRIGHTER"), ("B", "BACK")]
        return [("d", "MOVE"), ("A", "CHOOSE" if cur.get("key") == "speed" else "SWITCH"), ("B", "BACK")]

    def draw(self, s):
        super().draw(s)
        d = self.app.sys.get()
        left = pygame.Rect(AREA.left, BODY_Y, 560, AREA.bottom - BODY_Y)
        right = pygame.Rect(left.right + 16, BODY_Y, AREA.right - left.right - 16, left.height)
        U.pane(s, left, False, self.accent)
        U.pane(s, right, True, self.accent)
        x, y = left.left + 22, left.top + 16
        bat = d.get("bat")
        s.blit(self.app.txt(("%d%%" % bat) if bat is not None else "--", 56, C["vfd"] if (bat or 0) >= 30 else C["amber"]), (x, y))
        st = (d.get("bat_state") or "").upper()
        s.blit(self.app.txt(st or "NO BATTERY FOUND", 16, C["text"], spacing=2), (x + 190, y + 12))
        if d.get("bat_hours"):
            s.blit(self.app.txt("ABOUT %s LEFT" % fmt_hm(d["bat_hours"]), 16, C["amber"], spacing=1), (x + 190, y + 40))
        rows = []
        if d.get("power_w") is not None:
            rows.append(("DRAWING", "%.1f W" % d["power_w"]))
        if d.get("temp") is not None:
            rows.append(("CPU", "%d C  LOAD %d%%" % (round(d["temp"]), round(d.get("cpu") or 0))))
        if d.get("disk_free_gb") is not None:
            rows.append(("STORAGE", "%d GB FREE" % round(d["disk_free_gb"])))
        if d.get("uptime"):
            rows.append(("UP", fmt_hm(d["uptime"] / 3600.0)))
        yy = y + 100
        for k, v in rows:
            s.blit(self.app.txt(k, 12, C["amber"], spacing=3), (x, yy))
            s.blit(self.app.txt(v, 16, C["text"]), (x + 170, yy - 2))
            yy += 32
        items = [{"head": True, "title": "Radios on the AIO board"}]
        rails = (self.kit or {}).get("rails") if isinstance(self.kit, dict) else None
        if isinstance(rails, dict) and rails:
            for name in ("GPS", "LORA", "SDR", "USB"):
                if name in rails:
                    on = rails[name]                       # True, False, or None when Spectral could not read it
                    items.append({"key": "rail:" + name, "title": {"LORA": "LoRa (mesh)", "SDR": "SDR (receiver)",
                                                                  "USB": "Inside USB"}.get(name, name),
                                  "right": "ON" if on else "OFF" if on is False else "--",
                                  "rcolor": C["vfd"] if on else C["muted"], "on": bool(on)})
        else:
            items.append({"key": "none", "title": "Spectral reports the board's switches", "color": C["muted"]})
        br, brm, gov = d.get("brightness"), d.get("brightness_max"), d.get("governor")
        ready = SI.helper_ready()
        items += [{"head": True, "title": "Screen and speed"},
                  {"key": "bright", "title": "Brightness",
                   "right": ("%d / %d" % (br, brm)) if (ready and br is not None and brm) else "--"},
                  {"key": "speed", "title": "Speed",
                   "right": SI.GOV_MODE.get(gov or "", gov or "--").upper() if ready else "--"},
                  {"head": True, "title": "This kit"},
                  {"key": "wifi", "title": "Wi-Fi", "right": "ON" if d.get("wifi_on") else "OFF" if d.get("wifi_on") is False else "--"},
                  {"key": "bt", "title": "Bluetooth", "right": "ON" if d.get("bt") else "OFF" if d.get("bt") is False else "--"},
                  {"key": "screen", "title": "Screen off (any key wakes it)"}]
        self.lv.set(items)
        self.lv.draw(self.app, s, right.inflate(-12, -12), True, row_h=44)


def fmt_hm(hours):
    m = int(round(hours * 60))
    return ("%dH %02dM" % (m // 60, m % 60)) if m >= 60 else "%dM" % m


# --------------------------------------------------------------------------- Apps
class Apps(Screen):
    name, sub, accent = "Apps", "Your Favorites first, then everything else in the menu (Kali's tools are in Secure)", C["vfd"]

    def __init__(self, app):
        super().__init__(app)
        self.lv = U.ListView()

    def enter(self):
        self.app.bg(self.read, self.got)

    def read(self):
        fav = {e.id for e in self.app.apps}
        out = []
        seen = set()
        for d in A.data_dirs():
            for p in glob.glob(os.path.join(d, "applications", "*.desktop")):
                i = os.path.basename(p)[:-8]
                if i in seen or i in fav or i.startswith("kali-") or i in A.SELF_IDS:
                    continue
                seen.add(i)
                try:
                    with open(p, encoding="utf-8", errors="replace") as f:
                        txt = f.read()
                except OSError:
                    continue
                if "NoDisplay=true" in txt or "Hidden=true" in txt or "Type=Application" not in txt:
                    continue
                e = A.load(i)
                if e:
                    out.append(e)
        return sorted(out, key=lambda e: e.name.lower())

    def got(self, r):
        if isinstance(r, Exception):
            r = []
        items = [{"head": True, "title": "Favorites"}]
        items += [{"key": e.id, "title": e.name, "sub": e.comment, "entry": e} for e in self.app.apps]
        items += [{"head": True, "title": "Everything else"}]
        items += [{"key": e.id, "title": e.name, "sub": e.comment, "entry": e} for e in r]
        self.lv.set(items)

    def key(self, act):
        if act in ("up", "down"):
            self.lv.move(-1 if act == "up" else 1)
            return True
        if act in ("left", "right"):
            self.lv.page(-1 if act == "left" else 1, 12)
            return True
        if act == "a" and self.lv.cur():
            self.app.src = "apps list"
            self.app.open_entry(self.lv.cur()["entry"])
            return True
        return False

    def actions(self):
        return [("Add-ons: install, update or remove Deckhand's apps", lambda: self.app.push(Addons(self.app)))]

    def hints(self):
        return [("d", "MOVE / PAGE"), ("A", "OPEN"), ("B", "BACK"), ("Y", "ADD-ONS")]

    def draw(self, s):
        super().draw(s)
        body = pygame.Rect(AREA.left, BODY_Y, AREA.width, AREA.bottom - BODY_Y)
        U.pane(s, body, True, self.accent)
        self.lv.draw(self.app, s, body.inflate(-12, -12), True, row_h=46, empty="READING THE MENU...")


# --------------------------------------------------------------------------- Add-ons
class Addons(Screen):
    """Deckhand's apps from their tagged releases on GitHub, and the system packages they use. GitHub is asked when
    this screen opens (or on Y), never in the background. A download is checked against its checksum before anything
    runs; installing and removing happen in a terminal under sudo, where apt or the step itself asks first."""
    name, sub, accent = "Add-ons", "Install, update or remove the apps from their releases on GitHub", C["amber"]

    def __init__(self, app):
        super().__init__(app)
        self.lv = U.ListView()
        self.acts = U.ListView()
        self.st = {a.id: {"err": "asking GitHub..."} for a in AD.CATALOG}   # id -> ver, how, rel, err
        self.local = False         # installed() has answered
        self.pk = None             # (packages, updates or None) from apt's simulation; None while it is asked
        self.apt_key = None        # what apt was last asked about: (installed apps, dpkg and lists times)
        self.offered = False       # the restart after an update has been offered (it is chosen for you once)

    def enter(self):
        self.ask_github(fresh=False)

    def tick(self, now):
        self.every("local", 5, AD.local_state, self.got_local)     # an install or removal in the terminal shows here

    # ------------------------------------------------------------------ answers
    def ask_github(self, fresh=True):
        for a in AD.CATALOG:
            self.st[a.id].update(rel=None, err="asking GitHub...")
            self.app.bg(lambda a=a: AD.newest_release(a, fresh), lambda r, a=a: self.got_rel(a, r))
        self.fill()

    def got_rel(self, a, r):
        if isinstance(r, AD.Problem):
            self.st[a.id].update(rel=None, err=str(r))
        elif isinstance(r, Exception):
            self.st[a.id].update(rel=None, err="GitHub could not be asked")
        else:
            self.st[a.id].update(rel=r, err=None if r else "no release yet")
        self.fill()

    def got_local(self, r):
        if isinstance(r, Exception):
            return False
        for i, (ver, how) in r["apps"].items():
            self.st[i].update(ver=ver, how=how)
        self.local = True
        ids = tuple(i for i, (ver, how) in r["apps"].items() if ver)
        if (ids, r["stamp"]) != self.apt_key:
            self.apt_key = (ids, r["stamp"])
            self.ask_apt()
        self.fill()

    def ask_apt(self):
        ids = tuple(i for i, v in self.st.items() if v.get("ver"))
        self.pk = None
        self.app.bg(lambda: AD.packages(ids), self.got_pk)
        self.fill()

    def got_pk(self, r):
        self.pk = r if isinstance(r, tuple) else ([], None)
        self.fill()

    # ------------------------------------------------------------------ rows and what they offer
    def newer(self, a):
        """The release when it is newer than what is installed (None otherwise)."""
        st = self.st[a.id]
        rel, ver = st.get("rel"), st.get("ver")
        return rel if rel and ver and AD.vkey(rel.version) > AD.vkey(ver) else None

    def restart_due(self):
        ver = self.st["deckhand"].get("ver")
        return bool(ver) and AD.vkey(ver) > AD.vkey(self.app.version)

    def status(self, a):
        st = self.st[a.id]
        if not self.local:
            return "...", C["muted"]
        if a.id == "deckhand" and self.restart_due():
            return "RESTART", C["amber"]
        if st.get("how") == "by hand":
            return "BY HAND", C["amber"]
        if self.newer(a):
            return "%s > %s" % (st["ver"], st["rel"].version), C["amber"]
        if st.get("ver"):
            return st["ver"], C["vfd"]
        return "NOT HERE", C["muted"]

    def fill(self):
        items = [{"head": True, "title": "Apps"}]
        for a in AD.CATALOG:
            right, col = self.status(a)
            items.append({"key": a.id, "title": a.name, "sub": a.about, "right": right, "rcolor": col})
        pk = self.pk
        if pk is None:
            right, col, sub = "...", C["muted"], "asking apt (a simulation: nothing changes)"
        elif pk[1] is None:
            right, col, sub = "--", C["muted"], "apt could not be asked"
        else:
            own, also, new, gone = AD.split_plan(*pk)
            n = len(own)
            right = ("%d UPDATE%s" % (n, "" if n == 1 else "S")) if n else "UP TO DATE"
            col = C["amber"] if n else C["vfd"]
            sub = "%d installed packages the apps use" % len(pk[0])
            if also or new or gone:
                sub += "; apt would change %d more for them" % (len(also) + len(new) + len(gone))
        items += [{"head": True, "title": "System"},
                  {"key": "pkgs", "title": "The apps' own packages", "sub": sub, "right": right, "rcolor": col}]
        self.lv.set(items)
        self.fill_acts()

    def fill_acts(self):
        k = (self.lv.cur() or {}).get("key")
        acts, keep = [], None
        if k == "pkgs":
            if self.pk and self.pk[0]:
                acts.append({"key": "pkgs", "title": "Update them (apt shows its plan and asks)", "color": C["amber"]})
        elif k in AD.BY_ID:
            a, st = AD.BY_ID[k], self.st[k]
            ver, how, rel = st.get("ver"), st.get("how"), st.get("rel")
            if k == "deckhand" and self.restart_due():
                acts.append({"key": "restart", "title": "Restart into Deckhand %s" % ver, "color": C["amber"]})
                keep = None if self.offered else "restart"
                self.offered = True
            if how != "by hand":
                if rel and not ver:
                    acts.append({"key": "install", "title": "Install %s" % rel.version, "color": C["amber"]})
                elif self.newer(a):
                    acts.append({"key": "install", "title": "Update to %s" % rel.version, "color": C["amber"]})
                elif rel and how == "installer":
                    acts.append({"key": "install", "title": "Install %s again" % rel.version})
                if how == "package":
                    acts.append({"key": "apt", "title": "Update it with apt"})
                if ver:
                    acts.append({"key": "remove", "title": "Remove %s" % a.name, "color": C["red"]})
        self.acts.set(acts, keep)
        if self.focus == 0 and keep is None:
            self.acts.sel = 0                  # what is offered first is chosen until you move there (never Remove)
        if not acts:
            self.focus = 0

    def detail(self, a):
        """The right pane's lines for an app."""
        st = self.st[a.id]
        ver, how, rel = st.get("ver"), st.get("how"), st.get("rel")
        here = {"installer": "%s, from its installer" % ver, "package": "%s, the Debian package" % ver,
                "by hand": "set up by hand, not from its package"}.get(how, "not installed" if self.local else "...")
        if a.id == "deckhand" and ver and ver != self.app.version:
            here += " (this window runs %s)" % self.app.version
        if rel:
            gh = "%s%s, %s" % (rel.version, " (a pre-release)" if rel.pre else "", rel.date or "undated")
        else:
            gh = st.get("err") or "--"
        out = [("ON THIS KIT", here), ("ON GITHUB", gh)]
        if st.get("refused"):
            out.append(("NOT INSTALLED", st["refused"]))
        if how == "by hand":
            out.append(("LEFT ALONE", "Its files were put in place by hand, so Add-ons does not touch it. Once it is "
                                      "installed from its package, it is looked after here."))
        elif rel and rel.notes:
            out.append(("WHAT IS NEW IN %s" % rel.version, AD.plain_notes(rel.notes)))
        return out

    # ------------------------------------------------------------------ doing it
    def term(self, body, what):
        ok = K.run_script(body, self.app.rundir(), self.app.child_env())
        self.app.log("add-ons: %s %s" % (what, "opened in a terminal" if ok else "failed: no terminal found"))
        return ok

    def go(self, what):
        k = (self.lv.cur() or {}).get("key")
        if what == "pkgs":
            pkgs = list(self.pk[0]) if self.pk else []
            ok = self.term(AD.packages_script(pkgs), "packages update (%d packages)" % len(pkgs))
            self.app.say("APT RUNS IN A TERMINAL" if ok else "NO TERMINAL FOUND", 2.5)
            return
        a = AD.BY_ID.get(k)
        if not a:
            return
        st = self.st[a.id]
        rel = st.get("rel")
        if what == "restart":
            self.app.restart()
        elif what == "apt":
            ok = self.term(AD.packages_script([a.id]), "%s update with apt" % a.id)
            self.app.say("APT RUNS IN A TERMINAL" if ok else "NO TERMINAL FOUND", 2.5)
        elif what == "remove":
            note = "A terminal lists what goes and asks once more; each user's own files stay."
            if not rel:
                note += " There is no release on GitHub to install it again from."
            if a.id == "deckhand":
                note += " This window keeps running until you quit it."

            def remove():
                ok = self.term(AD.remove_script(a), "remove %s" % a.id)
                self.app.say("THE TERMINAL ASKS ONCE MORE" if ok else "NO TERMINAL FOUND", 2.5)
            self.app.confirm("REMOVE %s?" % a.name.upper(), note, remove)
        elif what == "install" and rel:
            def get():
                work = AD.workdir(a)
                try:
                    path, sha, how = AD.fetch(a, rel, work)
                    return AD.install_script(a, rel, path, sha, how, work), sha, how
                except BaseException:
                    shutil.rmtree(work, ignore_errors=True)
                    raise

            def got(r):
                if isinstance(r, Exception):
                    p = r if isinstance(r, AD.Problem) else AD.Problem("it could not be downloaded and checked "
                                                                       "(%s)" % r.__class__.__name__, "IT COULD NOT BE CHECKED")
                    why = str(p)[:-len(": not installed")] if str(p).endswith(": not installed") else str(p)
                    st["refused"] = "%s. Nothing was run (%s)." % (why, time.strftime("%H:%M"))
                    self.app.say("NOT INSTALLED: " + p.short, 5)
                    self.app.log("add-ons: %s %s refused: %s" % (a.id, rel.version, p))
                    return
                st.pop("refused", None)
                body, sha, how = r
                self.app.log("add-ons: %s %s checked (sha256 %s, %s)" % (a.id, rel.version, sha[:16], how))
                ok = self.term(body, "install %s %s" % (a.id, rel.version))
                self.app.say("CHECKED. ITS INSTALLER RUNS IN A TERMINAL" if ok else "NO TERMINAL FOUND", 3)

            def start():
                self.app.say("GETTING %s %s AND CHECKING IT..." % (a.name.upper(), rel.version), 4)
                self.app.bg(get, got)
            verb = "UPDATE TO" if st.get("ver") else "INSTALL"
            self.app.confirm("%s %s %s?" % (verb, a.name.upper(), rel.version),
                             "Release %s from github.com/%s. Its checksum is checked first; then its installer runs "
                             "in a terminal, where apt shows what it would add and asks." % (rel.tag, a.repo), start)

    def key(self, act):
        if act in ("up", "down"):
            if self.focus == 0:
                self.lv.move(-1 if act == "up" else 1)
                self.fill_acts()
            else:
                self.acts.move(-1 if act == "up" else 1)
            return True
        if self.focus == 0 and act in ("right", "a"):
            if self.acts.items:
                self.focus = 1
            elif act == "a":
                self.app.say("NOTHING TO DO FOR THIS ONE", 1.5)
            return True
        if self.focus == 1 and act in ("left", "b"):
            self.focus = 0
            return True
        if self.focus == 1 and act == "a" and self.acts.cur():
            self.go(self.acts.cur()["key"])
            return True
        return False

    def actions(self):
        return [("Ask GitHub again", lambda: self.ask_github(fresh=True)),
                ("Ask apt again", self.ask_apt)]

    def about(self):
        k = (self.lv.cur() or {}).get("key")
        act = (self.acts.cur() or {}).get("key") if self.focus == 1 else None
        if act == "install":
            return "Checked against its checksum first; then its own installer runs in a terminal, under sudo"
        if act == "remove":
            return "A terminal lists what goes and asks once more; each user's own files stay"
        if act == "restart":
            return "Checks that the new Deckhand starts, then starts it and closes this one"
        if act in ("apt", "pkgs") or k == "pkgs":
            return "Only the packages the apps use, with apt's own plan and question: never a full system upgrade"
        if k in AD.BY_ID:
            return "github.com/%s: tagged releases only" % AD.BY_ID[k].repo
        return self.sub

    def hints(self):
        if self.focus == 1:
            return [("dv", "MOVE"), ("A", "DO IT"), ("B", "BACK"), ("Y", "ASK AGAIN")]
        return [("dv", "MOVE"), ("A", "CHOOSE"), ("B", "BACK"), ("Y", "ASK AGAIN")]

    def draw(self, s):
        super().draw(s)
        left = pygame.Rect(AREA.left, BODY_Y, 540, AREA.bottom - BODY_Y)
        right = pygame.Rect(left.right + 16, BODY_Y, AREA.right - left.right - 16, left.height)
        U.pane(s, left, self.focus == 0, self.accent)
        U.pane(s, right, self.focus == 1, self.accent)
        self.lv.draw(self.app, s, left.inflate(-12, -12), self.focus == 0, row_h=52)
        k = (self.lv.cur() or {}).get("key")
        x, y, w = right.left + 18, right.top + 14, right.width - 36
        if k == "pkgs":
            title = "THE APPS' OWN PACKAGES"
            pk = self.pk
            if pk is None:
                lines = [("APT", "being asked (a simulation: nothing changes)")]
            elif pk[1] is None:
                lines = [("APT", "could not be asked")]
            else:
                own, also, new, gone = AD.split_plan(*pk)

                def some(us, fmt, n=8):
                    return ", ".join(fmt % u for u in us[:n]) + (" and %d more" % (len(us) - n) if len(us) > n else "")
                lines = [("INSTALLED (%d)" % len(pk[0]), ", ".join(pk[0]) or "none: no app here uses apt packages"),
                         ("THEIR UPDATES IN APT'S LISTS", some(own, "%s %s > %s") or "none")]
                if also:
                    lines.append(("APT WOULD ALSO UPGRADE, FOR THEM", some(also, "%s %s > %s", 6)))
                if new:
                    lines.append(("APT WOULD ADD", some([(u[0], u[2]) for u in new], "%s %s")))
                if gone:
                    lines.append(("APT WOULD REMOVE", some([(u[0],) for u in gone], "%s")))
                when = AD.lists_date()
                lines.append(("APT'S LISTS", ("from " + time.strftime("%d %b %Y", time.localtime(when)) if when
                                              else "never refreshed") + "; updating refreshes them first. Only these "
                                              "packages: never a full system upgrade."))
        elif k in AD.BY_ID:
            title, lines = AD.BY_ID[k].name.upper(), self.detail(AD.BY_ID[k])
        else:
            return
        s.blit(self.app.txt(title, 18, C["text"], spacing=1), (x, y))
        rows = max(1, len(self.acts.items))
        bottom = right.bottom - 10 - rows * 46
        yy = y + 38
        for label, text in lines:
            if yy + 34 > bottom:
                break
            s.blit(self.app.txt(label, 11, C["amber"], spacing=2), (x, yy))
            yy += 17
            for ln in U.wrap_lines(self.app, text, 13, C["text"], w, maxlines=max(1, (bottom - yy) // 18)):
                s.blit(ln, (x, yy))
                yy += 18
            yy += 8
        self.acts.draw(self.app, s, (right.left + 6, bottom, right.width - 12, rows * 46 + 4), self.focus == 1,
                       row_h=46, empty="NOTHING TO DO FOR THIS ONE")


PILLARS = (("navigate", "NAVIGATE", Navigate, C["amber"]), ("talk", "TALK", Talk, VIOLET),
           ("listen", "LISTEN", Listen, C["vfd"]), ("sense", "SENSE", Sense, C["magenta"]),
           ("secure", "SECURE", Secure, C["red"]), ("know", "KNOW", Know, BLUE),
           ("power", "POWER", Power, GREEN), ("apps", "APPS", Apps, C["vfd"]))


def pillar_icon(key, size, col):
    """The pillars' icons, drawn in code."""
    s = pygame.Surface((size, size), pygame.SRCALPHA, 32)
    c, r = size // 2, size // 2 - 4
    k = size / 64.0
    pygame.draw.rect(s, (8, 18, 30), (0, 0, size, size), border_radius=size // 5)
    pygame.draw.rect(s, col, (0, 0, size, size), 2, border_radius=size // 5)
    t = max(2, int(3 * k))
    if key == "navigate":
        pygame.draw.circle(s, col, (c, c), int(r * 0.78), t)
        pygame.draw.polygon(s, col, [(c, c - r * 0.62), (c + r * 0.2, c), (c, c + r * 0.62), (c - r * 0.2, c)])
        pygame.draw.polygon(s, (8, 18, 30), [(c, c), (c + r * 0.2, c), (c, c + r * 0.62), (c - r * 0.2, c)])
        pygame.draw.polygon(s, col, [(c, c), (c + r * 0.2, c), (c, c + r * 0.62), (c - r * 0.2, c)], 1)
    elif key == "talk":
        pygame.draw.rect(s, col, (int(12 * k), int(14 * k), int(40 * k), int(28 * k)), t, border_radius=int(8 * k))
        pygame.draw.polygon(s, col, [(int(20 * k), int(41 * k)), (int(20 * k), int(52 * k)), (int(31 * k), int(41 * k))])
        for i in range(3):
            pygame.draw.circle(s, col, (int((22 + i * 10) * k), int(28 * k)), max(2, int(3 * k)))
    elif key == "listen":
        pygame.draw.line(s, col, (c, int(26 * k)), (c, int(52 * k)), t)
        pygame.draw.circle(s, col, (c, int(24 * k)), max(2, int(4 * k)))
        for rr in (10, 18):
            rect = (c - int(rr * k), int(24 * k) - int(rr * k), int(2 * rr * k), int(2 * rr * k))
            pygame.draw.arc(s, col, rect, -0.9, 0.9, t)
            pygame.draw.arc(s, col, rect, math.pi - 0.9, math.pi + 0.9, t)
    elif key == "sense":
        for rr in (0.85, 0.55, 0.25):
            pygame.draw.circle(s, col, (c, c), int(r * rr), max(1, t - 1))
        pygame.draw.line(s, col, (c, c), (c + int(r * 0.6), c - int(r * 0.6)), t)
        pygame.draw.circle(s, C["magenta"], (c - int(r * 0.4), c + int(r * 0.2)), max(2, int(4 * k)))
    elif key == "secure":
        pts = [(c, int(10 * k)), (int(50 * k), int(18 * k)), (int(48 * k), int(38 * k)), (c, int(55 * k)),
               (int(16 * k), int(38 * k)), (int(14 * k), int(18 * k))]
        pygame.draw.polygon(s, col, pts, t)
        tt = L.text(">_", int(16 * k), col)
        s.blit(tt, tt.get_rect(center=(c, int(31 * k))))
    elif key == "know":
        pygame.draw.polygon(s, col, [(c, int(20 * k)), (int(12 * k), int(14 * k)), (int(12 * k), int(48 * k)), (c, int(54 * k))], t)
        pygame.draw.polygon(s, col, [(c, int(20 * k)), (int(52 * k), int(14 * k)), (int(52 * k), int(48 * k)), (c, int(54 * k))], t)
        for i in range(3):
            pygame.draw.line(s, col, (int(38 * k), int((26 + i * 7) * k)), (int(47 * k), int((24 + i * 7) * k)), 1)
    elif key == "power":
        pygame.draw.rect(s, col, (int(14 * k), int(20 * k), int(34 * k), int(24 * k)), t, border_radius=int(3 * k))
        pygame.draw.rect(s, col, (int(48 * k), int(27 * k), int(4 * k), int(10 * k)))
        pygame.draw.polygon(s, col, [(int(33 * k), int(22 * k)), (int(24 * k), int(33 * k)), (int(30 * k), int(33 * k)),
                                     (int(27 * k), int(42 * k)), (int(37 * k), int(30 * k)), (int(31 * k), int(30 * k))])
    else:                                                # apps: a grid
        g = int(14 * k)
        for i in range(3):
            for j in range(3):
                pygame.draw.rect(s, col, (int(12 * k) + i * g, int(12 * k) + j * g, int(10 * k), int(10 * k)), 0 if (i + j) % 2 == 0 else 1,
                                 border_radius=2)
    return s


