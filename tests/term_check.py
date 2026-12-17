#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Openseason's own terminal, without a screen: programs on a pseudo-terminal and what their screens hold.
   venv/bin/python tests/term_check.py"""
import os
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ["OPENSEASON_TEXT_SCALE"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((1280, 720))
import term as T  # noqa: E402

bad = 0


def check(name, ok, extra=""):
    global bad
    print(("PASS " if ok else "FAIL ") + name + ((" " + str(extra)) if extra and not ok else ""))
    bad += 0 if ok else 1


def text(se):
    with se.lock:
        return "\n".join(se.screen.display)


def wait(fn, secs=6.0):
    t0 = time.time()
    while time.time() - t0 < secs:
        if fn():
            return True
        time.sleep(0.05)
    return False


def ev(key, uni="", mod=0):
    return pygame.event.Event(pygame.KEYDOWN, key=key, unicode=uni, mod=mod, scancode=0)


check("pyte is there", T.OK)
news = []
env = dict(os.environ, HOME=tempfile.mkdtemp(), PS1="$ ", HISTFILE="/dev/null")
note = lambda: news.append(1)  # noqa: E731

# 1. output, colours, the end of a program
se = T.Session("t", ["/bin/sh", "-c", r"printf '\033[1;31mRED\033[0m plain \033[38;5;208mORANGE\033[0m\n'; exit 3"], env, 80, 24, note)
check("a program's output arrives", wait(lambda: "RED plain ORANGE" in text(se)), text(se)[:80])
check("it ends with its status", wait(lambda: se.ended == 3), se.ended)
c = se.screen.buffer[0]
check("colours and bold are kept", (c[0].fg, c[0].bold, c[10].fg) == ("red", True, "ff8700"), (c[0].fg, c[0].bold, c[10].fg))
check("news was told", bool(news))
surf = pygame.Surface((1280, 720))
T.draw(surf, pygame.Rect(0, 0, 1280, 600), se)
cw, ch = T.cell()
check("it draws: red where RED is", surf.get_at((8 + cw // 2, 6 + ch // 2))[:3] != T.BG and
      max(surf.get_at((8 + x, 6 + y))[0] for x in range(3 * cw) for y in range(ch)) > 200)

se = T.Session("t", ["/bin/sh", "-c", r"printf '\033[>4;2mone\033[?u two\033[>c three\n'"], env, 80, 24, note)
check("xterm's private sequences (vim sends them) are passed over", wait(lambda: "one two three" in text(se)), text(se)[:60])

# 2. a command typed at the prompt is not run; Enter runs it
mark = os.path.join(env["HOME"], "ran")
se = T.Session("t", ["/bin/bash", "--norc", "-i"], env, 80, 24, note, typed="echo done > %s" % mark)
check("the command is typed at the prompt", wait(lambda: "echo done >" in text(se)), text(se)[:200])
time.sleep(0.4)
check("... and not run", not os.path.exists(mark))
se.send(T.key_bytes(ev(pygame.K_RETURN, "\r")))
check("Enter runs it", wait(lambda: os.path.exists(mark)))

# 3. keys: letters, Ctrl+C, arrows (history), application cursor keys
se.send(b"sleep 30\r")
time.sleep(0.3)
se.send(T.key_bytes(ev(pygame.K_c, "\x03", pygame.KMOD_CTRL)))
se.send(b"echo after-$((1+1))\r")
check("Ctrl+C stops what runs", wait(lambda: "after-2" in text(se)), text(se)[-200:])
se.send(T.key_bytes(ev(pygame.K_UP)) + b"\r")
check("Up recalls the last line", wait(lambda: text(se).count("after-2") >= 2), text(se)[-300:])
check("arrow keys follow the program's mode", T.key_bytes(ev(pygame.K_UP), True) == b"\x1bOA" and
      T.key_bytes(ev(pygame.K_LEFT)) == b"\x1b[D")
check("Alt sends ESC first, Shift+Tab is back-tab", T.key_bytes(ev(pygame.K_b, "b", pygame.KMOD_ALT)) == b"\x1bb" and
      T.key_bytes(ev(pygame.K_TAB, "\t", pygame.KMOD_SHIFT)) == b"\x1b[Z")
check("UTF-8 goes through", T.key_bytes(ev(pygame.K_e, "é")) == "é".encode())

# 4. the size: what the program is told, and a resize
se.send(b"clear; stty size\r")
check("the program sees 24 rows by 80 columns", wait(lambda: "24 80" in text(se)), text(se)[:120])
se.resize(100, 30)
se.send(b"stty size\r")
check("... and 30 by 100 after a resize", wait(lambda: "30 100" in text(se)), text(se)[:200])

# 5. a full-screen program (curses): the alternate screen, then back
prog = ("import curses,time\n"
        "def m(s):\n curses.curs_set(0); s.addstr(5, 10, 'CURSES-HERE', curses.A_REVERSE); s.refresh(); s.getch()\n"
        "curses.wrapper(m)\nprint('back-again')\n")
se.send(b"clear\r")
time.sleep(0.2)
with open(os.path.join(env["HOME"], "c.py"), "w") as f:
    f.write(prog)
se.send(("python3 %s/c.py\r" % env["HOME"]).encode())
check("a curses program draws where it means to", wait(lambda: se.screen.display[5][10:21] == "CURSES-HERE"), se.screen.display[5])
check("... reversed, with the cursor hidden", se.screen.buffer[5][10].reverse and se.screen.cursor.hidden)
check("its arrow keys are the application kind", se.app_cursor())
se.send(b"q")
check("and it leaves cleanly", wait(lambda: "back-again" in text(se)))

# 6. a flood does not hang, and scrolling back finds what went by
t0 = time.time()
se.send(b"clear; seq 1 30000; echo flood-end\r")
check("30000 lines go by", wait(lambda: "flood-end" in text(se), 60), "%.1f s" % (time.time() - t0))
print("     (%.1f s)" % (time.time() - t0))
last = text(se)
se.scroll(-1)
check("scrolling back shows earlier lines", se.scrolled() and text(se) != last)
se.bottom()
check("... and the bottom is the bottom again", not se.scrolled() and "flood-end" in text(se))

# 7. closing it ends the program and its children
se.send(b"sleep 300 &\r")
time.sleep(0.3)
pid = se.pid
kids = subprocess.run(["pgrep", "-s", str(os.getsid(pid))], capture_output=True, text=True).stdout.split()
se.close()
check("close ends the shell", wait(lambda: not se.alive(), 3))
time.sleep(0.3)
left = [k for k in kids if os.path.exists("/proc/%s" % k) and "zombie" not in open("/proc/%s/status" % k).read().lower()]
check("... and what it started (%d processes)" % len(kids), not left, left)
se.send(b"x")                                  # sending to an ended one is harmless
check("the grid for Openseason's box is sensible", T.grid(pygame.Rect(24, 108, 1232, 562))[0] >= 80)
print("ALL PASS" if not bad else "%d FAILED" % bad)
sys.exit(1 if bad else 0)
