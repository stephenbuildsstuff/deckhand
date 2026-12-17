# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The apps that are open, and a picture of each: the deck's own task switcher.

The window manager keeps the list (`_NET_CLIENT_LIST_STACKING`, the EWMH standard every panel and pager reads),
so this sees every app on the deck, not only the ones Openseason started. For each one it keeps the window's
name, which .desktop entry it belongs to (by `WM_CLASS`), and a small picture of what it was last showing.

**When the picture is taken, and why it is not every second.** X has no memory of a window that something else
covers: ask for the pixels of a buried window and you get whatever is in front of it. So:

  * If a **compositor** is running (xfwm4's, picom, any), every window has an off-screen copy and the picture can
    be taken at any time, even while Openseason is in front of it. That is the live case.
  * Without one, the picture is taken **while Openseason is out of the way** - hidden, or the moment before it
    comes back - because that is when the app itself is on the screen. Coming Home then shows each app as you
    left it, which is what a switcher is for.

Nothing here draws: it hands back surfaces. Nothing here is on the drawing loop either - grabbing runs on its own
thread at a few frames a minute, because a full-screen grab on the kit costs about 10 ms and the deck idles at
one per cent of a core.
"""

import collections
import os
import threading
import time

import pygame

SHOT = (960, 540)                      # the most that is kept of a window: large enough for the biggest card
GRAB_EVERY = 2.0                       # seconds between grabs of one window, at most
SHOWN = 4                              # how many cards a row holds: only those windows are worth a picture
TRACE = 60                             # seconds of processor history kept for a card to draw
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
HZ = (os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100) or 100
SKIP = {"openseason", "desktop", "xfdesktop", "xfce4-panel", "wrapper-2.0", "plank", "conky"}


class Win:
    """One open window: what to call it, which app it is, and the last picture of it."""
    __slots__ = ("wid", "name", "cls", "entry", "shot", "shot_t", "iconic", "gen", "pics", "since",
                 "pid", "cpu", "mem", "ram", "trace", "seq", "_ticks", "_when")

    def __init__(self, wid, name, cls):
        self.wid, self.name, self.cls = wid, name, cls
        self.entry = None              # the .desktop entry, when one matches
        self.shot = None               # pygame.Surface, the window's own shape, or None until one is taken
        self.shot_t = 0.0
        self.iconic = False
        self.gen = 0                   # bumped on every new picture, so a screen knows to redraw
        self.pics = {}                 # what a card of each size draws, kept until a new picture is taken
        self.since = None              # when the program behind the window started, if it can be known
        self.pid = None                # the program behind the window, when it says
        self.cpu = None                # its share of one processor, per cent, itself and everything it started
        self.mem = None                # what it holds in memory, bytes
        self.ram = None                # what the machine has, bytes
        self.trace = collections.deque(maxlen=TRACE)       # a minute of processor readings, 0..1
        self.seq = 0                   # when it appeared: the cards keep this order, so a card stays where it is
        self._ticks = None
        self._when = 0.0

    @property
    def title(self):
        return (self.entry.name if self.entry else None) or self.name or self.cls or "WINDOW"

    def pic(self, size, make):
        """The picture at one card's size, made once per card size for each new grab."""
        got = self.pics.get(size)
        if got and got[0] == self.gen:
            return got[1]
        if len(self.pics) > 8:
            self.pics.clear()
        out = make(self.shot)
        self.pics[size] = (self.gen, out)
        return out


class Windows:
    """The open windows, kept up to date in the background."""

    def __init__(self, own_wid=0, find_entry=None, log=None, post=None):
        self.own = int(own_wid or 0)
        self.find_entry = find_entry or (lambda cls: None)
        self.log = log or (lambda *a: None)
        self.post = post or (lambda ev: None)
        self.wins = []                 # as the window manager stacks them, oldest first
        self._seq = 0                  # how many windows have been seen: each keeps its own place in the row
        self.gen = 0                   # bumped on any change: the list, a name, or a new picture
        self.composited = False
        self.ok = False
        self._lock = threading.Lock()
        self._d = None
        self._clock = None
        self._hidden = False           # Openseason is out of the way: grabs are safe
        self._stop = threading.Event()
        try:
            self._open()
            self.ok = True
            self.log("windows: watching%s" % (", compositor" if self.composited else ", no compositor"))
        except Exception as e:  # noqa: BLE001
            self.log("windows: not available (%s)" % e)
            return
        threading.Thread(target=self._run, daemon=True).start()

    # ---------------------------------------------------------------- X
    def _open(self):
        from Xlib import display

        self._d = display.Display()
        self._root = self._d.screen().root
        self._atom = {n: self._d.intern_atom(n) for n in (
            "_NET_CLIENT_LIST_STACKING", "_NET_CLIENT_LIST", "_NET_WM_NAME", "_NET_WM_WINDOW_TYPE",
            "_NET_WM_WINDOW_TYPE_NORMAL", "_NET_WM_STATE", "_NET_WM_STATE_SKIP_TASKBAR", "_NET_ACTIVE_WINDOW",
            "_NET_CLOSE_WINDOW", "_NET_WM_PID", "UTF8_STRING", "WM_STATE", "_OPENSEASON_TIME",
            "_NET_WM_DESKTOP", "_NET_CURRENT_DESKTOP")}
        try:                               # a window of our own, never shown, only to be told the server's time
            from Xlib import X
            self._clock = self._root.create_window(-20, -20, 1, 1, 0, X.CopyFromParent,
                                                   event_mask=X.PropertyChangeMask)
        except Exception:  # noqa: BLE001
            self._clock = None
        # A compositor owns _NET_WM_CM_S<screen>. With one, a buried window still has its pixels.
        sel = self._d.intern_atom("_NET_WM_CM_S%d" % self._d.get_default_screen())
        try:                               # no owner at all comes back as X.NONE, a plain 0, not a window
            own = self._d.get_selection_owner(sel)
            self.composited = bool(getattr(own, "id", own))
        except Exception:  # noqa: BLE001
            self.composited = False

    def _prop(self, win, atom, kind=0):
        try:
            p = win.get_full_property(atom, kind)
        except Exception:  # noqa: BLE001
            return None
        return p.value if p else None

    def _name(self, win):
        v = self._prop(win, self._atom["_NET_WM_NAME"], self._atom["UTF8_STRING"])
        if v:
            return bytes(v).decode("utf-8", "replace") if isinstance(v, (bytes, bytearray)) else str(v)
        try:
            return win.get_wm_name() or ""
        except Exception:  # noqa: BLE001
            return ""

    def _listed(self):
        """The windows a taskbar would list: normal, not asking to be skipped, not our own."""
        out = []
        ids = self._prop(self._root, self._atom["_NET_CLIENT_LIST_STACKING"]) or \
            self._prop(self._root, self._atom["_NET_CLIENT_LIST"]) or []
        for wid in ids:
            if int(wid) == self.own:
                continue
            win = self._d.create_resource_object("window", int(wid))
            types = self._prop(win, self._atom["_NET_WM_WINDOW_TYPE"]) or []
            if types and self._atom["_NET_WM_WINDOW_TYPE_NORMAL"] not in list(types):
                continue
            state = list(self._prop(win, self._atom["_NET_WM_STATE"]) or [])
            if self._atom["_NET_WM_STATE_SKIP_TASKBAR"] in state:
                continue
            try:
                cls = (win.get_wm_class() or ("", ""))[1] or ""
            except Exception:  # noqa: BLE001
                cls = ""
            if cls.lower() in SKIP:
                continue
            wm = self._prop(win, self._atom["WM_STATE"], self._atom["WM_STATE"])
            iconic = bool(wm and len(wm) and wm[0] == 3)          # ICCCM IconicState
            try:
                geo = win.get_geometry()
                if geo.width < 80 or geo.height < 60:
                    continue
            except Exception:  # noqa: BLE001
                continue
            out.append((int(wid), self._name(win), cls, iconic, win, geo))
        return out

    def _grab(self, win, geo):
        """A picture of one window, at its own shape and no larger than SHOT. None when X will not give one."""
        from Xlib import X

        w, h = int(geo.width), int(geo.height)
        try:
            raw = win.get_image(0, 0, w, h, X.ZPixmap, 0xffffffff)
        except Exception:  # noqa: BLE001
            return None
        data = raw.data
        if isinstance(data, str):
            data = data.encode("latin-1")
        if len(data) < w * h * 4:
            if len(data) >= w * h * 3:
                fmt, stride = "RGB", 3
            else:
                return None
        else:
            fmt, stride = "BGRA", 4
        try:
            surf = pygame.image.frombuffer(data[:w * h * stride], (w, h), fmt)
        except Exception:  # noqa: BLE001
            return None
        return self.shrink(surf)

    @staticmethod
    def shrink(surf, budget=SHOT):
        """A window's picture at its own shape, no larger than the budget. Nothing is cropped here: a card crops
        what it needs when it draws, so a window that is not the shape of the screen keeps all of itself."""
        w, h = surf.get_size()
        k = min(1.0, budget[0] / float(w), budget[1] / float(h))
        if k >= 1.0:
            return surf.convert(24)
        return pygame.transform.smoothscale(surf.convert(24), (max(1, int(w * k + 0.5)), max(1, int(h * k + 0.5))))

    @staticmethod
    def fit(surf, size=SHOT):
        """Scale a window's picture into a shape, cropping the long side rather than squashing it."""
        tw, th = size
        w, h = surf.get_size()
        k = max(tw / float(w), th / float(h))
        sw, sh = max(1, int(w * k + 0.5)), max(1, int(h * k + 0.5))
        big = pygame.transform.smoothscale(surf.convert(24), (sw, sh))
        out = pygame.Surface(size).convert(24)
        out.blit(big, ((tw - sw) // 2, (th - sh) // 2))
        return out

    def _pid(self, win):
        """The program behind a window, as it says itself. None when it does not."""
        got = self._prop(win, self._atom["_NET_WM_PID"])
        try:
            pid = int(got[0]) if got else None
        except (ValueError, TypeError, IndexError):
            return None
        return pid if pid and os.path.isdir("/proc/%d" % pid) else None

    @staticmethod
    def _started(pid):
        """When a program started. None when it cannot be read."""
        try:
            return os.stat("/proc/%d" % pid).st_ctime if pid else None
        except OSError:
            return None

    # ---------------------------------------------------------------- what the programs are doing
    @staticmethod
    def _procs():
        """One pass over /proc: every process's parent, processor time and memory. One pass serves every window,
        so what this costs does not grow with the number of cards."""
        out = {}
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                with open("/proc/%s/stat" % name, "rb") as f:
                    raw = f.read()
                rest = raw[raw.rindex(b")") + 2:].split()
                out[int(name)] = (int(rest[1]), int(rest[11]) + int(rest[12]), int(rest[21]) * PAGE)
            except (OSError, ValueError, IndexError):
                continue
        return out

    @staticmethod
    def _ram():
        try:
            with open("/proc/meminfo") as f:
                for ln in f:
                    if ln.startswith("MemTotal:"):
                        return int(ln.split()[1]) * 1024
        except (OSError, ValueError, IndexError):
            pass
        return None

    def _vitals(self, wins, now):
        """What each window's program is doing: itself and everything it started, counted together, because the
        work of a terminal is done by what runs inside it."""
        procs = self._procs()
        kids = {}
        for pid, (ppid, _t, _r) in procs.items():
            kids.setdefault(ppid, []).append(pid)
        ram = self._ram()
        for w in wins:
            if not w.pid or w.pid not in procs:
                continue
            ticks = rss = 0
            stack, seen = [w.pid], set()
            while stack and len(seen) < 256:
                p = stack.pop()
                if p in seen:
                    continue
                seen.add(p)
                got = procs.get(p)
                if not got:
                    continue
                ticks += got[1]
                rss += got[2]
                stack.extend(kids.get(p, ()))
            dt = now - w._when
            if w._ticks is not None and dt > 0.3:
                w.cpu = max(0.0, (ticks - w._ticks) / float(HZ) / dt * 100.0)
                w.trace.append(min(1.0, w.cpu / 100.0))
            w._ticks, w._when = ticks, now
            w.mem, w.ram = rss, ram

    # ---------------------------------------------------------------- the thread
    def _run(self):
        while not self._stop.wait(1.0):
            try:
                self._tick()
            except Exception as e:  # noqa: BLE001
                self.log("windows: %s" % e)

    def _tick(self):
        now = time.time()
        found = self._listed()
        by_id = {w.wid: w for w in self.wins}
        fresh, changed = [], False
        for wid, name, cls, iconic, win, geo in found:
            w = by_id.get(wid)
            if w is None:
                w = Win(wid, name, cls)
                w.entry = self.find_entry(cls)
                w.pid = self._pid(win)
                w.since = self._started(w.pid)
                self._seq += 1
                w.seq = self._seq
                changed = True
            if w.name != name or w.iconic != iconic:
                w.name, w.iconic, changed = name, iconic, True
            fresh.append(w)
        if [w.wid for w in fresh] != [w.wid for w in self.wins]:
            changed = True
        # Which windows can honestly be pictured. With a compositor, any of them, even buried, so the row's own
        # cards are kept fresh. Without one, only the window on top of the pile while Openseason is out of the
        # way: ask X for a buried window's pixels and it hands back whatever is in front of it, which would put
        # one app's picture on another app's card. So each app is pictured as it is used, and the rest keep the
        # last picture of themselves (or their icon, until they have one).
        if self.composited:
            targets = list(reversed(found[-SHOWN:]))
        elif self._hidden:
            targets = found[-1:]
        else:
            targets = []
        for wid, name, cls, iconic, win, geo in targets:
            w = by_id.get(wid) or next((x for x in fresh if x.wid == wid), None)
            if w is None or iconic or now - w.shot_t <= GRAB_EVERY:
                continue
            shot = self._grab(win, geo)
            w.shot_t = now
            if shot is not None:
                w.shot, w.gen, changed = shot, w.gen + 1, True
        if fresh and not self._hidden:          # nobody is looking while Openseason is out of the way
            try:
                self._vitals(fresh[-SHOWN:], now)
                changed = True
            except OSError as e:
                self.log("windows: no vitals (%s)" % e)
        with self._lock:
            self.wins = fresh
            if changed:
                self.gen += 1
        if changed:
            self.post(("wins",))

    # ---------------------------------------------------------------- what the screens use
    def open(self):
        """The open apps, in the order they appeared. The window manager's own order moves whatever you used last
        to the front, which would slide the cards about under your thumb between one glance and the next; a window
        keeps its place in the row for as long as it is open."""
        with self._lock:
            return sorted(self.wins, key=lambda w: w.seq)

    def set_hidden(self, hidden):
        """Openseason is out of the way (or back). Without a compositor this is when pictures can be taken."""
        self._hidden = bool(hidden)

    def stop(self):
        self._stop.set()

    def activate(self, wid):
        """Switch to that app, the way a taskbar does: ask the window manager, then raise and focus it ourselves in
        case it would rather only flash the window, and wait for the server to have done it before we stand aside -
        otherwise the desktop picks whatever was under us as we go and the switch looks like it did not take."""
        from Xlib import X
        from Xlib.protocol import event

        try:
            win = self._d.create_resource_object("window", int(wid))
            win.map()
            self._to_desktop(win)
            ev = event.ClientMessage(window=win, client_type=self._atom["_NET_ACTIVE_WINDOW"],
                                     data=(32, [2, self._now(), 0, 0, 0]))
            self._root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
            try:
                win.configure(stack_mode=X.Above)
                win.set_input_focus(X.RevertToParent, X.CurrentTime)
            except Exception:  # noqa: BLE001
                pass                                      # the window manager may refuse: its answer stands
            self._d.sync()
            return True
        except Exception as e:  # noqa: BLE001
            self.log("windows: cannot switch (%s)" % e)
            return False

    def _to_desktop(self, win):
        """If the window lives on another workspace, go there first: otherwise the switch looks like nothing."""
        from Xlib import X
        from Xlib.protocol import event

        want = self._prop(win, self._atom["_NET_WM_DESKTOP"])
        here = self._prop(self._root, self._atom["_NET_CURRENT_DESKTOP"])
        try:
            if want and here and int(want[0]) != int(here[0]) and int(want[0]) != 0xFFFFFFFF:
                ev = event.ClientMessage(window=self._root, client_type=self._atom["_NET_CURRENT_DESKTOP"],
                                         data=(32, [int(want[0]), X.CurrentTime, 0, 0, 0]))
                self._root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        except (ValueError, TypeError, IndexError):
            pass

    def _now(self):
        """The server's own idea of the time, which a window manager wants before it will hand the focus over.
        Appending nothing to a property of our own little window makes the server stamp an event with it."""
        from Xlib import X

        try:
            if self._clock is not None:
                self._clock.change_property(self._atom["_OPENSEASON_TIME"], self._atom["UTF8_STRING"], 8, b"",
                                            X.PropModeAppend)
                self._d.sync()
                while self._d.pending_events():
                    e = self._d.next_event()
                    if getattr(e, "type", None) == X.PropertyNotify:
                        return e.time
        except Exception:  # noqa: BLE001
            pass
        return X.CurrentTime

    def close(self, wid):
        """Ask that app to close itself (_NET_CLOSE_WINDOW: the window manager asks, the app may refuse)."""
        from Xlib import X
        from Xlib.protocol import event

        try:
            win = self._d.create_resource_object("window", int(wid))
            ev = event.ClientMessage(window=win, client_type=self._atom["_NET_CLOSE_WINDOW"],
                                     data=(32, [X.CurrentTime, 2, 0, 0, 0]))
            self._root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
            self._d.flush()
            return True
        except Exception as e:  # noqa: BLE001
            self.log("windows: cannot close (%s)" % e)
            return False
