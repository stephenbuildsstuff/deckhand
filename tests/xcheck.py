#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""X helper for checking Openseason under a real window manager (python-xlib):

  xcheck.py state            Openseason's window: normal or hidden (iconic), its WM_CLASS, and whether it is active
  xcheck.py activate         ask the window manager to bring it to the front (as a taskbar does)
  xcheck.py key KEYSYM       press and release one key with XTEST, only if Openseason is the active window
  xcheck.py jpeg IN OUT W H  a smaller JPEG of a screenshot

Nothing is pressed anywhere else: the key command refuses when another window has the focus."""

import sys
import time

from Xlib import X, XK, display
from Xlib.ext import xtest
from Xlib.protocol import event


def find(d):
    root = d.screen().root

    def walk(w, depth=0):
        try:
            cls = w.get_wm_class() or ()
            name = w.get_wm_name() or ""
        except Exception:  # noqa: BLE001
            cls, name = (), ""
        if any(c.lower() == "openseason" for c in cls) or name == "Openseason":
            if w.get_full_property(d.intern_atom("WM_STATE"), X.AnyPropertyType) is not None or depth > 0:
                return w
        if depth > 4:
            return None
        try:
            kids = w.query_tree().children
        except Exception:  # noqa: BLE001
            return None
        for c in kids:
            r = walk(c, depth + 1)
            if r is not None:
                return r
        return None
    return walk(root)


def active(d, w):
    p = d.screen().root.get_full_property(d.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
    return bool(p and len(p.value) and p.value[0] == w.id)


def main():
    cmd = sys.argv[1]
    if cmd == "jpeg":
        import os
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
        img = pygame.image.load(sys.argv[2])
        full = pygame.Surface(img.get_size(), 0, 32)
        full.blit(img, (0, 0))
        pygame.image.save(pygame.transform.smoothscale(full, (int(sys.argv[4]), int(sys.argv[5]))), sys.argv[3])
        return 0
    d = display.Display()
    w = find(d)
    if w is None:
        print("window: not found")
        return 1
    if cmd == "state":
        p = w.get_full_property(d.intern_atom("WM_STATE"), X.AnyPropertyType)
        st = {0: "withdrawn", 1: "normal", 3: "hidden (iconic)"}.get(p.value[0] if p else -1, "unknown")
        p2 = w.get_full_property(d.intern_atom("_NET_WM_STATE"), X.AnyPropertyType)
        names = [d.get_atom_name(a).replace("_NET_WM_STATE_", "").lower() for a in (p2.value if p2 else [])]
        print("window: %s | %s | class %s | active: %s" % (st, ",".join(names) or "-", "/".join(w.get_wm_class() or ()),
                                                          "yes" if active(d, w) else "no"))
    elif cmd == "activate":
        ev = event.ClientMessage(window=w, client_type=d.intern_atom("_NET_ACTIVE_WINDOW"),
                                 data=(32, [2, X.CurrentTime, 0, 0, 0]))
        d.screen().root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        d.sync()
        time.sleep(0.8)
        print("activate: active now: %s" % ("yes" if active(d, w) else "no"))
    elif cmd == "key":
        if not active(d, w):
            print("key %s: NOT pressed (Openseason is not the active window)" % sys.argv[2])
            return 2
        XK.load_keysym_group("xf86")                   # XF86Open and friends
        kc = d.keysym_to_keycode(XK.string_to_keysym(sys.argv[2]))
        xtest.fake_input(d, X.KeyPress, kc)
        d.sync()
        time.sleep(0.06)
        xtest.fake_input(d, X.KeyRelease, kc)
        d.sync()
        print("key %s: pressed (keycode %d)" % (sys.argv[2], kc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
