# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Openseason's pillars: one screen each, driven by the same few keys.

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
import comms as CM
import engine as E
import kalicat as K
import library as LB
import look as L
import presets as P
import reader as RD
import store as S
import term as T
import sysinfo as SI
import ui as U

C = L.C
u = L.u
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
        if not self.lv.items:
            self.build()

    def tick(self, now):
        self.every("threads", 5, self.mesh.threads, self.got_threads)
        cur = self.lv.cur()
        if cur and cur["key"] != PLAN:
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
        self.build(threads)

    def build(self, threads=()):
        n = CM.filled(CM.load(self.app.paths))
        items = [{"head": True, "title": "Plan"},
                 {"key": PLAN, "title": "Comms plan and channels",
                  "sub": "PACE %d of 4 set, contacts, repeaters, emergency channels" % n},
                 {"head": True, "title": "Conversations"}]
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
        if self.app.held("sending on the mesh"):
            return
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
        if cur["key"] == PLAN:
            self.app.push(Comms(self.app))
            return
        self.app.bg(lambda: self.mesh.mark_read(cur["key"]))
        opts = [(q, (lambda q=q: self.send(q))) for q in QUICK]
        opts.append(("Type a message...", lambda: self.app.keyboard(
            "Message to " + cur["thread"].get("name", ""), "", self.send, note="Text only: Openseason never sends a position.")))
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
        out = [("Comms plan and channels", lambda: self.app.push(Comms(self.app)))]
        if cur and cur["key"] != PLAN:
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
        self.lv.draw(self.app, s, left.inflate(-12, -12), self.focus == 0, row_h=52, empty="NOTHING HERE")
        if len(self.lv.items) <= 3:                      # the plan and no conversation
            on = [m for m, st in self.states.items() if st.get("ok")]
            msg = "ASKING THE MESH ENGINES..." if not self.loaded else "NO CONVERSATIONS YET" if on else "NO MESH ENGINE RUNNING"
            s.blit(self.app.txt(msg, 14, C["muted"]), (left.left + 22, left.top + u(150)))
            if self.loaded and not on:
                for i, ln in enumerate(U.wrap_lines(self.app, "Spectral runs the MeshCore and Meshtastic engines. "
                                                    "Open its Mesh screen (Y) to switch one on.", 13, C["muted"], left.width - 44)):
                    s.blit(ln, (left.left + 22, left.top + u(178) + i * u(20)))
        cur = self.lv.cur()
        if not cur:
            return
        if cur["key"] == PLAN:
            Comms.summary(self.app, s, right)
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
            h = u(20) + len(lines) * u(19) + 10
            if y - h < right.top + u(46):
                break
            y -= h
            x = right.left + (40 if m.get("out") else 18)
            s.blit(self.app.txt(meta, 11, C["muted"] if not m.get("out") else C["vfd2"], spacing=1), (x, y))
            for i, ln in enumerate(lines):
                s.blit(ln, (x, y + u(18) + i * u(19)))
            shown += 1
        if not self.msgs:
            s.blit(self.app.txt("NO MESSAGES IN THIS CONVERSATION YET", 13, C["muted"], spacing=1),
                   (right.left + 18, right.top + u(60)))

    def hints(self):
        plan = (self.lv.cur() or {}).get("key") == PLAN
        return [("d", "MOVE"), ("A", "OPEN" if plan else "REPLY"), ("B", "BACK"), ("Y", "MORE")]


# --------------------------------------------------------------------------- the comms plan (opened from Talk)
PLAN = "__plan"


class Comms(Screen):
    name, sub, accent = "Comms plan", "How your group reaches each other, and the channels worth knowing. Openseason only listens.", VIOLET

    def __init__(self, app):
        super().__init__(app)
        self.lv = U.ListView()
        self.plan = CM.load(app.paths)
        self.build()

    def build(self):
        p = self.plan
        items = [{"head": True, "title": "Your plan (PACE)"}]
        for key, name, _help in CM.PACE:
            items.append({"key": "pace:" + key, "title": name, "sub": p["pace"][key] or "not set: A writes it",
                          "color": None if p["pace"][key] else C["muted"]})
        items.append({"key": "times", "title": "Check-in times", "sub": p["times"] or "not set: A writes it",
                      "color": None if p["times"] else C["muted"]})
        items.append({"head": True, "title": "Contacts"})
        for i, c in enumerate(p["contacts"]):
            items.append({"key": "contact:%d" % i, "title": c["name"], "sub": c["how"] or "-"})
        items.append({"key": "contact+", "title": "Add a contact...", "color": C["muted"]})
        items.append({"head": True, "title": "Your repeaters"})
        for i, r in enumerate(p["repeaters"]):
            items.append({"key": "rep:%d" % i, "title": r["name"], "sub": r["note"] or "-", "right": "%.4f" % r["mhz"]})
        items.append({"key": "rep+", "title": "Add a repeater...", "color": C["muted"]})
        group = None
        for i, (g, name, mhz, mode, _who, _note) in enumerate(CM.CHANNELS):
            if g != group:
                group = g
                items.append({"head": True, "title": g})
            items.append({"key": "ch:%d" % i, "title": name, "right": "%.4f %s" % (mhz, mode)})
        self.lv.set(items)

    def store(self):
        try:
            CM.save(self.app.paths, self.plan)
        except OSError:
            self.app.say("COULD NOT SAVE THE PLAN", 3)
        self.build()

    def listen(self, mhz, name):
        def done(r):
            ok = not isinstance(r, Exception) and r[0]
            self.app.say(("LISTENING ON %.4f MHZ" % mhz) if ok else "SPECTRAL DID NOT TUNE: IS IT RUNNING?", 3)
        self.app.bg(lambda: self.app.hub.do({"a": "tune", "mhz": mhz}), done)

    def key(self, act):
        if act in ("up", "down"):
            self.lv.move(-1 if act == "up" else 1)
            return True
        if act in ("left", "right"):
            self.lv.page(-1 if act == "left" else 1, 9)
            return True
        if act != "a":
            return False
        cur = self.lv.cur()
        if not cur:
            return True
        k, p, app = cur["key"], self.plan, self.app
        if k.startswith("pace:"):
            key = k[5:]

            def put(t, key=key):
                p["pace"][key] = (t or "").strip()[:120]
                self.store()
            app.keyboard("%s: how you reach each other" % cur["title"], p["pace"][key], put, maxlen=120,
                         note="For example: Meshtastic, channel LongFast. Or: GMRS 20 with our tone. Empty clears it.")
        elif k == "times":
            def put(t):
                p["times"] = (t or "").strip()[:120]
                self.store()
            app.keyboard("Check-in times", p["times"], put, maxlen=120, note="For example: the top of every third hour, for 3 minutes.")
        elif k == "contact+":
            def put(t):
                c = CM.parse_contact(t)
                if not c:
                    app.say("A NAME FIRST, THEN A COMMA")
                    return
                p["contacts"].append(c)
                self.store()
            app.keyboard("A contact: name, how to reach them", "", put, maxlen=160, note="For example: Sam, mesh node SAM1 or 146.520")
        elif k == "rep+":
            def put(t):
                r = CM.parse_repeater(t)
                if not r:
                    app.say("NAME, THEN THE FREQUENCY IN MHZ")
                    return
                p["repeaters"].append(r)
                self.store()
            app.keyboard("A repeater: name, MHz you listen on, notes", "", put, maxlen=160,
                         note="For example: Hilltop, 146.940, -0.6 offset, tone 103.5")
        elif k.startswith("contact:"):
            i = int(k[8:])

            def gone(i=i):
                del p["contacts"][i]
                self.store()
            app.choose(p["contacts"][i]["name"], [("Keep", lambda: None), ("Remove from the plan", gone, C["red"])])
        elif k.startswith("rep:"):
            i = int(k[4:])
            r = p["repeaters"][i]

            def gone(i=i):
                del p["repeaters"][i]
                self.store()
            app.choose(r["name"], [("Listen on %.4f MHz" % r["mhz"], lambda: self.listen(r["mhz"], r["name"])),
                                   ("Remove from the plan", gone, C["red"])])
        elif k.startswith("ch:"):
            g, name, mhz, _mode, _who, _note = CM.CHANNELS[int(k[3:])]
            if g == "Weather":
                self.app.bg(lambda: self.app.hub.do({"a": "listen", "g": "noaa"}),
                            lambda r: app.say("NOAA WEATHER ON THE RECEIVER" if not isinstance(r, Exception) and r[0]
                                              else "SPECTRAL DID NOT ANSWER: IS IT RUNNING?", 3))
            else:
                self.listen(mhz, name)
        return True

    def hints(self):
        k = (self.lv.cur() or {}).get("key", "")
        a = "LISTEN" if k.startswith("ch:") else "CHOOSE" if k.startswith(("rep:", "contact:")) else "WRITE"
        return [("d", "MOVE / PAGE"), ("A", a), ("B", "BACK")]

    def about(self):
        return "Your plan stays in a file only you can read. Openseason transmits nothing here: A on a channel listens."

    @staticmethod
    def summary(app, s, right):
        """The plan at a glance (Talk shows it beside the plan's row)."""
        p = CM.load(app.paths)
        x, y, wd = right.left + 22, right.top + 16, right.width - 44
        s.blit(app.txt("YOUR COMMS PLAN", 13, C["amber"], spacing=3), (x, y))
        y += u(34)
        for key, name, _help in CM.PACE:
            s.blit(app.txt(name[0], 26, VIOLET), (x, y - 2))
            s.blit(app.txt(name.upper(), 11, C["muted"], spacing=2), (x + 34, y))
            v = p["pace"][key]
            s.blit(app.fit(v or "not set", 15, C["text"] if v else C["muted"], wd - 34, bold=bool(v)), (x + 34, y + u(16)))
            y += u(50)
        ci = app.txt("CHECK-IN", 11, C["muted"], spacing=2)
        s.blit(ci, (x, y + 6))
        cw = ci.get_width() + 14
        s.blit(app.fit(p["times"] or "not set", 15, C["text"] if p["times"] else C["muted"], wd - cw, bold=bool(p["times"])), (x + cw, y + 4))
        y += u(40)
        s.blit(app.txt("%d CONTACT%s   %d REPEATER%s   %d REFERENCE CHANNELS" % (
            len(p["contacts"]), "" if len(p["contacts"]) == 1 else "S", len(p["repeaters"]),
            "" if len(p["repeaters"]) == 1 else "S", len(CM.CHANNELS)), 12, C["muted"], spacing=1), (x, y + 6))
        s.blit(app.txt("A OPENS THE PLAN", 12, C["amber"], spacing=2), (x, right.bottom - 34))

    def draw(self, s):
        super().draw(s)
        left = pygame.Rect(AREA.left, BODY_Y, 560, AREA.bottom - BODY_Y)
        right = pygame.Rect(left.right + 16, BODY_Y, AREA.right - left.right - 16, left.height)
        U.pane(s, left, True, self.accent)
        U.pane(s, right, False, self.accent)
        self.lv.draw(self.app, s, left.inflate(-12, -12), True, row_h=46)
        cur = self.lv.cur()
        if not cur:
            return
        app, k = self.app, cur["key"]
        x, y, wd = right.left + 22, right.top + 18, right.width - 44

        def para(text, y, col=C["muted"], size=14):
            lines = U.wrap_lines(app, text, size, col, wd)
            for i, ln in enumerate(lines):
                s.blit(ln, (x, y + i * u(size + 8)))
            return y + len(lines) * u(size + 8)
        if k.startswith("ch:"):
            _g, name, mhz, mode, who, note = CM.CHANNELS[int(k[3:])]
            s.blit(app.fit(name.upper(), 22, C["text"], wd), (x, y))
            big = app.txt("%.4f" % mhz, 40, C["vfd"])
            s.blit(big, (x, y + u(40)))
            s.blit(app.txt("MHZ  %s" % mode, 15, C["vfd2"], spacing=2), (x + big.get_width() + 12, y + u(62)))
            s.blit(app.txt("WHO MAY TRANSMIT", 11, C["amber"], spacing=3), (x, y + u(110)))
            y2 = para(who, y + u(130), C["text"])
            if note:
                para(note, y2 + u(12))
            s.blit(app.txt("A LISTENS HERE ON SPECTRAL'S RECEIVER", 12, C["amber"], spacing=2), (x, right.bottom - 34))
        elif k.startswith("pace:") or k == "times":
            name = cur["title"]
            s.blit(app.txt(name.upper(), 22, C["text"]), (x, y))
            v = self.plan["pace"][k[5:]] if k.startswith("pace:") else self.plan["times"]
            y2 = para(v or "Not set yet.", y + u(44), C["vfd"] if v else C["muted"], 16)
            if k.startswith("pace:"):
                y2 = para(next(h for kk, _n, h in CM.PACE if kk == k[5:]), y2 + u(16))
                para("PACE: four ways to reach each other, agreed in advance and tried in this order. Write them down "
                     "for everyone in your group; a plan only you know is not a plan.", y2 + u(12))
            else:
                para("When everyone listens: short windows at set times save batteries and make a missed call obvious.", y2 + u(16))
        elif k.startswith("contact:"):
            c = self.plan["contacts"][int(k[8:])]
            s.blit(app.fit(c["name"], 22, C["text"], wd), (x, y))
            para(c["how"] or "-", y + u(44), C["vfd"], 16)
        elif k.startswith("rep:"):
            r = self.plan["repeaters"][int(k[4:])]
            s.blit(app.fit(r["name"], 22, C["text"], wd), (x, y))
            s.blit(app.txt("%.4f MHZ" % r["mhz"], 30, C["vfd"]), (x, y + u(40)))
            para(r["note"] or "-", y + u(90))
        else:
            para("Contacts: who, and how to reach them (a mesh node, a call sign, a channel)." if k == "contact+" else
                 "Repeaters you can reach: the frequency you listen on, then its offset and tone as notes. Openseason "
                 "cannot carry a repeater directory (their licences do not allow it), so these are yours to add.", y)


