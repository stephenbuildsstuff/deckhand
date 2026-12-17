# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""What the other deck apps say, read only:

* Orbiter's now.json: the channel and track playing (~/.local/state/orbiter/now.json, written by Orbiter 1.0.2+);
* any other player that speaks MPRIS (most Linux media players), through playerctl when it is installed;
* Spectral's mesh engines: how many messages wait and whether the radio is on ({"op": "brief"} on their UNIX
  sockets). Only counts: no message text and no names are read here.

Nothing here sends anything anywhere."""

import json
import os
import shutil
import socket
import subprocess
import threading
import time


def _state_dir(app):
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, app)


def _runs(pid, script):
    """Is process PID running SCRIPT (e.g. 'orbiter.py')?"""
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            cmd = f.read().split(b"\0")
        return any(c.endswith(script.encode()) for c in cmd[:3])
    except OSError:
        return False


def _find(script):
    """The pid of a process of this user running SCRIPT, or None. Reads every process: call it rarely."""
    uid = os.getuid()
    with os.scandir("/proc") as it:
        for e in it:
            if not e.name.isdigit():
                continue
            try:
                if e.stat().st_uid != uid:
                    continue
            except OSError:
                continue
            if _runs(int(e.name), script):
                return int(e.name)
    return None


def _ask(path, req, timeout=2.0):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(path)
        s.sendall((json.dumps(req) + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n") and len(buf) < 1 << 20:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.decode("utf-8", "replace"))


def _mpris():
    """The first player that is playing (else paused), from playerctl; None without one."""
    if not shutil.which("playerctl"):
        return None
    try:
        r = subprocess.run(["playerctl", "-a", "metadata", "--format",
                            "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}"],
                           capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    best = None
    for ln in r.stdout.splitlines():
        p = ln.split("\t")
        if len(p) != 4 or p[0] not in ("Playing", "Paused"):
            continue
        cur = {"state": p[0].lower(), "player": p[1], "artist": p[2], "title": p[3]}
        if p[0] == "Playing":
            return cur
        best = best or cur
    return best


class Feeds:
    def __init__(self, post):
        self.post = post
        self.orbiter = None          # dict from now.json, or None
        self.orbiter_running = False
        self.mpris = None            # {"state", "player", "artist", "title"} or None
        self.mesh = {}               # "mc"/"mt" -> {"on": bool, "connecting": bool, "unread": int}
        self._orb_pid, self._orb_scan = None, 0.0
        self.lock = threading.Lock()
        self.stop = False
        self.idle = False            # Openseason is hidden: look less often
        self.wake = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def refresh(self):
        self.wake.set()

    def _sockets(self):
        rt = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
        d = os.environ.get("OPENSEASON_SPECTRAL_SOCKETS") or os.path.join(rt, "digi-radio")
        return {"mc": os.path.join(d, "mesh-mc.sock"), "mt": os.path.join(d, "mesh-mt.sock")}

    def _orbiter(self):
        """What Orbiter plays (its now.json) and whether it is open. The process is found once and then
        followed by its pid: a full look through the processes happens at most every 10 s (30 s while hidden),
        or at once when now.json says Orbiter has started."""
        try:
            with open(os.path.join(_state_dir("orbiter"), "now.json")) as f:
                now = json.load(f)
            if not isinstance(now, dict):
                now = None
        except (OSError, ValueError):
            now = None
        says = now.get("running") if now else None          # None: no now.json (Orbiter before 1.0.2)
        if self._orb_pid and not _runs(self._orb_pid, "orbiter.py"):
            self._orb_pid = None
        t = time.monotonic()
        if self._orb_pid is None and says is not False and (
                says is True and t - self._orb_scan > 3 or t - self._orb_scan > (30 if self.idle else 10)):
            self._orb_scan = t
            self._orb_pid = _find("orbiter.py")
        running = self._orb_pid is not None
        return (now if running and says else None), running

    def _mesh(self):
        mesh = {}
        for k, path in self._sockets().items():
            if not os.path.exists(path):
                continue
            try:
                r = _ask(path, {"op": "brief"})
                if r.get("ok"):
                    mesh[k] = {"on": bool(r.get("on")), "connecting": bool(r.get("connecting")),
                               "unread": max(0, int(r.get("unread") or 0))}
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        return mesh

    def _run(self):
        n = 0
        while not self.stop:
            now, running = self._orbiter()
            mesh = self._mesh()
            mpris = self.mpris
            if not (now and now.get("num")) and n % 2 == 0:      # another player, every 4 s at most
                mpris = _mpris()
            elif now and now.get("num"):
                mpris = None
            n += 1
            changed = False
            with self.lock:
                new = (now, running, mpris, mesh)
                if new != (self.orbiter, self.orbiter_running, self.mpris, self.mesh):
                    self.orbiter, self.orbiter_running, self.mpris, self.mesh = new
                    changed = True
            if changed:
                self.post(("feeds",))
            self.wake.wait(8 if self.idle else 2)
            self.wake.clear()
