# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The uConsole keypad, for Openseason (the same listener as Orbiter's and Starfix's), and whether the window is
minimized, read from the window manager's own WM_STATE (SDL's events about it differ between SDL 2 and 3).

It also holds the key that comes back to Openseason from anywhere on the desktop: Escape, grabbed on the root
window so it arrives whichever program is in front. The grab is taken in step with the server, so a press made
while Openseason is already in front is handed straight on to it and behaves as B does; only a press made while
Openseason is out of the way is kept, to bring it back. The keypad's own B is Cancel, not Escape, so it still
reaches whatever program you are using. "escape_home": false in the settings turns the grab off."""

import threading


class XKeys:
    """The uConsole keypad's A, B and Y send XF86Open, Cancel and SunProps. SDL drops the first and
    last, so watch all three on the app's own window through the X server: they only arrive while
    the app is the focused window, and nothing is remapped for other programs."""

    # keysym values (XF86Open and SunProps are outside python-xlib's default tables), with the
    # kit's own key codes as a fallback: A=142, B=136, Y=138 (QMK KC_EXEC, KC_STOP, KC_MENU)
    KEYS = ((0x1008FF6B, 142, "a"), (0xFF69, 136, "b"), (0x1005FF70, 138, "y"))
    HOME = 0xFF1B                              # Escape: from anywhere on the desktop, back to Openseason

    def __init__(self, window_id, post, home_key=True, log=None):
        from Xlib import X, display

        self.X = X
        self.d = display.Display()
        self.log = log or (lambda *a: None)
        self.map = {}
        for keysym, fallback, act in self.KEYS:
            kc = self.d.keysym_to_keycode(keysym) or fallback
            self.map[kc] = act
        win = self.d.create_resource_object("window", window_id)
        win.change_attributes(event_mask=X.KeyPressMask | X.KeyReleaseMask | X.PropertyChangeMask)
        self.win = win
        self.wm_state = self.d.intern_atom("WM_STATE")
        self.net_wm_state = self.d.intern_atom("_NET_WM_STATE")
        self.d.sync()
        self.post = post
        self.down = set()
        self.pending = None  # (keycode, time) of a release that may be half of an auto-repeat pair
        self.root = self.d.screen().root
        self.esc = (self.d.keysym_to_keycode(self.HOME) or 9) if home_key else 0
        if self.esc:
            self.grab_home()
        threading.Thread(target=self._run, daemon=True).start()

    def grab_home(self):
        """Take Escape on the root window, whatever Num Lock and Caps Lock happen to be doing."""
        X = self.X
        got = 0
        for extra in (0, X.Mod2Mask, X.LockMask, X.Mod2Mask | X.LockMask):
            try:
                self.root.grab_key(self.esc, extra, 1, X.GrabModeAsync, X.GrabModeSync)
                got += 1
            except Exception:  # noqa: BLE001
                pass
        self.d.sync()
        self.log("keys: escape comes home" if got else "keys: escape is taken by something else")

    def here(self):
        """Is Openseason the window the keyboard is going to?"""
        try:
            if self.iconic():
                return False
            f = self.d.get_input_focus().focus
            for _ in range(3):                 # the focus may be a child window of our own
                if not hasattr(f, "id"):
                    return False
                if f.id == self.win.id:
                    return True
                f = f.query_tree().parent
            return False
        except Exception:  # noqa: BLE001
            return False

    def _run(self):
        """One action per press. X auto-repeat, while a key is held, sends release+press pairs with
        the same server time: those presses are dropped. A release of a key that is not held (xdotool
        sends one before each press) is ignored, so it can never hide a real press."""
        X = self.X
        while True:
            try:
                e = self.d.next_event()
            except Exception:
                break
            if e.type == X.PropertyNotify:
                if e.atom in (self.wm_state, self.net_wm_state):
                    self.post(("iconic", self.iconic()))
                continue
            kc = getattr(e, "detail", None)
            if self.esc and kc == self.esc and e.type in (X.KeyPress, X.KeyRelease):
                if e.type == X.KeyPress and not self.here():
                    self.d.allow_events(X.AsyncKeyboard, e.time)       # out of the way: the key is ours
                    self.post(("home", None))
                else:
                    self.d.allow_events(X.ReplayKeyboard, e.time)      # in front: the key is the program's own
                self.d.flush()
                continue
            if e.type not in (X.KeyPress, X.KeyRelease) or kc not in self.map:
                continue
            t = getattr(e, "time", None)
            if e.type == X.KeyRelease:
                if self.pending:
                    self.down.discard(self.pending[0])  # a release not followed by its press was a real one
                self.pending = (kc, t) if kc in self.down else None
                continue
            if self.pending == (kc, t):
                self.pending = None  # auto-repeat: the key is still held
                continue
            if self.pending:
                self.down.discard(self.pending[0])  # that earlier release was a real one
                self.pending = None
            if kc in self.down:
                continue
            self.down.add(kc)
            self.post(("key", self.map[kc]))

    def iconic(self):
        """Is the window minimized (ICCCM WM_STATE IconicState)?"""
        try:
            p = self.win.get_full_property(self.wm_state, self.X.AnyPropertyType)
            return bool(p is not None and len(p.value) and p.value[0] == 3)
        except Exception:  # noqa: BLE001
            return False