# --------------------------------------------------------------------------- Listen
class Listen(Screen):
    name, sub, accent = "Listen", "The receiver on Spectral's radio: weather, aviation, marine, CB, FRS and more", C["vfd"]

    def __init__(self, app):
        super().__init__(app)
        self.lv = U.ListView()
        self.state = None
        self.bands_loaded = False
        self.bands = []
        self.wx_sub = None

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
        self.bands = list(r)
        self.build()

    def wx(self):
        w = (self.state or {}).get("wx")
        return w if isinstance(w, dict) else {}

    def wx_words(self):
        """The weather watch in a few words, and whether it is on."""
        w = self.wx()
        if not w.get("have"):
            return "needs Spectral 0.3 or newer", None
        if not w.get("on"):
            return "off: A turns it on", False
        n = len([a for a in w.get("active") or [] if a.get("kind") != "test"])
        if n:
            return "%d alert%s in force" % (n, "" if n == 1 else "s"), True
        if not w.get("tuned"):
            return "paused: the receiver is not on a weather channel", True
        if not w.get("hearing"):
            return "on, but no sound from the receiver", True
        if w.get("station") is False:
            return "on, but no station is heard: try the antenna, or a window", True
        return "watching, no alerts", True

    def build(self):
        sub, on = self.wx_words()
        self.wx_sub = sub
        items = [{"head": True, "title": "Weather watch"},
                 {"key": "wx", "title": "Weather and emergency alerts", "sub": sub,
                  "right": "" if on is None else ("ON" if on else "OFF"), "rcolor": C["vfd"] if on else None},
                 {"head": True, "title": "Bands"}]
        for key, label, mode, n, _d in self.bands:
            items.append({"key": "band:" + key, "title": label, "sub": "%d channels  %s" % (n, str(mode).upper())})
        items += [{"head": True, "title": "More"}, {"key": "tune", "title": "Tune a frequency..."},
                  {"key": "stop", "title": "Stop the radio", "color": C["red"]}]
        self.lv.set(items)

    @staticmethod
    def shown(st):
        st = st or {}
        mode = (st.get("mode") or {}).get("mode")
        w = st.get("wx") if isinstance(st.get("wx"), dict) else {}
        wx = (w.get("have"), w.get("on"), w.get("tuned"), w.get("hearing"),
              w.get("station"), w.get("note"),
              tuple(a.get("raw") for a in w.get("active") or []), tuple(a.get("raw") for a in w.get("recent") or []))
        return mode, (st.get("data") if mode == "listen" else None), st.get("running"), wx

    def got_state(self, r):
        if isinstance(r, Exception):
            return False                            # keep what is shown; the next answer may come
        same = self.state is not None and self.shown(r) == self.shown(self.state)
        self.state = r
        self.app.hubst = r                              # the top line's alert and Home's SITREP, without waiting
        self.app.new_alerts()
        if self.bands_loaded and self.wx_words()[0] != self.wx_sub:
            self.build()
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
            if k == "wx":
                w = self.wx()
                if not w.get("have"):
                    self.app.say("THE WEATHER WATCH NEEDS SPECTRAL 0.3 OR NEWER", 3)
                elif w.get("on") and w.get("tuned"):
                    self.app.confirm("STOP THE WEATHER WATCH?", "Alerts are only heard while it is on. The receiver stays where it is.",
                                     lambda: self.do({"a": "wx_off"}, "WEATHER WATCH OFF"))
                else:               # off, or on but the receiver went elsewhere: (back) to a weather channel
                    self.do({"a": "wx_on"}, "WATCHING FOR ALERTS")
            elif k.startswith("band:"):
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
        wx = (self.lv.cur() or {}).get("key") == "wx"
        return [("d", "MOVE"), ("A", "WATCH ON / OFF" if wx else "LISTEN"), ("B", "BACK"), ("Y", "MORE")]

    def draw(self, s):
        super().draw(s)
        left = pygame.Rect(AREA.left, BODY_Y, 400, AREA.bottom - BODY_Y)
        right = pygame.Rect(left.right + 16, BODY_Y, AREA.right - left.right - 16, left.height)
        U.pane(s, left, self.focus == 0, self.accent)
        U.pane(s, right, self.focus == 1, self.accent)
        if not self.bands_loaded:
            for i, ln in enumerate(U.wrap_lines(self.app, "ASKING SPECTRAL... The receiver runs in Spectral's radio "
                                                "server; start Spectral if this stays empty.", 13, C["muted"], left.width - 32)):
                s.blit(ln, (left.left + 16, left.top + 18 + i * u(20)))
        else:
            self.lv.draw(self.app, s, left.inflate(-12, -12), self.focus == 0, row_h=48)
        st = self.state or {}
        mode = (st.get("mode") or {}).get("mode") or ("NO SPECTRAL" if self.state is None else "idle")
        d = st.get("data") if mode == "listen" else None
        x, y = right.left + 24, right.top + u(20)
        if self.focus == 0 and (self.lv.cur() or {}).get("key") == "wx":
            self.draw_wx(s, right)
        elif d:
            f = d.get("freq")
            big = self.app.txt(("%.4f" % f) if isinstance(f, (int, float)) else "--", 44, C["vfd"])
            s.blit(big, (x, y + u(10)))
            s.blit(self.app.txt("MHZ  %s" % str(d.get("mode") or "").upper(), 16, C["vfd2"], spacing=2),
                   (x + big.get_width() + 14, y + u(34)))
            name = d.get("chl") or d.get("name") or ""
            grp = (d.get("g") or {}).get("name") or d.get("blabel") or ""
            s.blit(self.app.fit(name or "-", 20, C["text"], right.width - 48), (x, y + u(76)))
            s.blit(self.app.fit(grp.upper(), 13, C["amber"], right.width - 48, spacing=2), (x, y + u(106)))
            lvl, flo = d.get("level"), d.get("floor")
            frac = 0.0 if lvl is None or flo is None else max(0.0, min(1.0, (lvl - flo) / 40.0))
            s.blit(self.app.txt("SIGNAL", 12, C["amber"], spacing=3), (x, y + u(150)))
            segs = 24
            for i in range(segs):
                c = (C["vfd"] if i < int(frac * segs) else C["ghost"]) if d.get("open") else (C["vfd2"] if i < int(frac * segs) else C["ghost"])
                pygame.draw.rect(s, c, (x + i * 22, y + u(172), 16, 18))
            info = "VOL %d%%   SQUELCH %s   %s" % (round(100 * (d.get("vol") or 0)), d.get("sql"),
                                                    "SCANNING" if d.get("scan") else ("OPEN" if d.get("open") else "QUIET"))
            s.blit(self.app.txt(info, 13, C["muted"], spacing=1), (x, y + u(206)))
            rds = d.get("rds") or {}
            if isinstance(rds, dict) and rds.get("ps"):
                s.blit(self.app.fit("RDS  %s  %s" % (rds.get("ps"), rds.get("rt") or ""), 13, C["vfd2"], right.width - 48),
                       (x, y + u(232)))
        else:
            s.blit(self.app.txt("THE RADIO IS " + str(mode).upper(), 22, C["muted"]), (x, y + u(10)))
            running = st.get("running") or []
            if running:
                s.blit(self.app.fit("IN USE BY: " + ", ".join(str(r) for r in running)[:80], 13, C["amber"], right.width - 48),
                       (x, y + u(50)))
            for i, ln in enumerate(U.wrap_lines(self.app, "Choose a band on the left and press A. Then Left and Right step "
                                                "through its channels, Up and Down change the volume, and A starts or stops the scan.",
                                                14, C["muted"], right.width - 48)):
                s.blit(ln, (x, y + u(90) + i * u(22)))


    def draw_wx(self, s, right):
        """The weather watch: what it is doing, the alerts in force, and the ones it heard before."""
        app, w = self.app, self.wx()
        x, y, wd = right.left + 24, right.top + u(20), right.width - 48
        sub, on = self.wx_words()
        s.blit(app.txt("WEATHER WATCH", 13, C["amber"], spacing=3), (x, y))
        s.blit(app.fit(sub.upper(), 20, C["vfd"] if on else C["muted"], wd), (x, y + u(22)))
        y += u(62)
        if on and w.get("note"):
            s.blit(app.fit(str(w["note"]).upper(), 12, C["muted"], wd, spacing=1), (x, y - 8))
            y += u(18)

        def when(t):
            return time.strftime("%H:%M" if app.clock24 else "%I:%M %p", time.localtime(t or 0)).lstrip("0")

        def where(a):
            n = len(a.get("areas") or [])
            return "%d %s IN %s" % (n, "COUNTY" if n == 1 else "COUNTIES", ", ".join(a.get("states") or []) or "?")
        now = time.time()
        active = [a for a in w.get("active") or [] if (a.get("expires") or 0) > now]
        for a in active[:3]:
            col = C["muted"] if a.get("kind") == "test" else C["red"] if a.get("kind") == "warning" else C["amber"]
            r = pygame.Rect(x, y, wd, 74)
            pygame.draw.rect(s, C["glass2"], r, border_radius=6)
            pygame.draw.rect(s, col, r, 1, border_radius=6)
            pygame.draw.rect(s, col, (r.left, r.top + 8, 4, r.height - 16))
            s.blit(app.fit(str(a.get("event_name") or "").upper(), 20, col, wd - 200), (r.left + 16, r.top + 10))
            t = app.txt("UNTIL " + when(a.get("expires")), 14, C["text"], spacing=1)
            s.blit(t, (r.right - 14 - t.get_width(), r.top + 14))
            line = "%s   FROM %s   STATION %s%s" % (where(a), str(a.get("org_name") or "").upper(), a.get("station") or "?",
                                                 "   HEARD ONCE" if a.get("conf") == "once" else "")
            s.blit(app.fit(line, 12, C["muted"], wd - 32, spacing=1), (r.left + 16, r.top + 46))
            y += u(84)
        if not active:
            for i, ln in enumerate(U.wrap_lines(app, "While the watch is on, the receiver stays on a NOAA weather channel and "
                                                "Openseason reads the alert bursts in its sound: warnings, watches and the "
                                                "weekly test. An alert shows on Home, on every screen's top line and as a "
                                                "desktop notice. Tune the receiver elsewhere and the watch waits.",
                                                14, C["muted"], wd)):
                s.blit(ln, (x, y + i * u(22)))
            y += u(110)
        old = [a for a in w.get("recent") or [] if (a.get("expires") or 0) <= now][:5]
        if old and y < right.bottom - 60:
            s.blit(app.txt("HEARD BEFORE", 12, C["amber"], spacing=3), (x, y + 6))
            y += u(30)
            for a in old:
                if y > right.bottom - 30:
                    break
                day = time.strftime("%d %b", time.localtime(a.get("issued") or 0)).lstrip("0").upper()
                s.blit(app.fit("%s  %s   %s   %s" % (day, when(a.get("issued")), str(a.get("event_name") or "").upper(), where(a)),
                               13, C["muted"], wd, spacing=1), (x, y))
                y += u(24)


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
            s.blit(self.app.txt("%.5f  %.5f" % (fx.lat, fx.lon), 16, C["vfd2"], bold=False), (x, y + u(48)))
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
        yy = y + u(86)
        for k, v in rows:
            s.blit(self.app.txt(k, 12, C["amber"], spacing=3), (x, yy))
            s.blit(self.app.txt(v, 15, C["text"]), (x + 170, yy - 2))
            yy += u(30)
        # the sun and the moon
        yy += u(10)
        now = time.time()
        if ok:
            st = sun_times(fx.lat, fx.lon, datetime.datetime.now(datetime.timezone.utc).date())
            if st:
                rise, sset = (t.astimezone().strftime("%I:%M %p" if not self.app.clock24 else "%H:%M").lstrip("0") for t in st)
                s.blit(self.app.txt("SUNRISE", 12, C["amber"], spacing=3), (x, yy))
                s.blit(self.app.txt(rise, 15, C["text"]), (x + 170, yy - 2))
                s.blit(self.app.txt("SUNSET", 12, C["amber"], spacing=3), (x, yy + u(30)))
                s.blit(self.app.txt(sset, 15, C["text"]), (x + 170, yy + u(28)))
                yy += u(60)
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
        self.lv.draw(self.app, s, (right.left + 8, right.top + u(40), right.width - 16, right.height - u(40) - 10), True, row_h=44,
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
            self.app.sense_view = (time.time(), v)
            self.app.pokes.add("hub")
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
            s.blit(self.app.txt(txt, 16, C["amber"]), (x, y + u(130)))
        # kinds, by the radar's own short words (a maker or a class, never a name or an address)
        s.blit(self.app.txt("WHAT KIND", 13, C["amber"], spacing=3), (x, y + u(172)))
        top = v["kinds"]
        colw = (body.width - 48) // 2
        for i, (w, n) in enumerate(top):
            cx, cy = x + (i % 2) * colw, y + u(200) + (i // 2) * u(30)
            s.blit(self.app.fit(w, 15, C["text"], colw - 90, bold=False), (cx, cy))
            t = self.app.txt(str(n), 15, C["vfd"])
            s.blit(t, (cx + colw - 40 - t.get_width(), cy))
        s.blit(self.app.txt("LISTEN ONLY. NOTHING IS SAVED. A MATCH IS A HINT, NOT PROOF.", 12, C["muted"], spacing=1),
               (x, body.bottom - 30))


# --------------------------------------------------------------------------- the Kali card (Secure in the code)
class Secure(Screen):
    name, sub, accent = "Kali", "Every Kali tool, in Kali's own order. Use them on systems you own or may test.", C["red"]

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
        self.fill_groups()                 # (again when a terminal is left: its row appears)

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
            here = self.app.term_ok() and t.terminal
            where = "Here, in Openseason's terminal: " if here else "In a terminal window: " if t.terminal else "In its own window: "
            for k, se in enumerate(self.app.terms):
                if se.tool == t.id:
                    items.append({"key": "back%d" % k, "title": "Back to its terminal", "sess": se, "color": GREEN,
                                  "sub": ("running since " if se.alive() else "ended; opened at ") +
                                  time.strftime("%H:%M", time.localtime(se.started))})
            if t.installer:
                items.append({"key": "open", "title": "Install it with Kali's installer", "sub": where + t.cmd,
                              "color": C["amber"]})
            else:
                items.append({"key": "open", "title": "Open it as root (asks for your password)" if t.root else "Open it",
                              "sub": where + t.cmd, "color": C["amber"]})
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
                tool = (self.tools.cur() or {}).get("tool")
                if self.app.open_term(tool.name if tool else "Terminal", K.shell_argv(), typed=full, tool=tool.id if tool else None):
                    self.app.say("TYPED, NOT RUN: CHECK IT, THEN PRESS ENTER", 3.5)
                else:
                    ok = K.type_command(full, self.app.rundir(), self.app.child_env())
                    self.app.say("TYPED IN A TERMINAL: CHECK IT, THEN PRESS ENTER" if ok else "NO TERMINAL FOUND", 3.5)
                self.app.log("kali: preset typed for %s" % cmd.split()[0 if cmd.split()[0] != "sudo" else 1])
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
            if cur.get("sess"):
                self.app.show_term(cur["sess"])
            elif cur["key"] == "open":
                if not (t.terminal and self.app.open_term(t.name, K.tool_argv(t, self.app.rundir()), tool=t.id)):
                    ok = K.open_tool(t, self.app.rundir(), self.app.child_env())
                    self.app.say(("OPENING %s" % t.name.upper())[:50] if ok else "NO TERMINAL FOUND", 2)
                self.app.log("kali: opened %s" % t.id)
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
        for se in self.app.terms:
            out.append(("Terminal: %s (%s)" % (se.title, "running" if se.alive() else "ended"),
                        (lambda se=se: self.app.show_term(se)), GREEN if se.alive() else C["muted"]))
        if self.app.term_ok():
            out.append(("A plain terminal here", lambda: self.app.open_term("Terminal", K.shell_argv())))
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
            for i, ln in enumerate(U.wrap_lines(self.app, "No Kali menu on this system. Openseason reads the tools from "
                                                "Kali's own menu (the kali-menu package).", 13, C["muted"], r0.width - 32)):
                s.blit(ln, (r0.left + 16, r0.top + 16 + i * u(20)))
            return
        self.groups.draw(self.app, s, r0.inflate(-10, -10), self.focus == 0, row_h=40)
        self.tools.draw(self.app, s, r1.inflate(-10, -10), self.focus == 1, row_h=48)
        t = (self.tools.cur() or {}).get("tool")
        if t:
            x, y = r2.left + 16, r2.top + 14
            s.blit(self.app.fit(t.name, 20, C["text"], r2.width - 32), (x, y))
            lines = U.wrap_lines(self.app, t.desc or "No manual page summary.", 13, C["muted"], r2.width - 32, maxlines=3)
            for i, ln in enumerate(lines):
                s.blit(ln, (x, y + u(32) + i * u(18)))
            top = y + u(40) + len(lines) * u(18)
            self.detail.draw(self.app, s, (r2.left + 6, top, r2.width - 12, r2.bottom - top - 8), self.focus == 2, row_h=48)


# --------------------------------------------------------------------------- Openseason's own terminal (from the Kali card)
class Terminal(Screen):
    """A program in Openseason's own terminal. The keyboard is the program's; the keypad's A is Enter, B leaves (the
    program runs on) and Y has the rest. Nothing typed or shown here is ever written down."""
    accent = C["red"]
    wants = frozenset({"term"})

    def __init__(self, app, sess):
        super().__init__(app)
        self.sess = sess
        self.name = sess.title
        self.sub = "In Openseason's terminal. Check a typed command before you press Enter."

    @staticmethod
    def box():
        return pygame.Rect(AREA.left, BODY_Y, AREA.width, AREA.bottom - BODY_Y)

    def enter(self):
        self.sess.resize(*T.grid(self.box()))

    def close(self):
        self.app.end_term(self.sess)
        self.app.pop()

    def raw_event(self, e):
        """The keyboard goes to the program. True: this event is spent."""
        se = self.sess
        if e.type == pygame.TEXTINPUT:
            return True                               # its letters came as key presses already
        if e.type == pygame.MOUSEWHEEL and e.y:
            se.scroll(-1 if e.y > 0 else 1)
            return True
        if e.type != pygame.KEYDOWN:
            return False
        if e.key in (pygame.K_LSHIFT, pygame.K_RSHIFT, pygame.K_LCTRL, pygame.K_RCTRL, pygame.K_LALT, pygame.K_RALT,
                     pygame.K_LSUPER, pygame.K_RSUPER, pygame.K_CAPSLOCK, pygame.K_NUMLOCK):
            return True
        if self.app.held("the terminal"):
            return True
        shift = e.mod & pygame.KMOD_SHIFT
        if shift and e.key == pygame.K_ESCAPE:        # a way out for a deck with no keypad
            self.app.pop()
            return True
        if shift and e.key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            se.scroll(-1 if e.key == pygame.K_PAGEUP else 1)
            return True
        if not se.alive():
            if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE):
                self.close()
            return True
        data = T.key_bytes(e, se.app_cursor())
        if data:
            if se.scrolled():
                se.bottom()
            se.send(data)
        return True

    def key(self, act):                               # the keypad's own keys (the keyboard never gets here)
        se = self.sess
        if act == "a":
            if self.app.held("the terminal"):
                return True
            if se.alive():
                se.bottom()
                se.send(b"\r")
            else:
                self.close()
            return True
        if act == "b" and not se.alive():
            self.close()
            return True
        return act not in ("b", "y")                  # B leaves it running; Y opens the list below

    def actions(self):
        se = self.sess
        out = [("Scroll back a page", lambda: se.scroll(-1)), ("Scroll forward a page", lambda: se.scroll(1))]
        if se.alive():
            out.append(("Send Ctrl+C (stop what is running)", lambda: None if self.app.held("the terminal") else se.send(b"\x03")))
            out.append(("End this terminal...", lambda: self.app.confirm(
                "End %s?" % se.title, "Whatever runs in this terminal is stopped, as when a terminal window is closed.",
                self.close), C["red"]))
        else:
            out.append(("Close it", self.close))
        return out

    def hints(self):
        if not self.sess.alive():
            return [("A", "CLOSE"), ("Y", "MORE")]
        return [("A", "ENTER"), ("B", "LEAVE IT RUNNING"), ("Y", "MORE")]

    def about(self):
        return "The keyboard types here. Shift+PgUp scrolls back. Nothing here is written down."

    def draw(self, s):
        super().draw(s)
        r = self.box()
        U.pane(s, r, True, self.accent)
        clip = s.get_clip()
        s.set_clip(r.inflate(-4, -4))
        T.draw(s, r, self.sess)
        s.set_clip(clip)
        se = self.sess
        tag = ("ENDED%s: A CLOSES" % ("" if se.ended in (0, None) else " (STATUS %d)" % se.ended)) if not se.alive() else \
            "SCROLLED BACK" if se.scrolled() else ""
        if tag:
            t = self.app.txt(tag, 12, C["amber"], spacing=2)
            bx = t.get_rect(topright=(r.right - 14, r.top + 10)).inflate(16, 8)
            pygame.draw.rect(s, (8, 16, 26), bx, border_radius=6)
            pygame.draw.rect(s, C["amber2"], bx, 1, border_radius=6)
            s.blit(t, t.get_rect(center=bx.center))


# --------------------------------------------------------------------------- the reader (from Know)
def wrap_text(text, size, bold, width):
    """Text wrapped to a width, as strings (the reader draws only the lines on the screen)."""
    f, out = L.font(size, bold, sans=True), []
    cur = ""
    for w in text.split(" "):
        trial = (cur + " " + w) if cur else w
        if f.size(trial)[0] <= width:
            cur = trial
            continue
        if cur:
            out.append(cur)
        while f.size(w)[0] > width and len(w) > 1:
            k = len(w)
            while k > 1 and f.size(w[:k])[0] > width:
                k -= 1
            out.append(w[:k])
            w = w[k:]
        cur = w
    out.append(cur)
    return out


class Reader(Screen):
    """A book or a document, read here. PDF: pages as pictures (Up and Down scroll and turn the page, Left and Right
    turn it, A changes the zoom). EPUB and text: flowing text (Left and Right turn the page, A the text size)."""
    accent = BLUE
    SIZES = (13, 15, 18)
    ZOOMS = ("fit width", "whole page", "close up")

    def __init__(self, app, title, path, kind, key, zim=None):
        super().__init__(app)
        self.name, self.path, self.kind, self.bkey, self.zim = title[:40], path, kind, key, zim
        self.sub = ""
        self.ready, self.error = False, None
        self.keep = bool(app.set.get("reader_remember", True))
        self.place = (RD.places(app.paths.state).get(key) or {}) if self.keep else {}
        self.saved_at = 0.0
        # a PDF's pages
        self.pages, self.pw, self.ph = 0, 612.0, 792.0
        self.page, self.zoom, self.x, self.y = 1, 0, 0, 0
        self.dark = bool(self.place.get("dark"))
        self.pics, self.asked = {}, set()
        self.to_bottom = False
        # a text's chapters
        self.chapters, self.ch, self.top, self.size = [], 0, 0, 1
        self.lines, self.lines_for = [], None
        app.bg(self.load, self.loaded)

    @staticmethod
    def box():
        return pygame.Rect(AREA.left, BODY_Y, AREA.width, AREA.bottom - BODY_Y)

    def inner(self):
        return self.box().inflate(-20, -16)

    # -- opening
    def load(self):
        if self.kind == "PDF":
            if not RD.have_pdf():
                raise ValueError("PDF pages need poppler-utils (pdftoppm)")
            return RD.pdf_info(self.path)
        return RD.epub(self.path) if self.kind == "EPUB" else RD.text_file(self.path)

    def loaded(self, r):
        if isinstance(r, Exception):
            self.error = str(r)[:90] or "it could not be opened"
            return
        if self.kind == "PDF":
            self.pages, self.pw, self.ph = r
            self.page = max(1, min(self.pages, int(self.place.get("p") or 1)))
            self.zoom = max(0, min(2, int(self.place.get("z") or 0)))
        else:
            title, self.chapters = r
            if title and self.name in ("", os.path.splitext(os.path.basename(self.path))[0].replace("_", " ")):
                self.name = title
            self.ch = max(0, min(len(self.chapters) - 1, int(self.place.get("ch") or 0)))
            self.size = max(0, min(len(self.SIZES) - 1, int(self.place.get("s", 1))))
            self.build()
            self.top = int(float(self.place.get("f") or 0) * len(self.lines))
        self.ready = True

    def leave(self):
        self.remember(True)

    def remember(self, now=False):
        if not (self.keep and self.ready) or (not now and time.time() - self.saved_at < 5):
            return
        self.saved_at = time.time()
        if self.kind == "PDF":
            place = {"p": self.page, "n": self.pages, "z": self.zoom, "dark": self.dark}
        else:
            place = {"ch": self.ch, "n": len(self.chapters), "f": round(self.top / max(1, len(self.lines)), 4), "s": self.size}
        RD.save_place(self.app.paths.state, self.bkey, place, S.write_private)

    # -- a PDF
    def width(self):
        r = self.inner()
        if self.zoom == 1:
            return int(min(r.width, r.height * self.pw / self.ph))
        return int(r.width * (1.6 if self.zoom == 2 else 1.0))

    def pic(self, page):
        """The page's picture when it is here; asked for otherwise (one page ahead too)."""
        k = (page, self.width(), self.dark)
        if k in self.pics:
            return self.pics[k]
        if k not in self.asked and 1 <= page <= self.pages:
            self.asked.add(k)
            path, w, dark = self.path, k[1], self.dark

            def done(r, k=k):
                self.asked.discard(k)
                if isinstance(r, Exception):
                    self.pics[k] = None
                    self.app.say(("PAGE %d: %s" % (k[0], r)).upper()[:70], 3)
                    return
                try:
                    surf = pygame.image.load(r).convert()
                except pygame.error:
                    self.pics[k] = None
                    return
                if dark:                              # a dark page: the paper black, the ink light
                    inv = pygame.Surface(surf.get_size(), 0, 32)
                    inv.fill((236, 236, 226))
                    inv.blit(surf, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
                    surf = inv.convert()
                if len(self.pics) > 5:
                    for old in sorted(self.pics, key=lambda q: abs(q[0] - self.page))[4:]:
                        self.pics.pop(old, None)
                self.pics[k] = surf
            self.app.bg(lambda: RD.pdf_page(path, page, w), done)
        return None

    def turn(self, d, bottom=False):
        n = max(1, min(self.pages, self.page + d))
        if n == self.page:
            return False
        self.page, self.x, self.y, self.to_bottom = n, 0, 0, bottom
        self.remember()
        return True

    def goto(self, text):
        try:
            n = int(text.strip())
        except ValueError:
            return
        if self.kind == "PDF":
            self.page, self.x, self.y = max(1, min(self.pages, n)), 0, 0
        self.remember(True)

    # -- a text
    def build(self):
        """The chapter in view as lines: (words, style) with style 0 text, 1 a heading, None a gap."""
        size = self.SIZES[self.size]
        w = self.inner().width - 24
        out = []
        for p in self.chapters[self.ch][1]:
            if p.startswith("#"):
                out += [(ln, 1) for ln in wrap_text(p[1:], size + 3, True, w)]
            else:
                out += [(ln, 0) for ln in wrap_text(p, size, False, w)]
            out.append(("", None))
        self.lines, self.lines_for = out, (self.ch, self.size)

    def line_h(self):
        return L.font(self.SIZES[self.size] + 3, True, sans=True).get_linesize() + 2

    def rows(self):
        return max(3, (self.inner().height - 8) // self.line_h())

    def move_text(self, d):
        rows = self.rows()
        if d > 0:
            if self.top + rows >= len(self.lines):
                if self.ch + 1 < len(self.chapters):
                    self.ch, self.top = self.ch + 1, 0
                    self.build()
            else:
                self.top = min(self.top + d, max(0, len(self.lines) - 2))
        else:
            if self.top <= 0:
                if self.ch > 0:
                    self.ch -= 1
                    self.build()
                    self.top = max(0, len(self.lines) - rows)
            else:
                self.top = max(0, self.top + d)
        self.remember()

    def chapter(self, i):
        self.ch, self.top = i, 0
        self.build()
        self.remember(True)

    def resize(self, d):
        f = self.top / max(1, len(self.lines))
        self.size = max(0, min(len(self.SIZES) - 1, self.size + d))
        self.build()
        self.top = int(f * len(self.lines))
        self.remember(True)

    # -- keys
    def key(self, act):
        if not self.ready:
            return act not in ("b",)
        if self.kind == "PDF":
            r = self.inner()
            surf = self.pics.get((self.page, self.width(), self.dark))
            h = surf.get_height() if surf else r.height
            if act == "down":
                if self.y + r.height >= h - 4:
                    self.turn(1)
                else:
                    self.y = min(max(0, h - r.height), self.y + int(r.height * 0.8))
            elif act == "up":
                if self.y <= 0:
                    self.turn(-1, bottom=True)
                else:
                    self.y = max(0, self.y - int(r.height * 0.8))
            elif act in ("left", "right"):
                d = 1 if act == "right" else -1
                if self.zoom == 2 and surf:
                    nx = max(0, min(surf.get_width() - r.width, self.x + d * r.width // 3))
                    if nx != self.x:
                        self.x = nx
                    else:
                        self.turn(d)
                else:
                    self.turn(d)
            elif act == "a":
                self.zoom, self.x, self.y = (self.zoom + 1) % 3, 0, 0
                self.remember(True)
            else:
                return False
            return True
        if act in ("right", "left"):
            self.move_text((self.rows() - 1) * (1 if act == "right" else -1))
        elif act in ("down", "up"):
            self.move_text(3 if act == "down" else -3)
        elif act == "a":
            self.resize(1 if self.size + 1 < len(self.SIZES) else -(len(self.SIZES) - 1))
        else:
            return False
        return True

    def actions(self):
        out = []
        if not self.ready:
            return out
        if self.kind == "PDF":
            out.append(("Go to a page... (1 to %d)" % self.pages,
                        lambda: self.app.keyboard("Page (1 to %d)" % self.pages, "", self.goto, maxlen=6)))
            out.append(("Light page" if self.dark else "Dark page (for the night)", self.flip_dark))
        else:
            out.append(("Contents...", lambda: self.app.choose("Contents", [
                (("%d  %s" % (i + 1, t))[:70], (lambda i=i: self.chapter(i))) for i, (t, _p) in enumerate(self.chapters)],
                default=self.ch)))
            if self.size + 1 < len(self.SIZES):
                out.append(("Larger text", lambda: self.resize(1)))
            if self.size > 0:
                out.append(("Smaller text", lambda: self.resize(-1)))
        if self.zim:
            out.append(("Open it in the browser instead", lambda: self.app.stack[-2].open_in_browser(*self.zim)
                        if len(self.app.stack) > 1 and hasattr(self.app.stack[-2], "open_in_browser") else None))
        if self.keep:
            out.append(("Forget my place in every book", self.forget))
        return out

    def flip_dark(self):
        self.dark = not self.dark
        self.remember(True)

    def forget(self):
        RD.forget_places(self.app.paths.state)
        self.keep = False
        self.app.say("FORGOTTEN: NO PLACE IS KEPT FOR ANY BOOK NOW", 3)

    def hints(self):
        if self.kind == "PDF":
            return [("d", "SCROLL / PAGE"), ("A", "ZOOM"), ("B", "BACK"), ("Y", "MORE")]
        return [("d", "PAGE"), ("A", "TEXT SIZE"), ("B", "BACK"), ("Y", "MORE")]

    def about(self):
        if self.error:
            return "It could not be opened."
        if not self.ready:
            return "Opening..."
        if self.kind == "PDF":
            return "Page %d of %d   %s%s" % (self.page, self.pages, self.ZOOMS[self.zoom], "   dark" if self.dark else "")
        done = (self.ch + min(1.0, (self.top + self.rows()) / max(1, len(self.lines)))) / max(1, len(self.chapters))
        return "%s   part %d of %d   %d%%" % (self.chapters[self.ch][0][:40], self.ch + 1, len(self.chapters), round(100 * done))

    def draw(self, s):
        super().draw(s)
        box = self.box()
        U.pane(s, box, True, self.accent)
        r = self.inner()
        if self.error or not self.ready:
            msg = ("COULD NOT OPEN IT: " + self.error.upper()) if self.error else "OPENING..."
            for i, ln in enumerate(U.wrap_lines(self.app, msg, 14, C["amber"] if self.error else C["muted"], r.width - 20)):
                s.blit(ln, (r.left + 10, r.top + 10 + i * u(22)))
            return
        clip = s.get_clip()
        s.set_clip(r)
        if self.kind == "PDF":
            surf = self.pic(self.page)
            if surf is None:
                waiting = (self.page, self.width(), self.dark) in self.asked
                t = self.app.txt(("DRAWING PAGE %d..." % self.page) if waiting else "THIS PAGE COULD NOT BE DRAWN", 14,
                                 C["muted"], spacing=2)
                s.blit(t, t.get_rect(center=r.center))
            else:
                if self.to_bottom:
                    self.y, self.to_bottom = max(0, surf.get_height() - r.height), False
                self.y = max(0, min(self.y, max(0, surf.get_height() - r.height)))
                ox = r.left + max(0, (r.width - surf.get_width()) // 2) - self.x
                oy = r.top + (max(0, (r.height - surf.get_height()) // 2) if surf.get_height() < r.height else -self.y)
                s.blit(surf, (ox, oy))
                self.pic(self.page + 1)                 # the next page is drawn while this one is read
                if surf.get_height() > r.height:        # where on the page: a thin bar at the right
                    bh = max(16, r.height * r.height // surf.get_height())
                    by = r.top + (r.height - bh) * self.y // max(1, surf.get_height() - r.height)
                    pygame.draw.rect(s, C["vfd2"], (r.right - 4, by, 3, bh))
        else:
            size, lh = self.SIZES[self.size], self.line_h()
            self.top = max(0, min(self.top, max(0, len(self.lines) - 2)))
            y = r.top + 4
            for words, style in self.lines[self.top:self.top + self.rows()]:
                if style is not None and words:
                    s.blit(L.font(size + 3 if style else size, bool(style), sans=True).render(
                        words, True, C["amber"] if style else (222, 234, 236)), (r.left + 12, y))
                y += lh
        s.set_clip(clip)


# --------------------------------------------------------------------------- Know
class Know(Screen):
    name, sub, accent = "Know", "An offline library: books and documents you can read with no internet", BLUE

    def __init__(self, app):
        super().__init__(app)
        self.lv = U.ListView()
        self.res = U.ListView()
        self.article = None          # (title, text, book, entry path)
        self.scroll = 0
        self.zims = []
        self.libzim = None
        self.titles = {}             # book -> (its own title, articles), read in the background
        self.docs = {}               # a documents book -> its documents, read in the background
        self.loose = []              # loose books in the library folders (PDF, EPUB, text)

    def dirs(self):
        return LB.dirs()

    def enter(self):
        self.zims = LB.books()
        self.libzim = LB.have_reader()
        self.loose = RD.files(LB.dirs()[:2] + [os.path.join(os.path.expanduser("~"), "Books")])
        self.fill()
        n = len(self.zims) + len(self.loose)
        self.app.know_line = ("%d BOOK%s" % (n, "" if n == 1 else "S")) if n else "SET UP"
        if self.libzim and any(p not in self.titles for p in self.zims):
            self.app.bg(lambda zs=tuple(self.zims): self.read_titles(zs), self.got_titles)

    @staticmethod
    def read_titles(zs):
        out = {}
        for p in zs:
            try:
                out[p] = LB.info(p)
                if out[p][1] <= 2:                   # a library of documents: what is in it
                    out[p] = out[p] + (RD.zim_documents(p),)
            except Exception:  # noqa: BLE001 - a damaged book keeps its file name
                out[p] = None
        return out

    def got_titles(self, r):
        if isinstance(r, dict):
            for p, t in r.items():
                if t:
                    self.titles[p] = t[:2]
                    if len(t) > 2:
                        self.docs[p] = t[2]
            self.fill()

    def documents(self, p):
        """A library of documents (Kiwix's survival guides): one page that lists PDFs, nothing to search by title.
        It opens in the browser, where the documents are."""
        t = self.titles.get(p)
        return bool(t) and t[1] <= 2 and (bool(self.docs.get(p)) or LB.have_server())

    def fill(self):
        items = []
        for p in self.zims:
            t = self.titles.get(p)
            try:
                size = LB.size_text(os.path.getsize(p))
            except OSError:
                size = ""
            nd = len(self.docs.get(p) or [])
            what = ("%d DOCUMENT%s" % (nd, "" if nd == 1 else "S")) if nd else "DOCUMENTS, IN THE BROWSER" if self.documents(p) \
                else ("%s ARTICLES" % format(t[1], ",")) if t else ""
            items.append({"key": p, "title": t[0] if t else os.path.basename(p)[:-4].replace("_", " "),
                          "sub": (what + "  " if what else "") + size})
        if self.loose:
            places = RD.places(self.app.paths.state) if self.app.set.get("reader_remember", True) else {}
            if items:
                items.append({"head": True, "title": "Books and documents"})
            for path, title, k, size in self.loose:
                items.append({"key": "file:" + path, "title": title, "file": (path, title, k),
                              "sub": "%s  %s%s" % (k, LB.size_text(size), self.place_words(places.get(RD.book_key(path))))})
        self.lv.set(items)

    @staticmethod
    def place_words(pl):
        if not pl:
            return ""
        if pl.get("p"):
            return "   PAGE %d OF %d" % (pl["p"], pl.get("n") or 0)
        if pl.get("n"):
            return "   PART %d OF %d" % (int(pl.get("ch") or 0) + 1, pl["n"])
        return ""

    def list_documents(self, p):
        """A documents book: its documents on the right, each opened in the reader."""
        places = RD.places(self.app.paths.state) if self.app.set.get("reader_remember", True) else {}
        self.res.set([{"key": ep, "title": title, "right": k, "rcolor": C["amber"], "path": p, "kind": k,
                       "sub": (by + self.place_words(places.get(RD.book_key(p, ep)))).strip() or LB.size_text(size)}
                      for ep, title, by, k, size in self.docs.get(p) or []], keep="")
        self.res.sel = 0
        self.focus = 1

    def read_file(self, path, title, kind, zim=None):
        """Open a book or a document in the reader."""
        if kind == "PDF" and not RD.have_pdf():
            self.app.say("PDF PAGES NEED POPPLER-UTILS (PDFTOPPM)", 3)
            return False
        self.app.push(Reader(self.app, title, path, kind, RD.book_key(*(zim or (path,))), zim=zim))
        return True

    def read_entry(self, book, entry, title, kind):
        """A document inside a Kiwix book: copied out to the cache, then read."""
        def done(r):
            if isinstance(r, Exception):
                self.app.say("COULD NOT TAKE THAT DOCUMENT OUT OF ITS BOOK", 3)
            else:
                self.read_file(r, title, kind, zim=(book, entry))
        self.app.say("OPENING...", 1.2)
        self.app.bg(lambda: RD.zim_extract(book, entry), done)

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
        if c.get("kind") in ("PDF", "EPUB") and (c["kind"] != "PDF" or RD.have_pdf()):
            self.read_entry(c["path"], c["key"], c["title"], c["kind"])
            return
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
            if self.focus == 0 and self.lv.cur() and self.lv.cur().get("file"):
                self.read_file(*self.lv.cur()["file"])
            elif self.focus == 0 and self.lv.cur() and self.libzim:
                p, title = self.lv.cur()["key"], self.lv.cur()["title"]
                if self.docs.get(p):
                    self.list_documents(p)
                elif self.documents(p):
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
        c = self.res.cur() if self.focus == 1 else None
        if c and c.get("kind") and LB.have_server():
            out.append(("Open it in the browser instead", lambda c=c: self.open_in_browser(c["path"], c["key"])))
        cur = self.lv.cur() if self.focus == 0 else None
        if cur and cur.get("file"):
            cur = None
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
        opens = bool(cur) and (bool(cur.get("file")) or self.documents(cur["key"]))
        return [("d", "MOVE"), ("A", "OPEN" if opens else "SEARCH"), ("B", "BACK"), ("Y", "MORE")]

    def about(self):
        c = self.res.cur() if self.focus == 1 else None
        if c and c.get("kind") in ("PDF", "EPUB") and (c["kind"] != "PDF" or RD.have_pdf()):
            return "A document: A reads it here, Y has the browser"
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
                s.blit(ln, (body.left + 24, body.top + u(52) + i * u(21)))
            return
        left = pygame.Rect(AREA.left, BODY_Y, 460, body.height)
        right = pygame.Rect(left.right + 16, BODY_Y, AREA.right - left.right - 16, body.height)
        U.pane(s, left, self.focus == 0, self.accent)
        U.pane(s, right, self.focus == 1, self.accent)
        if (not self.zims and not self.loose) or (self.zims and not self.libzim):
            msg = ("No books yet. " if not self.zims else "") + ("The reader needs python3-libzim (in Kali's repository). "
                                                                   if not self.libzim else "")
            msg += ("Books are .zim files - Wikipedia, medical, repair guides and many more from the Kiwix library - "
                    "and your own PDF, EPUB and text files, kept in ~/Library or ~/.local/share/openseason/library.")
            for i, ln in enumerate(U.wrap_lines(self.app, msg, 14, C["muted"], left.width - 32)):
                s.blit(ln, (left.left + 16, left.top + 16 + i * u(21)))
            if self.zims:
                self.lv.draw(self.app, s, (left.left + 6, left.top + u(180), left.width - 12, left.height - u(180) - 6), False)
            return
        self.lv.draw(self.app, s, left.inflate(-12, -12), self.focus == 0, row_h=48)
        self.res.draw(self.app, s, right.inflate(-12, -12), self.focus == 1,
                      row_h=46 if any(it.get("sub") for it in self.res.items) else 40, empty="A ON A BOOK OPENS OR SEARCHES IT")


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
        if self.app.held("the radios' power"):
            return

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
                    self.app.say("NEEDS OPENSEASON'S POWER HELPER", 2.5)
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
        s.blit(self.app.txt(st or "NO BATTERY FOUND", 16, C["text"], spacing=2), (x + 190, y + u(12)))
        if d.get("bat_hours"):
            s.blit(self.app.txt("ABOUT %s LEFT" % fmt_hm(d["bat_hours"]), 16, C["amber"], spacing=1), (x + 190, y + u(40)))
        rows = []
        if d.get("power_w") is not None:
            rows.append(("DRAWING", "%.1f W" % d["power_w"]))
        if d.get("temp") is not None:
            rows.append(("CPU", "%d C  LOAD %d%%" % (round(d["temp"]), round(d.get("cpu") or 0))))
        if d.get("disk_free_gb") is not None:
            rows.append(("STORAGE", "%d GB FREE" % round(d["disk_free_gb"])))
        if d.get("uptime"):
            rows.append(("UP", fmt_hm(d["uptime"] / 3600.0)))
        yy = y + u(100)
        for k, v in rows:
            s.blit(self.app.txt(k, 12, C["amber"], spacing=3), (x, yy))
            s.blit(self.app.txt(v, 16, C["text"]), (x + 170, yy - 2))
            yy += u(32)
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
    """Everything you can start, as a page of tiles rather than a list: what you opened last, then your Favorites,
    then the rest of the menu. An app that is already open is marked, and A switches to it instead of starting a
    second copy. Y searches."""

    name, accent = "Apps", C["vfd"]
    sub = "What you opened last, your Favorites, then the whole menu. Kali's tools are in Kali."
    wants = frozenset({"wins"})
    COLS, TW, TH, TGAP = 5, 233, 150, 16

    def __init__(self, app):
        super().__init__(app)
        self.all = None                    # everything in the menu, read in the background
        self.rows, self.flat = [], []
        self.sel, self.scroll = 0, 0
        self.find = ""                     # what is being searched for, if anything
        self.running = {}

    def enter(self):
        self.look()
        self.app.bg(self.read, self.got)

    def tick(self, now):
        self.look()

    def look(self):
        """Which apps have a window open, so a tile can say so and A can switch to it."""
        was = set(self.running)
        self.running = {}
        for w in (self.app.wins.open() if self.app.wins else []):
            if w.entry and w.entry.id not in self.running:
                self.running[w.entry.id] = w
        if set(self.running) != was:
            self.app.pokes.add("wins")

    # ------------------------------------------------------------------ what there is
    def read(self):
        fav = {e.id for e in self.app.apps}
        out, seen = [], set()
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
        self.all = [] if isinstance(r, Exception) else r
        self.lay()

    def groups(self):
        """The page in order: what you opened last, your Favorites, then everything else."""
        fav = list(self.app.apps)
        rest = list(self.all or [])
        if self.find:
            q = self.find.lower()
            hit = [e for e in fav + rest if q in e.name.lower() or q in (e.comment or "").lower() or q in e.id.lower()]
            return [("FOUND  '%s'" % self.find.upper(), hit)] if hit else [("NOTHING MATCHES '%s'" % self.find.upper(), [])]
        by_id = {e.id: e for e in fav + rest}
        recent = [by_id[i] for i in self.app.recent.get("apps", []) if i in by_id][:self.COLS]
        out = []
        if recent:
            out.append(("RECENT", recent))
        out.append(("FAVORITES", fav))
        if rest:
            out.append(("EVERYTHING ELSE", rest))
        return out

    def lay(self):
        """The page as rows: a heading, then its tiles, so many to a row."""
        self.rows, self.flat = [], []
        for title, entries in self.groups():
            self.rows.append(("head", title, 0))
            for i in range(0, len(entries), self.COLS):
                self.rows.append(("tiles", entries[i:i + self.COLS], len(self.flat)))
                self.flat.extend(entries[i:i + self.COLS])
        self.sel = max(0, min(self.sel, len(self.flat) - 1))
        self.app.pokes.add("wins")

    def row_of(self, i):
        for n, (kind, payload, first) in enumerate(self.rows):
            if kind == "tiles" and first <= i < first + len(payload):
                return n
        return 0

    # ------------------------------------------------------------------ keys
    def key(self, act):
        n = len(self.flat)
        if act == "b" and self.find:
            self.find = ""
            self.lay()
            return True
        if not n:
            return False
        if act in ("left", "right"):
            self.sel = max(0, min(n - 1, self.sel + (1 if act == "right" else -1)))
            return True
        if act in ("up", "down"):
            self.step(1 if act == "down" else -1)
            return True
        if act == "a":
            self.start(self.flat[self.sel])
            return True
        if act.startswith("num:"):
            i = int(act[4:]) - 1
            if i < n:
                self.sel = i
                self.start(self.flat[i])
            return True
        return False

    def step(self, d):
        row = self.row_of(self.sel)
        col = self.sel - self.rows[row][2]
        n = row + d
        while 0 <= n < len(self.rows):
            if self.rows[n][0] == "tiles":
                self.sel = self.rows[n][2] + min(col, len(self.rows[n][1]) - 1)
                return
            n += d

    def start(self, e):
        """A on a tile: switch to it when it is already open, otherwise start it."""
        w = self.running.get(e.id)
        if w:
            self.app.switch_to_win(w)
            return
        self.app.src = "apps page"
        self.app.open_entry(e)

    def search(self):
        def done(text):
            self.find = (text or "").strip()
            self.sel, self.scroll = 0, 0
            self.lay()
        self.app.keyboard("Search your apps", self.find, done, maxlen=40,
                          note="By name, by what it is for, or by its id.")

    def actions(self):
        out = [("Search your apps", self.search)]
        if self.find:
            out.append(("Show everything again", lambda: (setattr(self, "find", ""), self.lay())))
        if self.flat:
            e = self.flat[self.sel]
            w = self.running.get(e.id)
            if w:
                out.append(("Close %s" % e.name, lambda w=w: self.app.close_win(w)))
        out.append(("Add-ons: install, update or remove Openseason's apps", lambda: self.app.push(Addons(self.app))))
        return out

    def hints(self):
        return [("d", "MOVE"), ("A", "SWITCH TO" if self.on_running() else "OPEN"), ("B", "BACK"), ("Y", "MORE")]

    def on_running(self):
        return bool(self.flat) and self.flat[self.sel].id in self.running

    def about(self):
        if not self.flat:
            return self.sub
        e = self.flat[self.sel]
        return ("%s  ·  open now" % e.name) if e.id in self.running else (e.comment or e.name)

    # ------------------------------------------------------------------ drawing
    def draw(self, s):
        super().draw(s)
        body = pygame.Rect(AREA.left, BODY_Y, AREA.width, AREA.bottom - BODY_Y)
        if self.all is None:
            U.pane(s, body, False, self.accent)
            s.blit(self.app.txt("READING THE MENU...", 20, C["muted"]), (body.left + 24, body.top + 20))
            return
        if not self.flat:
            U.pane(s, body, False, self.accent)
            s.blit(self.app.txt((self.rows[0][1] if self.rows else "NOTHING HERE"), 20, C["muted"]),
                   (body.left + 24, body.top + 20))
            return
        head_h = u(26)
        ys, y = [], 0
        for kind, payload, _first in self.rows:
            ys.append(y)
            y += head_h if kind == "head" else self.TH + self.TGAP
        row = self.row_of(self.sel)
        top, bot = ys[row], ys[row] + self.TH + self.TGAP
        if ys[row] > 0 and self.rows[row - 1][0] == "head":
            top -= head_h                                  # keep a row's own heading in view with it
        self.scroll = max(min(self.scroll, top), bot - body.height)
        self.scroll = max(0, min(self.scroll, max(0, y - body.height)))
        s.set_clip(body)
        for n, (kind, payload, first) in enumerate(self.rows):
            ry = body.top + ys[n] - self.scroll
            if ry > body.bottom or ry + (head_h if kind == "head" else self.TH) < body.top:
                continue
            if kind == "head":
                t = self.app.txt(payload, 13, C["amber"], spacing=4)
                s.blit(t, (body.left, ry + 2))
                ly = ry + 2 + t.get_height() // 2
                pygame.draw.line(s, C["edge"], (body.left + t.get_width() + 12, ly), (body.right, ly))
                continue
            for i, e in enumerate(payload):
                self.tile(s, pygame.Rect(body.left + i * (self.TW + self.TGAP), ry, self.TW, self.TH),
                          e, first + i)
        s.set_clip(None)
        if y > body.height:                                # how far down the page you are
            bar = pygame.Rect(body.right + 6, body.top, 4, body.height)
            pygame.draw.rect(s, (10, 22, 30), bar, border_radius=2)
            h = max(24, int(bar.height * body.height / float(y)))
            at = int((bar.height - h) * self.scroll / float(max(1, y - body.height)))
            pygame.draw.rect(s, C["vfd2"], (bar.left, bar.top + at, bar.width, h), border_radius=2)

    def tile(self, s, r, e, i):
        app = self.app
        focus = i == self.sel
        live = e.id in self.running
        if focus:
            glow, p = app.focus_glow(r.width, r.height, self.accent)
            s.blit(glow, (r.left - 14 - p, r.top - 14 - p), special_flags=pygame.BLEND_RGB_ADD)
        pygame.draw.rect(s, C["glass2"] if focus else C["glass"], r, border_radius=8)
        pygame.draw.rect(s, self.accent if focus else C["edge"], r, 2 if focus else 1, border_radius=8)
        if focus:
            pygame.draw.rect(s, C["amber"], (r.left + 12, r.bottom - 6, r.width - 24, 3))
        ic = 64
        icon = app.icon_for(e, ic)
        name = app.fit(e.name.upper(), 13, C["text"] if focus else (200, 220, 224), r.width - 20, spacing=1)
        iy = r.top + max(10, (r.height - (ic + 10 + name.get_height() + u(16))) // 2)
        s.blit(icon, (r.centerx - ic // 2, iy))
        s.blit(name, (r.centerx - name.get_width() // 2, iy + ic + 10))
        if live:
            t = app.txt("OPEN NOW", 10, C["vfd"], spacing=2)
            s.blit(t, (r.centerx - t.get_width() // 2, iy + ic + 10 + name.get_height() + 4))
            pygame.draw.circle(s, C["vfd"], (r.right - 14, r.top + 14), 4)
        if i < 9:
            s.blit(app.txt(str(i + 1), 11, C["vfd2"] if focus else C["ghost"]), (r.left + 8, r.top + 6))


# --------------------------------------------------------------------------- the windows that are open
class Windows(Screen):
    """Every open window, as large as the screen allows: the room under the title is cut into cards and each card
    is filled by a picture of its window. The arrangement is chosen by how many there are - one fills the screen,
    two sit side by side, four make quadrants - so no part of the screen is left empty."""

    name, sub, accent = "Windows", "Everything that is open. A switches to it.", C["vfd"]
    wants = frozenset({"wins"})

    def __init__(self, app):
        super().__init__(app)
        self.wins = []
        self.on = 0                        # the window the cursor is on, by its own id

    def enter(self):
        self.look()

    def tick(self, now):
        self.look()

    def look(self):
        ws = self.app.wins.open() if self.app.wins else []
        if [w.wid for w in ws] != [w.wid for w in self.wins]:
            self.app.pokes.add("wins")
        self.wins = ws
        at = [w.wid for w in ws]
        if self.on in at:                  # the cursor stays on its window, wherever the grid has put it
            self.focus = at.index(self.on)
        else:
            self.focus = max(0, min(self.focus, len(ws) - 1))
            self.on = at[self.focus] if at else 0

    # ------------------------------------------------------------------ the arrangement
    @staticmethod
    def shape(n, w, h, gap):
        """How many rows to cut the room into: the one whose cards come out closest to the shape of a window."""
        best = None
        for rows in range(1, n + 1):
            cols = -(-n // rows)                               # the widest row
            if rows > 1 and cols * (rows - 1) >= n:            # a row would be left empty
                continue
            ch = (h - (rows - 1) * gap) / float(rows)
            cw = (w - (cols - 1) * gap) / float(cols)
            if ch < 70 or cw < 150:
                continue
            score = abs(math.log((cw / ch) / (16 / 9.0)))
            if best is None or score < best[0]:
                best = (score, rows)
        return best[1] if best else 1

    def cells(self, body, gap=14):
        """One rectangle per window. Every row is the full width, so the cards of a short row are wider: the room
        is always used up."""
        n = len(self.wins)
        rows = self.shape(n, body.width, body.height, gap)
        base, rem = divmod(n, rows)
        per = [base + (1 if i < rem else 0) for i in range(rows)]
        ch = (body.height - (rows - 1) * gap) // rows
        out = []
        y = body.top
        for cnt in per:
            cw = (body.width - (cnt - 1) * gap) // cnt
            for i in range(cnt):
                out.append(pygame.Rect(body.left + i * (cw + gap), y, cw, ch))
            y += ch + gap
        return out, per

    def step(self, d):
        """Up or down: the same place along the row above or below."""
        n = len(self.wins)
        if n < 2:
            return self.focus
        _cells, per = self.cells(pygame.Rect(0, 0, AREA.width, AREA.height))
        at, row = self.focus, 0
        for i, cnt in enumerate(per):
            if at < cnt:
                row = i
                break
            at -= cnt
        to = row + d
        if not 0 <= to < len(per):
            return self.focus
        start = sum(per[:to])
        return start + min(at, per[to] - 1)

    # ------------------------------------------------------------------ keys
    def key(self, act):
        n = len(self.wins)
        if not n:
            return False
        if act in ("left", "right"):
            self.focus = max(0, min(n - 1, self.focus + (1 if act == "right" else -1)))
            self.on = self.wins[self.focus].wid
            return True
        if act in ("up", "down"):
            self.focus = self.step(1 if act == "down" else -1)
            self.on = self.wins[self.focus].wid
            return True
        if act == "a":
            self.app.switch_to_win(self.wins[self.focus])
            return True
        return False

    def actions(self):
        if not self.wins:
            return []
        w = self.wins[self.focus]
        return [("Switch to %s" % w.title, lambda w=w: self.app.switch_to_win(w)),
                ("Close %s" % w.title, lambda w=w: self.app.close_win(w), C["red"])]

    def hints(self):
        return [("d", "MOVE"), ("A", "SWITCH TO"), ("B", "BACK"), ("Y", "MORE")]

    def about(self):
        if not self.wins:
            return "Nothing is open"
        w = self.wins[self.focus]
        return "%s%s" % (w.title, " (hidden)" if w.iconic else "")

    def draw(self, s):
        super().draw(s)
        body = pygame.Rect(AREA.left, BODY_Y, AREA.width, AREA.bottom - BODY_Y)
        if not self.wins:
            U.pane(s, body, False, self.accent)
            s.blit(self.app.txt("NOTHING IS OPEN", 20, C["muted"]), (body.left + 24, body.top + 20))
            s.blit(self.app.txt("START SOMETHING FROM THE DECK, OR FROM THE APPS TILE", 14, C["muted"], spacing=1),
                   (body.left + 24, body.top + 20 + u(34)))
            return
        cells, _per = self.cells(body)
        for i, (r, w) in enumerate(zip(cells, self.wins)):
            self.app.win_card(s, r, w, i == self.focus, rad=12)


# --------------------------------------------------------------------------- Add-ons
class Addons(Screen):
    """Openseason's apps from their tagged releases on GitHub, and the system packages they use. GitHub is asked when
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
        ver = self.st["openseason"].get("ver")
        return bool(ver) and AD.vkey(ver) > AD.vkey(self.app.version)

    def status(self, a):
        st = self.st[a.id]
        if not self.local:
            return "...", C["muted"]
        if a.id == "openseason" and self.restart_due():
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
            if k == "openseason" and self.restart_due():
                acts.append({"key": "restart", "title": "Restart into Openseason %s" % ver, "color": C["amber"]})
                keep = None if self.offered else "restart"
                self.offered = True
            if how != "by hand":
                if rel and not ver:
                    acts.append({"key": "install", "title": "Install %s" % rel.version, "color": C["amber"]})
                elif self.newer(a):
                    acts.append({"key": "install", "title": "Update to %s" % rel.version, "color": C["amber"]})
                elif rel and how == "installer" and ver and AD.vkey(rel.version) == AD.vkey(ver):
                    acts.append({"key": "install", "title": "Install %s again" % rel.version})
                # a release older than what is here is not offered: it would quietly take the app back a version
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
        if a.id == "openseason" and ver and ver != self.app.version:
            here += " (this window runs %s)" % self.app.version
        if rel:
            gh = "%s%s, %s" % (rel.version, " (a pre-release)" if rel.pre else "", rel.date or "undated")
        else:
            gh = st.get("err") or "--"
        older = bool(rel and ver and AD.vkey(rel.version) < AD.vkey(ver))
        if older:
            gh += " (older than this kit's: not offered)"
        out = [("ON THIS KIT", here), ("ON GITHUB", gh)]
        if st.get("refused"):
            out.append(("NOT INSTALLED", st["refused"]))
        if how == "by hand":
            out.append(("LEFT ALONE", "Its files were put in place by hand, so Add-ons does not touch it. Once it is "
                                      "installed from its package, it is looked after here."))
        elif rel and rel.notes and not older:
            out.append(("WHAT IS NEW IN %s" % rel.version, AD.plain_notes(rel.notes)))
        return out

    # ------------------------------------------------------------------ doing it
    def term(self, body, what):
        if self.app.held("add-ons"):
            return False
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
            if a.id == "openseason":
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
            return "Checks that the new Openseason starts, then starts it and closes this one"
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
        tt = self.app.fit(title, 18, C["text"], w, spacing=1)
        s.blit(tt, (x, y))
        # what can be done sits at the bottom, every row of it in view; the facts fill the room above it
        rows = max(1, len(self.acts.items))
        rh = U.pitch(36)
        lab_h = L.font(11).get_linesize()
        bottom = right.bottom - 8 - rows * rh - lab_h - 6    # the most the facts may take: every choice stays in view
        yy = y + tt.get_height() + 10
        line_h = L.font(13, False).get_linesize()
        for label, text in lines:
            if yy + lab_h + line_h > bottom - 10:
                break
            s.blit(self.app.txt(label, 11, C["amber"], spacing=2), (x, yy))
            yy += lab_h + 2
            room = max(1, (bottom - 10 - yy) // line_h)
            strs = self.wrapped(text, w)
            if len(strs) > room:                 # more than fits: the last line that fits ends with an ellipsis
                strs = strs[:room]
                f = L.font(13, False)
                while strs[-1] and f.size(strs[-1] + "…")[0] > w:
                    strs[-1] = strs[-1].rsplit(" ", 1)[0] if " " in strs[-1] else strs[-1][:-1]
                strs[-1] += "…"
            wrapped = [self.app.txt(t, 13, C["text"], bold=False) for t in strs]
            for ln in wrapped:
                s.blit(ln, (x, yy))
                yy += line_h
            yy += 8
        # what can be done comes right after the facts, under its own heading; nothing is marked as chosen until
        # you move over to it (A on the left only brings you here)
        top = min(yy + 6, bottom)
        pygame.draw.line(s, C["edge"], (x, top), (right.right - 18, top))
        s.blit(self.app.txt("WHAT YOU CAN DO" if self.acts.items else "NOTHING TO DO", 11,
                            C["amber"] if self.acts.items else C["muted"], spacing=2), (x, top + 6))
        if self.acts.items:
            self.acts.draw(self.app, s, (right.left + 6, top + 6 + lab_h + 4, right.width - 12, rows * rh), self.focus == 1,
                           row_h=36, mark=self.focus == 1)

    @staticmethod
    def wrapped(text, w):
        """Text wrapped to w pixels in the detail's font, as strings; a new line in the text starts a new line."""
        f, out = L.font(13, False), []
        for para in str(text).split("\n"):
            cur = ""
            for word in para.split(" "):
                trial = (cur + " " + word) if cur else word
                if f.size(trial)[0] <= w or not cur:
                    cur = trial
                else:
                    out.append(cur)
                    cur = word
            out.append(cur)
        return out


PILLARS = (("navigate", "NAVIGATE", Navigate, C["amber"]), ("talk", "TALK", Talk, VIOLET),
           ("listen", "LISTEN", Listen, C["vfd"]), ("sense", "SENSE", Sense, C["magenta"]),
           ("secure", "KALI", Secure, C["red"]), ("know", "KNOW", Know, BLUE),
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


