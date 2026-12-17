# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Openseason's controller widgets: a list, a pop-up choice and an on-screen keyboard. Everything is driven by the
same few actions (up, down, left, right, a, b, y) so a game-controller keypad does it all; the uConsole's own
keyboard types straight into the on-screen one."""

import pygame

import look as L

C = L.C
u = L.u


def pitch(row_h):
    """How tall a ListView row asked for as row_h is drawn at the text scale (a row of 40 or more has room for a
    second line, and grows by what two lines grow; a smaller one by what one line grows). Use it to size the space
    a list is given, so that every row it should show fits."""
    return row_h + ((u(32) - 32) if row_h >= 40 else (u(18) - 18))


class ListView:
    """A scrolling list. Items are dicts: title, sub, right, color, head (a heading row nobody can select)."""

    def __init__(self, items=None):
        self.items, self.sel, self.top = [], 0, 0
        self.set(items or [])

    def set(self, items, keep=None):
        """New items; the selection stays on the item with the same key when there is one."""
        key = keep if keep is not None else (self.cur() or {}).get("key")
        self.items = list(items)
        if key is not None:
            for i, it in enumerate(self.items):
                if it.get("key") == key and not it.get("head"):
                    self.sel = i
                    break
        self.sel = max(0, min(self.sel, len(self.items) - 1))
        self._skip(1)

    def _skip(self, d):
        n = len(self.items)
        for _ in range(n):
            if 0 <= self.sel < n and not self.items[self.sel].get("head"):
                return
            self.sel = (self.sel + d) % n if n else 0

    def cur(self):
        if 0 <= self.sel < len(self.items) and not self.items[self.sel].get("head"):
            return self.items[self.sel]
        return None

    def move(self, d):
        n = len(self.items)
        if not n:
            return False
        old = self.sel
        i = self.sel
        while True:
            i += d
            if not 0 <= i < n:
                return False             # at an end: the screen may move focus elsewhere
            if not self.items[i].get("head"):
                self.sel = i
                return i != old

    def page(self, d, rows):
        for _ in range(max(1, rows - 1)):
            if not self.move(d):
                break

    def draw(self, app, s, rect, focus=True, row_h=44, empty="NOTHING HERE", mark=True):
        """mark=False draws no row as chosen (a list of choices that is not in use yet)."""
        rect = pygame.Rect(rect)
        two = row_h >= 40                         # room for a second line, as its screen asked for it
        row_h = pitch(row_h)                      # rows grow by what their lines of text grow
        rows = max(1, rect.height // row_h)
        n = len(self.items)
        if not n:
            t = app.txt(empty, 13, C["muted"], spacing=2)
            s.blit(t, (rect.left + 12, rect.top + 12))
            return
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + rows:
            self.top = self.sel - rows + 1
        self.top = max(0, min(self.top, max(0, n - rows)))
        if self.top > 0 and self.items[self.top - 1].get("head") and self.sel - self.top < rows - 1:
            self.top -= 1                         # keep a selected item's heading in view
        clip = s.get_clip()
        s.set_clip(rect.clip(clip) if clip else rect)
        for k in range(self.top, min(n, self.top + rows)):
            it = self.items[k]
            r = pygame.Rect(rect.left, rect.top + (k - self.top) * row_h, rect.width, row_h - 4)
            if it.get("head"):
                s.blit(app.fit(it["title"].upper(), 12, C["amber"], r.width - 16, spacing=3), (r.left + 8, r.bottom - u(20)))
                pygame.draw.line(s, C["edge"], (r.left + 8, r.bottom - 2), (r.right - 8, r.bottom - 2))
                continue
            sel = mark and k == self.sel
            if sel:
                pygame.draw.rect(s, C["glass2"], r, border_radius=4)
                pygame.draw.rect(s, C["vfd"] if focus else C["vfd2"], r, 2 if focus else 1, border_radius=4)
                pygame.draw.rect(s, C["amber"], (r.left, r.top + 6, 4, r.height - 12))
            col = it.get("color") or (C["text"] if sel else (196, 214, 218))
            right = it.get("right")
            rw = 0
            if right:
                rt = app.fit(str(right), 12, it.get("rcolor") or (C["vfd"] if sel else C["muted"]), u(160), spacing=1)
                rw = rt.get_width() + 14
                s.blit(rt, (r.right - rt.get_width() - 12, r.top + 8 if two and it.get("sub")
                            else r.top + (r.height - rt.get_height()) // 2))
            if it.get("sub") and two:
                s.blit(app.fit(it["title"], 15, col, r.width - 24 - rw), (r.left + 14, r.top + 4))
                s.blit(app.fit(it["sub"], 12, C["muted"], r.width - 28, bold=False), (r.left + 14, r.top + 4 + u(18)))
            else:
                t = app.fit(it["title"], 15, col, r.width - 24 - rw)
                s.blit(t, (r.left + 14, r.top + (r.height - t.get_height()) // 2))
        s.set_clip(clip)
        if self.top > 0:
            pygame.draw.polygon(s, C["amber"], [(rect.right - 14, rect.top + 2), (rect.right - 20, rect.top + 9),
                                                (rect.right - 8, rect.top + 9)])
        if self.top + rows < n:
            pygame.draw.polygon(s, C["amber"], [(rect.right - 14, rect.bottom - 2), (rect.right - 20, rect.bottom - 9),
                                                (rect.right - 8, rect.bottom - 9)])


class Choice:
    """A pop-up list of things to do. options: [(label, fn)] or [(label, fn, color)]; A picks, B closes."""

    def __init__(self, title, options, note=None, default=0):
        self.title, self.note = title, note
        self.options = [o if len(o) == 3 else (o[0], o[1], None) for o in options]
        self.lv = ListView([{"title": o[0], "key": i, "color": o[2]} for i, o in enumerate(self.options)])
        self.lv.sel = max(0, min(default, len(self.options) - 1))
        self.done = False

    def key(self, act, app):
        if act in ("up", "down"):
            self.lv.move(-1 if act == "up" else 1)
        elif act in ("b", "y"):
            self.done = True
        elif act == "a":
            it = self.lv.cur()
            self.done = True
            if it is not None:
                self.options[it["key"]][1]()
        return True

    def draw(self, app, s):
        w = min(L.W - 80, u(600))
        note = wrap_lines(app, self.note, 13, C["muted"], w - 48, maxlines=3) if self.note else []
        rh, lh = pitch(36), u(19)                   # its options are one line each
        rows = min(9, len(self.options), max(3, (L.H - 250 - len(note) * lh) // rh))
        h = 18 + u(38) + rows * rh + (len(note) * lh + 15 if note else 0) + 44
        r = pygame.Rect((L.W - w) // 2, max(70, (L.H - h) // 2 - 20), w, h)
        L.panel(s, r)
        s.blit(app.fit(self.title.upper(), 17, C["amber"], w - 48, spacing=3), (r.left + 24, r.top + 18))
        y = r.top + 18 + u(38)
        for ln in note:                                   # a note of up to three lines
            s.blit(ln, (r.left + 24, y))
            y += lh
        y += 15 if note else 0
        self.lv.draw(app, s, (r.left + 14, y, w - 28, rows * rh), row_h=36)
        hint(app, s, r.left + 24, r.bottom - 30, [("A", "CHOOSE"), ("B", "CLOSE")])


class Keyboard:
    """An on-screen keyboard for the D-pad: A types the key in focus, B deletes (or closes when empty), Y is done.
    The real keyboard types into it too (Enter is done, Esc closes)."""

    PAGES = (("1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm,.?"),
             ("1234567890", "!@#$%^&*()", "-_=+/\\:;\"", "[]{}<>|~`?"))
    BOTTOM = ("SHIFT", "#+=", "SPACE", "DEL", "DONE")

    def __init__(self, title, text="", on_done=None, maxlen=200, note=None):
        self.title, self.text, self.on_done, self.maxlen, self.note = title, text, on_done, maxlen, note
        self.page, self.shift = 0, False
        self.r, self.c = 1, 0
        self.done = False

    def rows(self):
        return [list(x) for x in self.PAGES[self.page]] + [list(self.BOTTOM)]

    def typed(self, ch):
        if len(self.text) < self.maxlen:
            self.text += ch

    def press(self, app):
        k = self.rows()[self.r][self.c]
        if k == "SHIFT":
            self.shift = not self.shift
        elif k == "#+=":
            self.page = 1 - self.page
        elif k == "SPACE":
            self.typed(" ")
        elif k == "DEL":
            self.text = self.text[:-1]
        elif k == "DONE":
            self.finish()
        else:
            self.typed(k.upper() if self.shift else k)
            self.shift = False

    def finish(self):
        self.done = True
        if self.on_done:
            self.on_done(self.text)

    def key(self, act, app):
        rows = self.rows()
        if act in ("up", "down"):
            self.r = (self.r + (1 if act == "down" else -1)) % len(rows)
            self.c = min(self.c, len(rows[self.r]) - 1)
        elif act in ("left", "right"):
            self.c = (self.c + (1 if act == "right" else -1)) % len(rows[self.r])
        elif act == "a":
            self.press(app)
        elif act == "b":
            if self.text:
                self.text = self.text[:-1]
            else:
                self.done = True
        elif act == "y":
            self.finish()
        return True

    def text_event(self, e):
        """The real keyboard: pygame TEXTINPUT and KEYDOWN events."""
        if e.type == pygame.TEXTINPUT:
            for ch in e.text:
                if ch.isprintable():
                    self.typed(ch)
            return True
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_BACKSPACE:
                self.text = self.text[:-1]
                return True
            if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.finish()
                return True
            if e.key == pygame.K_ESCAPE:
                self.done = True
                return True
        return False

    def draw(self, app, s):
        w, h = 900, 420
        r = pygame.Rect((L.W - w) // 2, L.H - h - 52, w, h)
        L.panel(s, r)
        tt = app.fit(self.title.upper(), 16, C["amber"], w - 48, spacing=3)
        s.blit(tt, (r.left + 24, r.top + 16))
        box = pygame.Rect(r.left + 24, r.top + max(46, 16 + tt.get_height() + 6), w - 48, 44)
        pygame.draw.rect(s, (4, 10, 16), box, border_radius=4)
        pygame.draw.rect(s, C["vfd2"], box, 1, border_radius=4)
        shown = self.text
        t = app.fit(shown + "_", 18, C["text"], box.width - 20, bold=False)
        while t.get_width() > box.width - 24 and shown:
            shown = shown[1:]
            t = L.text("…" + shown + "_", 18, C["text"], bold=False)
        s.blit(t, (box.left + 10, box.centery - t.get_height() // 2))
        if self.note:
            s.blit(app.fit(self.note, 12, C["muted"], w - 48, bold=False), (r.left + 24, box.bottom + 6))
        rows = self.rows()
        top = max(r.top + 120, box.bottom + 6 + u(18) + 6)
        for i, row in enumerate(rows):
            kw = (w - 48 - (len(row) - 1) * 8) / len(row)
            for j, k in enumerate(row):
                kr = pygame.Rect(int(r.left + 24 + j * (kw + 8)), top + i * 50, int(kw), 42)
                foc = i == self.r and j == self.c
                pygame.draw.rect(s, C["glass2"] if foc else (8, 18, 28), kr, border_radius=6)
                pygame.draw.rect(s, C["vfd"] if foc else C["edge"], kr, 2 if foc else 1, border_radius=6)
                lab = k.upper() if (self.shift and len(k) == 1) else ("shift" if k == "SHIFT" and not self.shift else k)
                if k == "SHIFT" and self.shift:
                    lab = "SHIFT"
                col = C["amber"] if len(k) > 1 else (C["text"] if foc else (200, 220, 224))
                lt = app.txt(lab, 15 if len(k) == 1 else 12, col, spacing=0 if len(k) == 1 else 2)
                s.blit(lt, lt.get_rect(center=kr.center))
        hint(app, s, r.left + 24, r.bottom - 30, [("A", "TYPE"), ("B", "DELETE"), ("Y", "DONE")])


def hint(app, s, x, y, items):
    """Button hints in a row: [(letter, label)], letter 'd' for the D-pad ('dv' up and down, 'dh' left and right)."""
    g = min(14, u(11))                            # the glyphs grow a little with their labels
    for letter, lab in items:
        if letter in ("d", "dh", "dv"):
            L.dpad_glyph(s, (x + g, y + 10), g, axis="v" if letter == "dv" else "h")
        else:
            L.button_glyph(s, (x + g, y + 10), letter, r=g)
        t = app.txt(lab, 12, C["amber"], spacing=2)
        s.blit(t, (x + 2 * g + 6, y + 10 - t.get_height() // 2))
        x += 2 * g + 6 + t.get_width() + 22
    return x


def header(app, s, rect, title, sub, accent):
    """A screen's title line."""
    pygame.draw.rect(s, accent, (rect.left, rect.top + 4, 5, 30))
    t = app.txt(title.upper(), 22, accent, spacing=4)
    s.blit(t, (rect.left + 18, rect.top + 2))
    if sub:
        st = app.fit(sub, 13, C["muted"], rect.width - t.get_width() - 60, bold=False)
        s.blit(st, (rect.left + 36 + t.get_width(), rect.top + 2 + t.get_height() - st.get_height() - 2))


def pane(s, rect, focus=False, accent=None):
    pygame.draw.rect(s, C["glass"], rect, border_radius=6)
    pygame.draw.rect(s, (accent or C["vfd2"]) if focus else C["edge"], rect, 2 if focus else 1, border_radius=6)


def wrap_lines(app, text, size, col, width, bold=False, maxlines=200):
    """Text wrapped to a width: a list of rendered lines (cached by the app)."""
    out = []
    f = L.font(size, bold)
    for para in str(text).split("\n"):
        words, cur = para.split(" "), ""
        for w in words:
            trial = (cur + " " + w) if cur else w
            if f.size(trial)[0] <= width:
                cur = trial
            else:
                if cur:
                    out.append(cur)
                while f.size(w)[0] > width and len(w) > 1:     # a very long word: cut it
                    k = len(w)
                    while k > 1 and f.size(w[:k])[0] > width:
                        k -= 1
                    out.append(w[:k])
                    w = w[k:]
                cur = w
            if len(out) >= maxlines:
                break
        out.append(cur)
        if len(out) >= maxlines:
            break
    return [app.txt(ln, size, col, bold=bold) for ln in out[:maxlines]]
